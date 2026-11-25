import numpy as np

from src.config import load_config
from src.drift.detectors import (
    ADWINDetector, load_detector, make_detector, reset_detectors, save_detector,
)


def _errors(rate, n, rng):
    return (rng.random(n) < rate).astype(int)


def test_stable_stream_gives_no_detection():
    rng = np.random.default_rng(0)
    det = ADWINDetector(delta=0.002, warmup_rounds=0)
    verdicts = [det.update_round(_errors(0.27, 2000, rng), r)["detected"]
                for r in range(1, 11)]
    assert not any(verdicts)


def test_abrupt_increase_is_detected_at_the_right_round():
    rng = np.random.default_rng(0)
    det = ADWINDetector(delta=0.002, warmup_rounds=0)
    verdicts = []
    for r in range(1, 16):
        rate = 0.27 if r < 10 else 0.50
        verdicts.append(det.update_round(_errors(rate, 2000, rng), r)["detected"])
    assert not any(verdicts[:9])        # rien avant le round 10
    assert any(verdicts[9:12])          # alerte dans les 3 rounds qui suivent


def test_decrease_of_error_is_not_a_drift():
    rng = np.random.default_rng(0)
    det = ADWINDetector(delta=0.002, warmup_rounds=0)
    verdicts = []
    for r in range(1, 11):
        rate = 0.45 if r <= 5 else 0.27     # le modèle s'améliore
        verdicts.append(det.update_round(_errors(rate, 2000, rng), r)["detected"])
    assert not any(verdicts)


def test_warmup_rounds_are_ignored():
    rng = np.random.default_rng(0)
    det = ADWINDetector(delta=0.002, warmup_rounds=5)
    det.update_round(_errors(0.2, 3000, rng), 1)
    res = det.update_round(_errors(0.6, 3000, rng), 2)
    assert res["detected"] is False


def test_state_survives_save_and_reload(tmp_path):
    cfg = load_config(overrides={
        "detection": {"enabled": True, "method": "adwin"},
        "output_dir": str(tmp_path),
    })
    cfg.run_dir = str(tmp_path / "run")
    rng = np.random.default_rng(0)

    det = load_detector(cfg, 0)
    det.update_round(_errors(0.27, 2000, rng), 1)
    width_before = det._adwin.width
    save_detector(cfg, 0, det)

    again = load_detector(cfg, 0)
    assert again._adwin.width == width_before

    reset_detectors(cfg.run_dir)
    assert load_detector(cfg, 0)._adwin.width == 0


def test_factory_reads_config():
    cfg = load_config(overrides={"detection": {"method": "adwin", "adwin_delta": 0.01}})
    assert isinstance(make_detector(cfg), ADWINDetector)
    assert make_detector(cfg).delta == 0.01