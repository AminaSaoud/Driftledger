"""Pilotage du serveur FL par le coordinateur (fichier de contrôle)."""
import json
import threading
import time

import numpy as np
import pytest
from flwr.common import Code, FitRes, Status, ndarrays_to_parameters

from src.chain.hashing import hash_weights
from src.config import load_config
from src.fl.control import Control, RoundState, read_json, write_json_atomic
from src.fl.strategy import LoggedFedAvg
from src.metrics.logger import RunLogger


def _fit_res(value, cid, acc_before=0.73, detected=0, claimed=None):
    w = [np.full((2, 2), value, dtype=np.float32)]
    m = {"cid": cid, "model_hash": claimed or hash_weights(w), "acc_before": acc_before,
         "f1_before": 0.7, "acc_after": 0.75, "f1_after": 0.74, "train_loss": 0.5,
         "drift_detected": detected}
    return None, FitRes(Status(Code.OK, ""), ndarrays_to_parameters(w), 100, m)


def _strategy(tmp_path, control=None, **cfg_over):
    ctl = tmp_path / "control.json"
    if control is not None:
        write_json_atomic(ctl, control)
    cfg = load_config(overrides={"model": {"hidden_sizes": [4]}, **cfg_over})
    cfg.run_dir = str(tmp_path / "run")
    cfg.control_file = str(ctl) if control is not None else None
    X, y = np.zeros((4, 3), np.float32), np.zeros(4, np.int64)
    logger = RunLogger(tmp_path / "run")
    return LoggedFedAvg(cfg, logger, (X, y), d_in=3), logger, ctl


def _round(strat, rnd, results):
    if strat.control.enabled:
        strat._apply_control(rnd)
    strat.aggregate_fit(rnd, results, [])
    return {r["client"]: r for r in strat.logger.client_rows if r["round"] == rnd}


# ---------------- fichier de contrôle ----------------

def test_atomic_write_and_read(tmp_path):
    p = tmp_path / "c.json"
    write_json_atomic(p, {"mode": "manuel", "open_until": 2})
    assert read_json(p) == {"mode": "manuel", "open_until": 2}
    assert read_json(tmp_path / "absent.json", {}) == {}


def test_manual_mode_waits_until_the_round_is_opened(tmp_path):
    p = tmp_path / "c.json"
    write_json_atomic(p, {"mode": "manuel", "open_until": 1})
    ctl = Control(p)
    assert ctl.wait_until_open(1) == "open"
    assert ctl.wait_until_open(2, poll_s=0.01, max_wait_s=0.05) == "timeout"

    waited = []
    def opener():
        time.sleep(0.15)
        write_json_atomic(p, {"mode": "manuel", "open_until": 2})
    threading.Thread(target=opener).start()
    assert ctl.wait_until_open(2, on_wait=lambda: waited.append(1), poll_s=0.02) == "open"
    assert waited == [1]                     # notifié une seule fois


def test_stop_and_auto_mode(tmp_path):
    p = tmp_path / "c.json"
    write_json_atomic(p, {"mode": "manuel", "open_until": 0, "stop": True})
    assert Control(p).wait_until_open(1) == "stop"
    write_json_atomic(p, {"mode": "auto"})
    assert Control(p).wait_until_open(5) == "open"
    assert Control(None).enabled is False


def test_round_state_records_transitions(tmp_path):
    rs = RoundState(tmp_path, n_rounds=3, mode="manuel")
    rs.set(1, "collecte", expected=4)
    rs.set(1, "termine", accuracy=0.7)
    data = json.loads((tmp_path / "round_state.json").read_text(encoding="utf-8"))
    assert data["round"] == 1 and data["state"] == "termine" and data["mode"] == "manuel"
    h = data["history"]["1"]
    assert [t["state"] for t in h["transitions"]] == ["collecte", "termine"]
    assert h["expected"] == 4 and h["accuracy"] == 0.7
    with pytest.raises(AssertionError):
        rs.set(2, "inconnu")


# ---------------- décisions du serveur ----------------

def test_without_control_file_nothing_changes(tmp_path):
    strat, logger, _ = _strategy(tmp_path)
    rows = _round(strat, 1, [_fit_res(1.0, 0), _fit_res(3.0, 1)])
    assert [r["decision"] for r in rows.values()] == ["kept", "kept"]
    assert rows[0]["decision_source"] == "politique" and rows[0]["decision_reason"] == ""


