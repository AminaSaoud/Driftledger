import numpy as np
import pytest
from flwr.common import Code, FitRes, Status, ndarrays_to_parameters, parameters_to_ndarrays

from src.chain.hashing import hash_weights
from src.config import load_config
from src.fl.drift_policy import DriftPolicy
from src.fl.strategy import LoggedFedAvg
from src.metrics.logger import RunLogger


def _run(policy, rounds):
    """rounds : liste de (acc_before, drift_detected) pour un seul client (cid 0)."""
    return [policy.decide_client(r, 0, 500, acc, det)
            for r, (acc, det) in enumerate(rounds, start=1)]


HEALTHY = [(0.73, False)] * 4            # erreur 0.27 -> e_ref = 0.27


def test_no_detection_keeps_everyone():
    out = _run(DriftPolicy("exclude"), HEALTHY + [(0.50, False)])
    assert all(d.decision == "kept" and d.weight == 500 for d in out)
    assert not any(d.flagged for d in out)


def test_keep_flags_but_aggregates_normally():
    out = _run(DriftPolicy("keep"), HEALTHY + [(0.53, True)])
    last = out[-1]
    assert last.flagged and last.decision == "kept" and last.weight == 500
    assert last.delta_e == pytest.approx(0.20)


def test_exclude_removes_flagged_client():
    out = _run(DriftPolicy("exclude"), HEALTHY + [(0.53, True)])
    assert out[-1].decision == "excluded" and out[-1].weight == 0
    assert out[-1].e_ref == pytest.approx(0.27)


def test_downweight_follows_severity():
    p = DriftPolicy("downweight", min_factor=0.05, severity_slope=2.0)
    out = _run(p, HEALTHY + [(0.53, True), (0.63, False)])
    # delta_e = 0.47 - 0.27 = 0.20 -> facteur 0.6 -> poids 300
    assert out[-2].decision == "downweighted"
    assert out[-2].factor == pytest.approx(0.6)
    assert out[-2].weight == 300
    # round suivant, sans nouvelle alerte : toujours marqué, gravité recalculée
    assert out[-1].decision == "downweighted"
    assert out[-1].factor == pytest.approx(0.8)
    assert out[-1].weight == 400


def test_downweight_factor_is_floored_and_weight_at_least_one():
    p = DriftPolicy("downweight", min_factor=0.05)
    d = p.decide_client(1, 0, 10, 0.73, False)
    d = p.decide_client(2, 0, 10, 0.10, True)     # delta_e = 0.63 -> plancher
    assert d.factor == pytest.approx(0.05)
    assert d.weight == 1                           # round(0.5) = 0 -> 1


def test_client_recovers_when_performance_is_back():
    p = DriftPolicy("exclude", recovery_tolerance=0.02)
    out = _run(p, HEALTHY + [(0.53, True), (0.60, False), (0.72, False)])
    assert [d.decision for d in out[-3:]] == ["excluded", "excluded", "kept"]
    assert out[-1].flagged is False


def test_detection_without_measurable_degradation_is_ignored():
    out = _run(DriftPolicy("exclude"), HEALTHY + [(0.74, True)])
    assert out[-1].decision == "kept" and not out[-1].flagged


def test_reference_uses_only_last_healthy_rounds():
    p = DriftPolicy("exclude", reference_window=2)
    rounds = [(0.50, False), (0.80, False), (0.80, False), (0.60, True)]
    assert _run(p, rounds)[-1].e_ref == pytest.approx(0.20)


def test_unknown_policy_is_rejected():
    with pytest.raises(ValueError):
        DriftPolicy("ignore")


# ---------- intégration avec LoggedFedAvg ----------

def _fit_res(value, cid, acc_before, detected, n=100):
    weights = [np.full((2, 2), value, dtype=np.float32)]
    metrics = {"cid": cid, "model_hash": hash_weights(weights),
               "acc_before": acc_before, "f1_before": 0.0,
               "acc_after": 0.0, "f1_after": 0.0, "train_loss": 0.0,
               "drift_detected": detected}
    return (None, FitRes(Status(Code.OK, ""), ndarrays_to_parameters(weights), n, metrics))


def _strategy(tmp_path, on_drift):
    cfg = load_config(overrides={
        "model": {"hidden_sizes": [4]},
        "strategy": {"on_drift": on_drift},
    })
    X = np.zeros((4, 3), dtype=np.float32)
    y = np.zeros(4, dtype=np.int64)
    logger = RunLogger(tmp_path)
    return LoggedFedAvg(cfg, logger, (X, y), d_in=3), logger


def _aggregate(strategy, rnd, detected_1):
    res = [_fit_res(1.0, 0, 0.73, False), _fit_res(3.0, 1, 0.53 if detected_1 else 0.73, detected_1)]
    params, _ = strategy.aggregate_fit(rnd, res, [])
    return params


def test_strategy_exclude_and_downweight_change_aggregation(tmp_path):
    expected = {"keep": 2.0, "exclude": 1.0, "downweight": (100 + 3 * 60) / 160}
    for policy, value in expected.items():
        strat, logger = _strategy(tmp_path / policy, policy)
        for rnd in range(1, 4):
            _aggregate(strat, rnd, False)
        params = _aggregate(strat, 4, True)      # client 1 : delta_e = 0.20
        agg = parameters_to_ndarrays(params)[0]
        assert np.allclose(agg, value), policy
        last = logger.client_rows[-1]
        assert last["decision"] == {"keep": "kept", "exclude": "excluded",
                                    "downweight": "downweighted"}[policy]
        assert last["flagged"] == 1


def test_strategy_all_excluded_keeps_previous_model(tmp_path):
    strat, logger = _strategy(tmp_path, "exclude")
    strat.aggregate_fit(1, [_fit_res(1.0, 0, 0.73, False)], [])
    params, _ = strat.aggregate_fit(2, [_fit_res(1.0, 0, 0.40, True)], [])
    assert params is None                      # Flower garde le modèle précédent
    assert logger.client_rows[-1]["decision"] == "excluded"
