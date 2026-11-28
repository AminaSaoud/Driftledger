"""Côté portail du pilotage : fichiers de contrôle des runs et centre de simulation.

Un run est « pilotable » s'il a été lancé avec un fichier de contrôle
(``control_file`` dans son config_used.yaml) et qu'il n'est pas terminé. Le
portail modifie ce fichier ; le serveur FL le relit au round suivant
(src/fl/control.py). Une action sur un run terminé ou lancé hors portail est
refusée (409) : il n'y a plus personne pour l'appliquer.
"""
import subprocess
import sys
import threading
import time
from pathlib import Path

from src.fl.control import read_json, write_json_atomic

SCENARIOS = {
    "A": "FL normal (sans drift)",
    "B": "Drift, sans détection",
    "C": "Drift + détection, clients gardés (keep)",
    "D": "Drift + détection, clients exclus (exclude)",
    "E": "Drift + détection, clients pondérés (downweight)",
}


class NotControllable(Exception):
    pass


def control_path(run) -> Path | None:
    p = run.config().get("control_file")
    return Path(p) if p else None


def is_finished(run) -> bool:
    s = run.summary()
    return bool(s["n_rounds"]) and s["rounds_done"] >= s["n_rounds"]


def read_control(run) -> dict:
    p = control_path(run)
    return (read_json(p, {}) or {}) if p else {}


def update_control(run, fn) -> dict:
    """Applique fn(control) au fichier de contrôle du run, s'il est pilotable."""
    p = control_path(run)
    if p is None:
        raise NotControllable("Ce run n'a pas été lancé depuis le portail : il ne peut pas être piloté.")
    if is_finished(run):
        raise NotControllable("Ce run est terminé : plus aucun round à piloter.")
    c = read_json(p, {}) or {}
    fn(c)
    c["version"] = int(c.get("version", 0)) + 1
    c["updated_at"] = time.time()
    write_json_atomic(p, c)
    return c


class SimulationManager:
    """Un seul run à la fois, lancé en sous-processus (experiments/run_controlled.py)."""

    def __init__(self, control_dir, log_dir, python=None, repo_root="."):
        self.control_dir = Path(control_dir)
        self.log_dir = Path(log_dir)
        self.python = python or sys.executable
        self.repo_root = Path(repo_root)
        self.proc = None
        self.current = None
        self._lock = threading.Lock()

    def status(self) -> dict:
        with self._lock:
            if self.current is None:
                return {"running": False}
            code = self.proc.poll() if self.proc else None
            log = self.log_dir / f"{self.current['name']}.log"
            tail = []
            if log.exists():
                lines = log.read_text(encoding="utf-8", errors="replace").splitlines()
                tail = [l for l in lines if "raylet" not in l and l.strip()][-25:]
            return {**self.current, "running": code is None, "exit_code": code, "log_tail": tail}

    def start(self, params: dict, initial_control: dict) -> dict:
        with self._lock:
            if self.proc is not None and self.proc.poll() is None:
                raise RuntimeError("Un run est déjà en cours : arrêtez-le avant d'en lancer un autre.")
            scenario = params["scenario"]
            name = f"sim-{scenario}-{time.strftime('%Y%m%d-%H%M%S')}"
            ctl = self.control_dir / f"{name}.json"
            write_json_atomic(ctl, {**initial_control, "version": 1, "updated_at": time.time()})
            cmd = [self.python, "experiments/run_controlled.py", "--scenario", scenario,
                   "--name", name, "--control", str(ctl.resolve())]
            if params.get("seed") is not None:
                cmd += ["--seed", str(int(params["seed"]))]
            if params.get("n_rounds"):
                cmd += ["--n-rounds", str(int(params["n_rounds"]))]
            if params.get("blockchain"):
                cmd += ["--blockchain", "--mode", params.get("blockchain_mode", "batch")]
            if params.get("ipfs"):
                cmd.append("--ipfs")
            self.log_dir.mkdir(parents=True, exist_ok=True)
            log = open(self.log_dir / f"{name}.log", "w", encoding="utf-8")
            flags = subprocess.CREATE_NEW_PROCESS_GROUP if sys.platform == "win32" else 0
            self.proc = subprocess.Popen(cmd, cwd=self.repo_root, stdout=log,
                                         stderr=subprocess.STDOUT, creationflags=flags)
            self.current = {"name": name, "scenario": scenario, "params": params,
                            "control_file": str(ctl), "started_at": time.time(), "pid": self.proc.pid}
            return dict(self.current)

    def stop(self, grace_s: float = 60) -> dict:
        """Arrêt propre : stop=True dans le contrôle (rounds suivants annulés),
        puis arrêt forcé du processus s'il ne s'est pas terminé à temps."""
        with self._lock:
            if self.current is None or self.proc is None or self.proc.poll() is not None:
                raise RuntimeError("Aucun run en cours.")
            ctl = Path(self.current["control_file"])
            c = read_json(ctl, {}) or {}
            c.update(stop=True, version=int(c.get("version", 0)) + 1, updated_at=time.time())
            write_json_atomic(ctl, c)
            proc = self.proc

        def killer():
            try:
                proc.wait(timeout=grace_s)
            except subprocess.TimeoutExpired:
                proc.terminate()
        threading.Thread(target=killer, daemon=True).start()
        return {"stopping": True, "name": self.current["name"]}
