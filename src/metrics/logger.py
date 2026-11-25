"""Journalisation des résultats d'un run en CSV."""
import csv
from pathlib import Path

import numpy as np


class RunLogger:
    def __init__(self, run_dir):
        self.run_dir = Path(run_dir)
        self.run_dir.mkdir(parents=True, exist_ok=True)
        self.client_rows = []
        self.global_rows = []
        self.chain_rows = []
        self.models_dir = self.run_dir / "models"

    def log_client(self, **row):
        """Une ligne par client et par round (accuracy, f1, drift, décision...)."""
        self.client_rows.append(row)

    def log_global(self, **row):
        """Une ligne par round pour le modèle global."""
        self.global_rows.append(row)

    def log_chain(self, **row):
        """Une ligne par transaction blockchain (gas, latence, octets)."""
        self.chain_rows.append(row)

    def save_model(self, name, weights):
        """Sauvegarde les poids dans models/<name>.npz (arr_0, arr_1, ... dans l'ordre)."""
        self.models_dir.mkdir(parents=True, exist_ok=True)
        path = self.models_dir / f"{name}.npz"
        np.savez(path, *weights)
        return path

    @staticmethod
    def _write(path, rows):
        if not rows:
            return
        fields = []
        for r in rows:                      # union des colonnes, ordre d'apparition
            for k in r:
                if k not in fields:
                    fields.append(k)
        with open(path, "w", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=fields)
            w.writeheader()
            w.writerows(rows)

    def save(self):
        self._write(self.run_dir / "metrics_clients.csv", self.client_rows)
        self._write(self.run_dir / "metrics_global.csv", self.global_rows)
        self._write(self.run_dir / "chain_overhead.csv", self.chain_rows)