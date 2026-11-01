"""Chargement et fusion des configurations YAML."""
from copy import deepcopy
from pathlib import Path
from types import SimpleNamespace

import yaml


def _deep_merge(base: dict, override: dict) -> dict:
    """Fusionne override dans base, récursivement."""
    result = deepcopy(base)
    for key, value in override.items():
        if isinstance(value, dict) and isinstance(result.get(key), dict):
            result[key] = _deep_merge(result[key], value)
        else:
            result[key] = value
    return result


def _to_namespace(obj):
    """Transforme les dictionnaires imbriqués en objets (cfg.fl.n_rounds)."""
    if isinstance(obj, dict):
        return SimpleNamespace(**{k: _to_namespace(v) for k, v in obj.items()})
    return obj


def _to_dict(obj):
    """Opération inverse, utile pour sauvegarder la config en YAML."""
    if isinstance(obj, SimpleNamespace):
        return {k: _to_dict(v) for k, v in vars(obj).items()}
    return obj


def load_config(scenario_path=None, overrides=None, base_path="config.yaml"):
    """
    Charge la config de base, puis applique :
      1. le fichier de scénario (optionnel),
      2. un dictionnaire d'overrides (optionnel, ex. {"seed": 3}).
    """
    with open(base_path, "r", encoding="utf-8") as f:
        cfg_dict = yaml.safe_load(f)

    if scenario_path is not None:
        with open(scenario_path, "r", encoding="utf-8") as f:
            scenario = yaml.safe_load(f) or {}
        cfg_dict = _deep_merge(cfg_dict, scenario)

    if overrides:
        cfg_dict = _deep_merge(cfg_dict, overrides)

    return _to_namespace(cfg_dict)


def save_config(cfg, path) -> None:
    """Sauvegarde la config utilisée (pour savoir exactement ce qui a été lancé)."""
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        yaml.safe_dump(_to_dict(cfg), f, sort_keys=False, allow_unicode=True)