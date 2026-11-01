"""Outils transverses : seeds, dossiers de run, chronométrage."""
import random
import time
from contextlib import contextmanager
from pathlib import Path

import numpy as np
import torch

from src.config import save_config


def set_seed(seed: int) -> None:
    """Fixe toutes les sources d'aléatoire."""
    random.seed(seed)
    np.random.seed(seed)
    torch.manual_seed(seed)
    torch.cuda.manual_seed_all(seed)
    torch.backends.cudnn.deterministic = True
    torch.backends.cudnn.benchmark = False


def make_run_dir(cfg, scenario_name: str) -> Path:
    """Crée runs/<scénario>_<détecteur>_seed<N>/ et y sauvegarde la config."""
    detector = cfg.detection.method if cfg.detection.enabled else "nodetect"
    run_name = f"{scenario_name}_{detector}_seed{cfg.seed}"
    run_dir = Path(cfg.output_dir) / run_name
    (run_dir / "models").mkdir(parents=True, exist_ok=True)
    save_config(cfg, run_dir / "config_used.yaml")
    return run_dir


@contextmanager
def timer():
    """Mesure la durée d'un bloc.

    Utilisation :
        with timer() as t:
            ...
        print(t["seconds"])
    """
    result = {"seconds": 0.0}
    start = time.perf_counter()
    try:
        yield result
    finally:
        result["seconds"] = time.perf_counter() - start