"""Tests du journal blockchain.

Les tests ``Web3Ledger`` utilisent le réseau Besu local (fixtures de
conftest.py) et sont ignorés s'il n'est pas lancé.
"""
import numpy as np
import pytest
from flwr.common import Code, FitRes, Status, ndarrays_to_parameters

import json

from eth_account import Account

from src.chain.hashing import client_pseudonym, hash_weights, to_bytes32
from src.chain.identity import client_digest, sign_digest
from src.chain.ledger import NullLedger, Web3Ledger, make_ledger, to_basis_points
from src.config import load_config
from src.fl.strategy import LoggedFedAvg
from src.metrics.logger import RunLogger

FAKE_CONTRACT = "0x" + "12" * 20
SALT = "driftledger-salt"


class FakeLedger:
    enabled = True
    address = FAKE_CONTRACT
    chain_id = 1337

    def __init__(self):
        self.calls = []

    def record_round(self, rnd, records, global_hash, n_kept, global_cid=""):
        self.calls.append((rnd, records, global_hash, n_kept, global_cid))
        return [{"round": rnd, "tx_kind": "fake", "gas_used": 1}]


class FakeIPFS:
    enabled = True

    def __init__(self):
        self.files = []

    def add_file(self, path):
        self.files.append(path.name)
        return f"bafy-{path.stem}"


def _fit_res(value, cid, claimed_hash=None, signature=None):
    w = [np.full((2, 2), value, dtype=np.float32)]
    m = {"cid": cid, "model_hash": claimed_hash or hash_weights(w),
         "acc_before": 0.73, "f1_before": 0.7, "acc_after": 0.75,
         "f1_after": 0.74, "train_loss": 0.5, "drift_detected": 0}
    if signature is not None:
        m["client_signature"] = signature
    return None, FitRes(Status(Code.OK, ""), ndarrays_to_parameters(w), 100, m)


def _strategy(tmp_path, ledger, ipfs=None, overrides=None):
    o = {"model": {"hidden_sizes": [4]}}
    o.update(overrides or {})
    cfg = load_config(overrides=o)
    X, y = np.zeros((4, 3), np.float32), np.zeros(4, np.int64)
    logger = RunLogger(tmp_path)
    strat = LoggedFedAvg(cfg, logger, (X, y), d_in=3, ledger=ledger, ipfs=ipfs)
    return strat, logger, cfg


def test_basis_points():
    assert to_basis_points(0.7312) == 7312
    assert to_basis_points(1.2) == 10000 and to_basis_points(-0.1) == 0


def test_disabled_blockchain_gives_null_ledger():
    cfg = load_config(overrides={"blockchain": {"enabled": False}})
    led = make_ledger(cfg)
    assert isinstance(led, NullLedger)
    assert led.record_round(1, [], "0x" + "00" * 32, 0) == []


def test_strategy_sends_round_to_ledger(tmp_path):
    fake = FakeLedger()
    strat, logger, cfg = _strategy(tmp_path, fake)
    strat.aggregate_fit(1, [_fit_res(3.0, 1), _fit_res(1.0, 0)], [])

    rnd, records, global_hash, n_kept, _ = fake.calls[0]
    assert rnd == 1 and n_kept == 2
    assert [r["client_id"] for r in records] == [
        client_pseudonym(0, cfg.blockchain.client_salt),
        client_pseudonym(1, cfg.blockchain.client_salt),
    ]
    assert records[0]["model_hash"] == hash_weights([np.full((2, 2), 1.0, np.float32)])
    assert global_hash == hash_weights([np.full((2, 2), 2.0, np.float32)])
    assert logger.chain_rows[0]["tx_kind"] == "fake"
    assert (tmp_path / "models" / "round_001_client_0.npz").exists()
    assert logger.client_rows[0]["hash_verified"] == 1


