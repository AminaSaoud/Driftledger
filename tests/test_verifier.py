"""RunVerifier sur le réseau Besu local (ignoré sans réseau).

On fabrique un petit run : modèles sauvegardés, enregistrés sur la chaîne par
Web3Ledger, puis relus et vérifiés uniquement à partir de la chaîne.
"""
import json

import numpy as np
import pytest
import yaml

from src.chain.hashing import client_pseudonym, hash_weights
from src.chain.verifier import ChainUnavailable, RunVerifier
from src.metrics.logger import RunLogger

SALT = "test-salt"


def _w(v):
    return [np.full((3, 2), v, dtype=np.float32), np.full(2, v, dtype=np.float32)]


@pytest.fixture
def recorded_run(tmp_path, new_ledger):
    run = tmp_path / "run"
    logger = RunLogger(run)
    led = new_ledger("batch")
    for rnd in (1, 2):
        records = []
        for org in (0, 1):
            w = _w(rnd * 10 + org)
            logger.save_model(f"round_{rnd:03d}_client_{org}", w)
            records.append({"client_id": client_pseudonym(org, SALT), "model_hash": hash_weights(w),
                            "acc_before": 0.7, "acc_after": 0.75, "f1_after": 0.74,
                            "drift_detected": org == 1, "decision": "kept"})
        g = _w(rnd)
        logger.save_model(f"round_{rnd:03d}_global", g)
        led.record_round(rnd, records, hash_weights(g), 2)
    (run / "chain.json").write_text(json.dumps(led.info()))
    (run / "config_used.yaml").write_text(yaml.safe_dump(
        {"blockchain": {"client_salt": SALT}, "data": {"n_clients": 2}}))
    return run


def test_ledger_is_read_back_from_the_chain(recorded_run):
    v = RunVerifier(recorded_run, "blockchain/build/DriftLedger.json")
    led = v.ledger()
    assert [r["round"] for r in led["rounds"]] == [1, 2]
    assert [(u["round"], u["org"]) for u in led["updates"]] == [(1, 0), (1, 1), (2, 0), (2, 1)]
    assert led["updates"][1]["drift_detected"] is True
    assert all(u["timestamp"] > 0 for u in led["updates"])
    t = v.trace(2)
    assert t["received_model_hash"] == hash_weights(_w(1))


def test_saved_files_are_intact(recorded_run):
    v = RunVerifier(recorded_run, "blockchain/build/DriftLedger.json")
    assert v.verify_global(2)["verdict"] == "intègre"
    assert v.verify_local(1, 1)["ok"] is True
    s = v.verify_all()
    assert (s["global_ok"], s["global_total"], s["local_ok"], s["local_total"]) == (2, 2, 4, 4)


def test_a_modified_file_is_detected(recorded_run):
    v = RunVerifier(recorded_run, "blockchain/build/DriftLedger.json")
    assert v.tamper_demo(1)["verdict"] == "falsifié"
    assert v.tamper_demo(1, 0)["ok"] is False
    # Falsification réelle du fichier sur le disque.
    RunLogger(recorded_run).save_model("round_002_client_0", _w(99))
    assert v.verify_local(2, 0)["verdict"] == "falsifié"
    s = v.verify_all()
    assert s["local_ok"] == 3 and [(f["round"], f["org"]) for f in s["failures"]] == [(2, 0)]


def test_run_without_chain_is_refused(tmp_path):
    (tmp_path / "chain.json").write_text(json.dumps({"enabled": False}))
    with pytest.raises(ChainUnavailable):
        RunVerifier(tmp_path, "blockchain/build/DriftLedger.json")