def test_forced_exclusion_applies_to_the_next_round_only(tmp_path):
    strat, _, ctl = _strategy(tmp_path, {"overrides": {"1": {
        "decision": "excluded", "scope": "next", "from_round": 2, "reason": "audit en cours"}}})
    r1 = _round(strat, 1, [_fit_res(1.0, 0), _fit_res(3.0, 1)])
    r2 = _round(strat, 2, [_fit_res(1.0, 0), _fit_res(3.0, 1)])
    r3 = _round(strat, 3, [_fit_res(1.0, 0), _fit_res(3.0, 1)])
    assert r1[1]["decision"] == "kept" and r3[1]["decision"] == "kept"
    assert r2[1]["decision"] == "excluded"
    assert (r2[1]["decision_source"], r2[1]["decision_reason"]) == ("forçage", "audit en cours")


def test_forced_downweight_until_revoked(tmp_path):
    strat, _, _ = _strategy(tmp_path, {"overrides": {"0": {
        "decision": "downweighted", "factor": 0.25, "scope": "until_revoked",
        "from_round": 1, "reason": "appareil en panne"}}})
    for rnd in (1, 2):
        rows = _round(strat, rnd, [_fit_res(1.0, 0), _fit_res(3.0, 1)])
        assert rows[0]["decision"] == "downweighted" and rows[0]["agg_weight"] == 25


def test_forcing_cannot_bypass_an_integrity_failure(tmp_path):
    strat, _, _ = _strategy(tmp_path, {"overrides": {"1": {
        "decision": "kept", "scope": "until_revoked", "from_round": 1, "reason": "x"}}})
    rows = _round(strat, 1, [_fit_res(1.0, 0), _fit_res(3.0, 1, claimed="0x" + "ab" * 32)])
    assert rows[1]["decision"] == "excluded"
    assert (rows[1]["decision_source"], rows[1]["decision_reason"]) == ("intégrité", "hash du modèle non conforme")


def test_suspended_and_revoked_organisations_are_excluded(tmp_path):
    strat, _, _ = _strategy(tmp_path, {"suspended": [0], "revoked": [1]})
    rows = _round(strat, 1, [_fit_res(1.0, 0), _fit_res(3.0, 1), _fit_res(5.0, 2)])
    assert rows[0]["decision_reason"] == "organisation suspendue"
    assert rows[1]["decision_reason"] == "organisation révoquée"
    assert rows[2]["decision"] == "kept"


def test_quorum_not_reached_cancels_the_round(tmp_path):
    strat, logger, _ = _strategy(tmp_path, {"quorum": 2, "suspended": [0]})
    before = strat.global_hash
    rows = _round(strat, 1, [_fit_res(1.0, 0), _fit_res(3.0, 1)])
    assert rows[1]["decision"] == "excluded" and rows[1]["decision_source"] == "quorum"
    assert strat.global_hash == before                   # modèle global inchangé
    assert strat.cancelled_rounds[1] == "quorum non atteint (1/2)"
    strat._evaluate_global(1, strat.global_weights, {})
    assert logger.global_rows[-1]["round_status"] == "annule"


def test_policy_change_takes_effect_next_round_and_keeps_state(tmp_path):
    strat, _, ctl = _strategy(tmp_path, {})
    for rnd in (1, 2, 3):                                   # historique sain
        _round(strat, rnd, [_fit_res(1.0, 0), _fit_res(3.0, 1)])
    write_json_atomic(ctl, {"policy": {"on_drift": "exclude"}})
    rows = _round(strat, 4, [_fit_res(1.0, 0, acc_before=0.5, detected=1), _fit_res(3.0, 1)])
    assert strat.policy.on_drift == "exclude"
    assert rows[0]["decision"] == "excluded" and rows[0]["decision_source"] == "politique"


def test_stop_cancels_remaining_rounds(tmp_path):
    strat, logger, _ = _strategy(tmp_path, {"stop": True})
    assert strat.configure_fit(1, None, None) == []
    assert strat.cancelled_rounds[1] == "run arrêté par le coordinateur"
    state = json.loads((tmp_path / "run" / "round_state.json").read_text(encoding="utf-8"))
    assert state["state"] == "annule"
