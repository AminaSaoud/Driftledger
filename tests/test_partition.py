import numpy as np
from src.config import load_config
from src.data.partition import partition_data


def _fake_data(n=5000):
    rng = np.random.default_rng(0)
    return rng.normal(size=(n, 12)).astype(np.float32), rng.integers(0, 2, n)


def test_no_overlap_and_full_coverage():
    X, y = _fake_data()
    cfg = load_config()
    clients = partition_data(X, y, cfg)
    total = sum(len(c["y_train"]) + len(c["y_val"]) for c in clients)
    assert total == len(y)
    assert len(clients) == cfg.data.n_clients


def test_iid_balanced():
    X, y = _fake_data()
    cfg = load_config(overrides={"data": {"partition": "iid"}})
    sizes = [len(c["y_train"]) + len(c["y_val"]) for c in partition_data(X, y, cfg)]
    assert max(sizes) - min(sizes) <= 1