"""Tests IPFS : nœud Kubo local (ignorés s'il n'est pas lancé)."""
import numpy as np
import pytest

from src.chain.hashing import hash_weights, load_model_file
from src.chain.ipfs import IPFSClient, NullIPFS, make_ipfs
from src.config import load_config
from src.metrics.logger import RunLogger

API = "http://127.0.0.1:5001"


@pytest.fixture(scope="module")
def ipfs():
    try:
        return IPFSClient(API, timeout=5)
    except ConnectionError:
        pytest.skip("nœud IPFS absent (cd blockchain/besu ; docker compose up -d)")


def test_disabled_ipfs_gives_empty_cid():
    cfg = load_config(overrides={"ipfs": {"enabled": False}})
    assert isinstance(make_ipfs(cfg), NullIPFS)
    assert make_ipfs(cfg).add_file("nimporte.npz") == ""


def test_model_round_trip_through_ipfs(ipfs, tmp_path):
    w = [np.random.default_rng(0).normal(size=(4, 3)).astype(np.float32)]
    path = RunLogger(tmp_path).save_model("round_001_client_0", w)
    cid = ipfs.add_file(path)
    assert cid.startswith("baf")                 # CIDv1 (bafk… ou bafy… selon la taille)

    back = tmp_path / "from_ipfs.npz"
    back.write_bytes(ipfs.cat(cid))
    assert hash_weights(load_model_file(back)) == hash_weights(w)


def test_same_content_same_cid(ipfs):
    assert ipfs.add_bytes(b"driftledger") == ipfs.add_bytes(b"driftledger")
    assert ipfs.add_bytes(b"driftledger") != ipfs.add_bytes(b"driftledger!")