def test_tampered_model_is_excluded(tmp_path):
    fake = FakeLedger()
    strat, logger, _ = _strategy(tmp_path, fake)
    bad = "0x" + "ab" * 32
    strat.aggregate_fit(1, [_fit_res(1.0, 0), _fit_res(9.0, 1, claimed_hash=bad)], [])
    _, records, global_hash, n_kept, _ = fake.calls[0]
    assert n_kept == 1
    assert records[1]["decision"] == "excluded"
    assert logger.client_rows[1]["hash_verified"] == 0
    assert global_hash == hash_weights([np.full((2, 2), 1.0, np.float32)])


def test_all_excluded_round_keeps_previous_global_hash(tmp_path):
    fake = FakeLedger()
    strat, _, _ = _strategy(tmp_path, fake)
    initial = strat.global_hash
    strat.aggregate_fit(1, [_fit_res(1.0, 0, claimed_hash="0x" + "cd" * 32)], [])
    assert fake.calls[0][2] == initial and fake.calls[0][3] == 0


def test_models_go_to_ipfs_and_cids_to_the_chain(tmp_path):
    fake, ipfs = FakeLedger(), FakeIPFS()
    strat, logger, _ = _strategy(tmp_path, fake, ipfs=ipfs)
    strat.aggregate_fit(1, [_fit_res(1.0, 0), _fit_res(3.0, 1)], [])
    _, records, _, _, global_cid = fake.calls[0]
    assert [r["ipfs_cid"] for r in records] == ["bafy-round_001_client_0",
                                                "bafy-round_001_client_1"]
    assert global_cid == "bafy-round_001_global"
    assert strat.global_cids[1] == global_cid
    assert logger.client_rows[0]["ipfs_cid"] == "bafy-round_001_client_0"


# ---------- identité niveau 2 (signatures des clients) ----------

def _signing_setup(tmp_path):
    """Deux clients avec leurs clés ; le serveur ne lit que addresses.json."""
    keys_dir = tmp_path / "clients"
    keys_dir.mkdir()
    accounts = [Account.create(), Account.create()]
    for k, a in enumerate(accounts):
        (keys_dir / f"client_{k}.key").write_text("0x" + a.key.hex().removeprefix("0x"))
    (keys_dir / "addresses.json").write_text(
        json.dumps({str(k): a.address for k, a in enumerate(accounts)}))
    overrides = {"blockchain": {"enabled": True, "client_signatures": True,
                                "client_keys_dir": str(keys_dir), "client_salt": SALT}}
    return accounts, overrides


def _sig(key, rnd, cid, value):
    mh = hash_weights([np.full((2, 2), value, dtype=np.float32)])
    digest = client_digest(1337, FAKE_CONTRACT, rnd, client_pseudonym(cid, SALT), mh)
    return sign_digest(key, digest)


def test_server_sends_contract_address_when_signatures_are_on(tmp_path):
    _, overrides = _signing_setup(tmp_path)
    strat, _, _ = _strategy(tmp_path / "run", FakeLedger(), overrides=overrides)
    assert strat._fit_config(4) == {"server_round": 4, "contract_address": FAKE_CONTRACT,
                                    "chain_id": 1337}


def test_valid_signatures_are_kept_and_forwarded(tmp_path):
    accounts, overrides = _signing_setup(tmp_path)
    fake = FakeLedger()
    strat, logger, _ = _strategy(tmp_path / "run", fake, overrides=overrides)
    s0, s1 = _sig(accounts[0].key, 1, 0, 1.0), _sig(accounts[1].key, 1, 1, 3.0)
    strat.aggregate_fit(1, [_fit_res(1.0, 0, signature=s0), _fit_res(3.0, 1, signature=s1)], [])
    _, records, _, n_kept, _ = fake.calls[0]
    assert n_kept == 2
    assert [r["signature"] for r in records] == [s0, s1]
    assert [row["signature_valid"] for row in logger.client_rows] == [1, 1]


