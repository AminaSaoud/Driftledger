"""Détecteurs de drift lisant le flux d'erreurs 0/1 d'un client.

Le détecteur ne voit jamais les données : seulement une suite de 0 (bonne
prédiction) et de 1 (erreur) produite par le client sur sa validation locale.

Deux points importants :

1. Seule une HAUSSE du taux d'erreur est un drift. Au début de l'entraînement,
   l'erreur baisse naturellement (le modèle apprend) : ADWIN signale aussi les
   changements à la baisse, que l'on ignore ici.
2. Flower peut recréer un client à chaque round, et Ray peut le placer dans un
   autre processus. L'état du détecteur est donc sauvegardé dans un fichier
   (runs/<run>/detectors/client_<id>.pkl) et rechargé à chaque round.
"""
import pickle
import shutil
from pathlib import Path

from river import drift


class ADWINDetector:
    """ADWIN : fenêtre adaptative sur le taux d'erreur."""

    def __init__(self, delta: float = 0.002, warmup_rounds: int = 3):
        self.delta = delta
        self.warmup_rounds = warmup_rounds
        self._adwin = drift.ADWIN(delta=delta)

    def update_round(self, errors, rnd: int) -> dict:
        """Lit les erreurs 0/1 d'un round et renvoie le verdict du round.

        detected = au moins une alerte de HAUSSE d'erreur pendant ce round,
        et round > warmup_rounds (les premiers rounds sont ignorés).
        """
        raw_alarms = 0
        degradation = False
        for e in errors:
            before = self._adwin.estimation
            self._adwin.update(int(e))
            if self._adwin.drift_detected:
                raw_alarms += 1
                # Après une alerte, la fenêtre ne garde que la partie récente.
                # Si sa moyenne est plus haute qu'avant, l'erreur a augmenté.
                if self._adwin.estimation > before:
                    degradation = True
        return {
            "detected": bool(degradation and rnd > self.warmup_rounds),
            "raw_alarms": raw_alarms,
            "estimation": float(self._adwin.estimation),
            "width": int(self._adwin.width),
        }


def make_detector(cfg):
    """Fabrique le détecteur choisi dans config.yaml (detection.method)."""
    method = cfg.detection.method
    if method == "adwin":
        return ADWINDetector(
            delta=cfg.detection.adwin_delta,
            warmup_rounds=getattr(cfg.detection, "warmup_rounds", 3),
        )
    raise ValueError(f"Détecteur inconnu ou pas encore implémenté : {method}")


# ---------- persistance de l'état entre les rounds ----------

def _path(cfg, cid: int):
    run_dir = getattr(cfg, "run_dir", None)
    if run_dir is None:
        return None
    return Path(run_dir) / "detectors" / f"client_{cid}.pkl"


def load_detector(cfg, cid: int):
    """Recharge le détecteur du client, ou en crée un neuf au premier round."""
    path = _path(cfg, cid)
    if path is not None and path.exists():
        with open(path, "rb") as f:
            return pickle.load(f)
    return make_detector(cfg)


def save_detector(cfg, cid: int, detector) -> None:
    path = _path(cfg, cid)
    if path is None:
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "wb") as f:
        pickle.dump(detector, f)


def reset_detectors(run_dir) -> None:
    """Efface les états d'un run précédent (à appeler au début d'un run)."""
    shutil.rmtree(Path(run_dir) / "detectors", ignore_errors=True)