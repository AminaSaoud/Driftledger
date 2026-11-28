"""Canal de contrôle entre le portail (coordinateur) et le serveur FL en cours.

Le portail écrit un fichier JSON (``cfg.control_file``) ; le serveur FL le
relit au début de chaque round et à l'agrégation. Aucun appel réseau, aucune
dépendance : un run lancé sans portail n'a pas de fichier de contrôle et se
comporte exactement comme avant (rounds automatiques, aucune intervention).

Contenu du fichier (toutes les clés sont facultatives) :

    {
      "mode": "auto" | "manuel",     # manuel : chaque round attend d'être ouvert
      "open_until": 3,               # mode manuel : rounds autorisés jusqu'à 3 inclus
      "stop": false,                 # arrêter le run : les rounds suivants sont annulés
      "quorum": 2,                   # minimum de participants retenus, sinon round annulé
      "policy": {"on_drift": "exclude", "recovery_tolerance": 0.02, ...},
      "overrides": {"1": {"decision": "excluded", "factor": null,
                          "scope": "next" | "until_revoked", "reason": "...",
                          "from_round": 7}},
      "suspended": [2],              # organisations écartées de l'agrégation
      "revoked": [3],                # écartées ET révoquées sur le contrat
      "version": 12                  # incrémenté à chaque écriture
    }

L'état des rounds est publié en retour dans ``runs/<run>/round_state.json``
(``RoundState``) pour que le portail affiche la machine à états :

    planifie -> collecte -> agregation -> publication -> termine
                                 \\-> annule (quorum non atteint, run arrêté)
"""
import json
import os
import tempfile
import time
from pathlib import Path

STATES = ("planifie", "collecte", "agregation", "publication", "termine", "annule")


def write_json_atomic(path, data) -> None:
    """Écriture atomique (fichier temporaire puis remplacement) : le lecteur ne
    voit jamais un JSON à moitié écrit."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=".tmp_", suffix=".json")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
        for _ in range(20):                       # Windows : le lecteur peut tenir le fichier
            try:
                os.replace(tmp, path)
                return
            except PermissionError:
                time.sleep(0.05)
        os.replace(tmp, path)
    finally:
        if os.path.exists(tmp):
            os.remove(tmp)


def read_json(path, default=None):
    path = Path(path) if path else None
    if path is None or not path.exists():
        return default
    for _ in range(5):
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, PermissionError):
            time.sleep(0.05)                      # écriture concurrente : on réessaie
    return default


class Control:
    """Lecture du fichier de contrôle (relu à chaque appel)."""

    def __init__(self, path):
        self.path = Path(path) if path else None

    def read(self) -> dict:
        return read_json(self.path, {}) or {}

    @property
    def enabled(self) -> bool:
        return self.path is not None

    def wait_until_open(self, rnd: int, on_wait=None, poll_s=0.5, max_wait_s=None) -> str:
        """Mode manuel : bloque jusqu'à ce que le round soit ouvert.

        Renvoie "open" ou "stop". En mode auto, renvoie "open" immédiatement.
        ``on_wait`` est appelé une fois quand on commence à attendre.
        """
        waited, notified = 0.0, False
        while True:
            c = self.read()
            if c.get("stop"):
                return "stop"
            if c.get("mode", "auto") != "manuel" or int(c.get("open_until", 0)) >= rnd:
                return "open"
            if not notified and on_wait:
                on_wait()
                notified = True
            if max_wait_s is not None and waited >= max_wait_s:
                return "timeout"
            time.sleep(poll_s)
            waited += poll_s


class RoundState:
    """État courant et historique des rounds, écrit dans runs/<run>/round_state.json."""

    def __init__(self, run_dir, n_rounds: int, mode: str = "auto"):
        self.path = Path(run_dir) / "round_state.json" if run_dir else None
        self.data = {"n_rounds": n_rounds, "mode": mode, "round": 0, "state": "planifie",
                     "updated_at": time.time(), "history": {}}

    def set(self, rnd: int, state: str, **info) -> None:
        assert state in STATES, state
        now = time.time()
        h = self.data["history"].setdefault(str(rnd), {"round": rnd, "transitions": []})
        h["transitions"].append({"state": state, "ts": now})
        h["state"] = state
        h.update(info)
        self.data.update(round=rnd, state=state, updated_at=now)
        if self.path is not None:
            write_json_atomic(self.path, self.data)

    def mode(self, mode: str) -> None:
        self.data["mode"] = mode
