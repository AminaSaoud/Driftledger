import numpy as np
import pytest

from src.config import load_config
from src.fl import client as client_module
from src.fl.client import FLClient
from src.models.training import get_weights


def _cfg(**stream):
    return load_config(overrides={
        "model": {"hidden_sizes": [8]},
        "fl": {"n_rounds": 4, "local_epochs": 1},
        "data": {"stream": stream},
    })


def _client_data(n=200, d=5, n_val=40):
    rng = np.random.default_rng(0)
    X = rng.normal(size=(n, d)).astype(np.float32)
    y = rng.integers(0, 2, n).astype(np.int64)
    return {
        "X_train": X,
        "y_train": y,
        "X_val": X[:n_val].copy(),
        "y_val": y[:n_val].copy(),
    }


@pytest.fixture
def captured(monkeypatch):
    calls = {"train": [], "eval": []}

    def fake_train_local(model, X, y, **kwargs):
        calls["train"].append((X.copy(), y.copy()))
        return 0.0

    def fake_evaluate(model, X, y):
        calls["eval"].append((X.copy(), y.copy()))
        return {"accuracy": 0.5, "f1": 0.5, "loss": 0.0, "errors": []}

    monkeypatch.setattr(client_module, "train_local", fake_train_local)
    monkeypatch.setattr(client_module, "evaluate", fake_evaluate)
    return calls


def _run_rounds(client, rounds):
    params = get_weights(client.model)
    results = []
    for rnd in rounds:
        results.append(client.fit(params, {"server_round": rnd}))
    return results


def test_disabled_stream_uses_full_training_data(captured):
    data = _client_data()
    client = FLClient(0, _cfg(enabled=False), [data])

    out = _run_rounds(client, [1, 2])

    assert [n for (_, n, _) in out] == [200, 200]
    for X_batch, y_batch in captured["train"]:
        np.testing.assert_array_equal(X_batch, data["X_train"])
        np.testing.assert_array_equal(y_batch, data["y_train"])
    for _, _, metrics in out:
        assert metrics["stream_pass"] == -1
        assert metrics["stream_slot"] == -1
        assert metrics["chunk_size"] == 200
        assert metrics["n_train"] == 200
        assert metrics["passes_completed"] == 0


def test_enabled_stream_changes_slice_each_round(captured):
    data = _client_data()
    client = FLClient(0, _cfg(
        enabled=True, chunk_size=50, min_chunk_size=50, order="shuffled",
        reshuffle_each_pass=True,
    ), [data])

    out = _run_rounds(client, [1, 2, 3, 4])

    assert [n for (_, n, _) in out] == [50, 50, 50, 50]
    assert [m["stream_slot"] for (_, _, m) in out] == [0, 1, 2, 3]
    assert all(m["passes_completed"] == 0 for (_, _, m) in out)
    assert all(m["chunk_size"] == 50 for (_, _, m) in out)
    assert all(m["n_train"] == 200 for (_, _, m) in out)

    X_batches = [X for X, _ in captured["train"]]
    assert not np.array_equal(X_batches[0], X_batches[1])
    # Une passe couvre tout le jeu : 4 tranches de 50 lignes distinctes.
    stacked = np.vstack(X_batches)
    assert len(np.unique(stacked, axis=0)) == 200


def test_stream_wraps_to_next_pass(captured):
    data = _client_data()
    client = FLClient(0, _cfg(
        enabled=True, chunk_size=50, min_chunk_size=50, order="shuffled",
        reshuffle_each_pass=True,
    ), [data])

    out = _run_rounds(client, [5])

    _, n, metrics = out[0]
    assert n == 50
    assert metrics["stream_pass"] == 1
    assert metrics["stream_slot"] == 0
    assert metrics["passes_completed"] == 1


def test_validation_stays_fixed_with_stream(captured):
    data = _client_data()
    client = FLClient(0, _cfg(
        enabled=True, chunk_size=50, min_chunk_size=50, order="shuffled",
        reshuffle_each_pass=True,
    ), [data])

    _run_rounds(client, [1, 2])

    assert len(captured["eval"]) == 4   # avant + après pour chaque round
    for X_val, y_val in captured["eval"]:
        np.testing.assert_array_equal(X_val, data["X_val"])
        np.testing.assert_array_equal(y_val, data["y_val"])


def test_same_seed_and_client_give_same_slices(captured):
    data = _client_data()
    cfg = _cfg(
        enabled=True, chunk_size=50, min_chunk_size=50, order="shuffled",
        reshuffle_each_pass=True,
    )
    c1 = FLClient(0, cfg, [data])
    c2 = FLClient(0, cfg, [data])

    _run_rounds(c1, [1, 2])
    first = [X for X, _ in captured["train"]]
    captured["train"].clear()
    _run_rounds(c2, [1, 2])
    second = [X for X, _ in captured["train"]]

    for a, b in zip(first, second):
        np.testing.assert_array_equal(a, b)


def test_drift_applies_to_validation_from_drift_round(captured):
    data = _client_data()
    cfg = load_config(overrides={
        "model": {"hidden_sizes": [8]},
        "fl": {"n_rounds": 4, "local_epochs": 1},
        "data": {"stream": {"enabled": False}},
        "drift": {
            "enabled": True,
            "round": 2,
            "clients": [0],
            "type": "feature_shift",
            "speed": "sudden",
            "intensity": 1.0,
            "features": ["f0"],
            "shift_magnitude": 2.0,
        },
    })
    feature_names = ["f0", "f1", "f2", "f3", "f4"]
    client = FLClient(0, cfg, [data], feature_names=feature_names)

    out = _run_rounds(client, [1, 2])

    # Round 1 : avant et après entraînement -> validation originale.
    assert len(captured["eval"]) == 4
    for X_val, y_val in captured["eval"][:2]:
        np.testing.assert_array_equal(X_val, data["X_val"])
        np.testing.assert_array_equal(y_val, data["y_val"])

    # Round 2 : la validation est driftée AVANT l'évaluation "avant".
    expected_X = data["X_val"].copy()
    expected_X[:, 0] += 2.0
    for X_val, y_val in captured["eval"][2:]:
        np.testing.assert_array_equal(X_val, expected_X)
        np.testing.assert_array_equal(y_val, data["y_val"])

    # L'entraînement est drifté lui aussi.
    X_train_round1, _ = captured["train"][0]
    X_train_round2, _ = captured["train"][1]
    assert not np.array_equal(X_train_round1, X_train_round2)

    assert out[0][2]["drift_active"] == 0
    assert out[0][2]["drift_alpha"] == 0.0
    assert out[1][2]["drift_active"] == 1
    assert out[1][2]["drift_alpha"] == 1.0
