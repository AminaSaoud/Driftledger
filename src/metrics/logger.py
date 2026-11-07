"""Journalisation des résultats d'un run en CSV."""
import csv
from pathlib import Path


class RunLogger:
    def __init__(self, run_dir):
        self.run_dir = Path(run_dir)
        self.run_dir.mkdir(parents=True, exist_ok=True)
        self.client_rows = []
        self.global_rows = []

    def log_client(self, **row):
        """Une ligne par client et par round (accuracy, f1, drift, décision...)."""
        self.client_rows.append(row)

    def log_global(self, **row):
        """Une ligne par round pour le modèle global."""
        self.global_rows.append(row)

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