def test_wrong_or_missing_signature_is_excluded(tmp_path):
    accounts, overrides = _signing_setup(tmp_path)
    fake = FakeLedger()
    strat, logger, _ = _strategy(tmp_path / "run", fake, overrides=overrides)
    stolen = _sig(accounts[1].key, 1, 0, 1.0)          # client 0 signé avec la clé du client 1
    strat.aggregate_fit(1, [_fit_res(1.0, 0, signature=stolen), _fit_res(3.0, 1, signature="")], [])
    _, records, _, n_kept, _ = fake.calls[0]
    assert n_kept == 0
    assert [r["decision"] for r in records] == ["excluded", "excluded"]
    assert [row["signature_valid"] for row in logger.client_rows] == [0, 0]


def test_client_signs_with_its_own_key(tmp_path, monkeypatch):
    """FLClient.fit signe le hash de son modèle quand le serveur envoie le contrat."""
    from src.fl import client as client_module
    from src.fl.client import FLClient
    from src.chain.identity import recover_signer
    from src.models.training import get_weights

    accounts, overrides = _signing_setup(tmp_path)
    cfg = load_config(overrides={**overrides, "model": {"hidden_sizes": [4]},
                                 "fl": {"n_rounds": 2, "local_epochs": 1},
                                 "data": {"stream": {"enabled": False}}})
    rng = np.random.default_rng(0)
    X = rng.normal(size=(40, 3)).astype(np.float32)
    y = rng.integers(0, 2, 40).astype(np.int64)
    data = {"X_train": X, "y_train": y, "X_val": X[:10], "y_val": y[:10]}
    monkeypatch.setattr(client_module, "train_local", lambda *a, **k: 0.0)
    c = FLClient(1, cfg, [None, data])
    _, _, m = c.fit(get_weights(c.model), {"server_round": 1,
                                           "contract_address": FAKE_CONTRACT,
                                           "chain_id": 1337})
    digest = client_digest(1337, FAKE_CONTRACT, 1, client_pseudonym(1, SALT), m["model_hash"])
    assert recover_signer(digest, m["client_signature"]) == accounts[1].address


# ---------- intégration avec le réseau Besu ----------

def _records(n=3):
    return [{
        "client_id": client_pseudonym(c, "test"),
        "model_hash": hash_weights([np.full(3, c, np.float32)]),
        "acc_before": 0.7, "acc_after": 0.75, "f1_after": 0.74,
        "drift_detected": c == 0, "decision": "downweighted" if c == 0 else "kept",
    } for c in range(n)]


@pytest.mark.parametrize("mode", ["batch", "per_client"])
def test_web3_ledger_round_trip(new_ledger, mode):
    led = new_ledger(mode)
    gh = hash_weights([np.ones(3, np.float32)])
    rows = led.record_round(1, _records(), gh, 3, global_cid="bafy-global-1")
    assert len(rows) == (1 if mode == "batch" else 4)
    assert all(r["gas_used"] > 0 and r["calldata_bytes"] > 0 for r in rows)

    c = led.contract.functions
    assert c.verifyGlobal(1, to_bytes32(gh)).call() is True
    assert c.verifyGlobal(1, to_bytes32("0x" + "11" * 32)).call() is False
    r0 = _records()[0]
    assert c.verifyLocal(1, to_bytes32(r0["client_id"]), to_bytes32(r0["model_hash"])).call()
    assert c.clientCount(1).call() == 3

    events = led.contract.events.ClientUpdate().get_logs(from_block=rows[0]["block"])
    assert len(events) == 3 and events[0].args.decision == 2
    info = led.info()
    assert info["address"] == led.address and info["chain_id"] == 1337


def test_make_ledger_signs_with_configured_key(besu):
    from eth_account import Account
    cfg, key = besu
    led = make_ledger(cfg)
    assert led.server == Account.from_key(key).address
    assert led.contract.functions.server().call() == led.server


def test_wrong_chain_id_is_refused(besu):
    cfg, key = besu
    bc = cfg.blockchain
    with pytest.raises(ValueError):
        Web3Ledger(bc.rpc_url, bc.contract_info, key, chain_id=1, mode="batch")
