import numpy as np
import pytest

from src.config import load_config
from src.data.drift_injector import apply_drift, drift_alpha, new_concept_test

FEATURES = ["ap_hi", "weight", "bmi", "age"]


def _cfg(seed=7, **drift):
    values = {
        "enabled": True,
        "round": 3,
        "clients": [0],
        "type": "label_flip",
        "speed": "sudden",
        "gradual_duration": 4,
        "intensity": 1.0,
        "flip_feature": "ap_hi",
        "flip_threshold": 0.0,
        "features": ["weight", "bmi"],
        "shift_magnitude": 1.0,
        "noise_std": 0.5,
    }
    values.update(drift)
    return load_config(overrides={"seed": seed, "drift": values})


def _data(n=500, seed=0):
    rng = np.random.default_rng(seed)
    X = rng.normal(size=(n, len(FEATURES))).astype(np.float32)
    y = rng.integers(0, 2, n).astype(np.int64)
    return X, y


def test_before_drift_returns_the_same_arrays():
    cfg = _cfg(round=5)
    X, y = _data()

    X_out, y_out, alpha = apply_drift(X, y, cfg, 0, 4, "train", FEATURES)

    assert alpha == 0.0
    assert X_out is X
    assert y_out is y
    np.testing.assert_array_equal(X_out, X)
    np.testing.assert_array_equal(y_out, y)


def test_client_not_in_drift_list_is_never_modified():
    cfg = _cfg(round=3, clients=[0])
    X, y = _data()

    X_out, y_out, alpha = apply_drift(X, y, cfg, 1, 10, "train", FEATURES)

    assert alpha == 0.0
    assert X_out is X
    assert y_out is y


def test_inputs_are_never_modified_in_place():
    X, y = _data()
    X_ref, y_ref = X.copy(), y.copy()

    for drift_type in ("label_flip", "feature_shift", "noise"):
        cfg = _cfg(type=drift_type, intensity=0.5)
        apply_drift(X, y, cfg, 0, 3, "train", FEATURES)
        np.testing.assert_array_equal(X, X_ref)
        np.testing.assert_array_equal(y, y_ref)


def test_same_seed_gives_same_result_and_other_seed_differs():
    X, y = _data()
    cfg_a = _cfg(seed=7, type="feature_shift", intensity=0.5)
    cfg_b = _cfg(seed=8, type="feature_shift", intensity=0.5)

    X_a1, _, _ = apply_drift(X, y, cfg_a, 0, 3, "train", FEATURES)
    X_a2, _, _ = apply_drift(X, y, cfg_a, 0, 3, "train", FEATURES)
    X_b, _, _ = apply_drift(X, y, cfg_b, 0, 3, "train", FEATURES)

    np.testing.assert_array_equal(X_a1, X_a2)
    assert not np.array_equal(X_a1, X_b)


def test_sudden_and_gradual_alpha():
    d = _cfg(speed="sudden", round=3).drift
    assert drift_alpha(d, 2) == 0.0
    assert drift_alpha(d, 3) == 1.0
    assert drift_alpha(d, 8) == 1.0

    d = _cfg(speed="gradual", round=3, gradual_duration=4).drift
    assert drift_alpha(d, 2) == 0.0
    assert [drift_alpha(d, r) for r in (3, 4, 5, 6)] == pytest.approx(
        [0.25, 0.5, 0.75, 1.0]
    )
    assert drift_alpha(d, 7) == 1.0


def test_invalid_speed_and_type_raise():
    d = _cfg(speed="random", round=3).drift
    with pytest.raises(ValueError):
        drift_alpha(d, 3)

    cfg = _cfg(type="unknown", round=3)
    with pytest.raises(ValueError):
        apply_drift(*_data(), cfg, 0, 3, "train", FEATURES)


def test_gradual_touched_rows_are_nested():
    cfg = _cfg(
        type="feature_shift", speed="gradual", round=3,
        gradual_duration=4, intensity=1.0, features=["weight"],
    )
    X, y = _data()

    X_r3, _, _ = apply_drift(X, y, cfg, 0, 3, "train", FEATURES)
    X_r4, _, _ = apply_drift(X, y, cfg, 0, 4, "train", FEATURES)

    touched_r3 = np.any(X_r3 != X, axis=1)
    touched_r4 = np.any(X_r4 != X, axis=1)

    assert touched_r3.sum() > 0
    assert np.all(touched_r4[touched_r3])
    assert touched_r4.sum() >= touched_r3.sum()


def test_label_flip_changes_only_the_subgroup_labels():
    cfg = _cfg(
        type="label_flip", round=3, intensity=1.0,
        flip_feature="ap_hi", flip_threshold=0.0,
    )
    X, y = _data()

    X_out, y_out, alpha = apply_drift(X, y, cfg, 0, 3, "train", FEATURES)

    subgroup = X[:, FEATURES.index("ap_hi")] > 0.0
    expected = y.copy()
    expected[subgroup] = 1 - expected[subgroup]

    assert alpha == 1.0
    np.testing.assert_array_equal(X_out, X)          # X inchangé
    np.testing.assert_array_equal(y_out, expected)
    np.testing.assert_array_equal(y_out[~subgroup], y[~subgroup])


def test_feature_shift_changes_only_listed_columns():
    cfg = _cfg(
        type="feature_shift", round=3, intensity=1.0,
        features=["weight", "bmi"], shift_magnitude=1.0,
    )
    X, y = _data()

    X_out, y_out, _ = apply_drift(X, y, cfg, 0, 3, "train", FEATURES)

    cols = [FEATURES.index("weight"), FEATURES.index("bmi")]
    other = [i for i in range(len(FEATURES)) if i not in cols]
    np.testing.assert_allclose(X_out[:, cols], X[:, cols] + 1.0)
    np.testing.assert_array_equal(X_out[:, other], X[:, other])
    np.testing.assert_array_equal(y_out, y)


def test_train_and_val_use_different_draws():
    cfg = _cfg(type="feature_shift", round=3, intensity=0.5, features=["weight"])
    X, y = _data()

    X_train, _, _ = apply_drift(X, y, cfg, 0, 3, "train", FEATURES)
    X_val, _, _ = apply_drift(X, y, cfg, 0, 3, "val", FEATURES)

    touched_train = np.any(X_train != X, axis=1)
    touched_val = np.any(X_val != X, axis=1)

    assert touched_train.sum() > 0
    assert touched_val.sum() > 0
    assert not np.array_equal(touched_train, touched_val)


def test_new_concept_test_applies_full_drift():
    cfg = _cfg(type="label_flip", flip_feature="ap_hi", flip_threshold=0.0)
    X, y = _data()

    X_new, y_new = new_concept_test(X, y, cfg, FEATURES)

    subgroup = X[:, FEATURES.index("ap_hi")] > 0.0
    expected = y.copy()
    expected[subgroup] = 1 - expected[subgroup]
    np.testing.assert_array_equal(X_new, X)
    np.testing.assert_array_equal(y_new, expected)
