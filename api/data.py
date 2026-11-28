"""Lecture des résultats des runs (runs/<run>/) pour le portail.

Tout est lu à la demande depuis les CSV écrits par la simulation, donc un run
en cours apparaît au fur et à mesure (les CSV sont réécrits à chaque round).
Les colonnes absentes des anciens runs sont tolérées (valeurs None).

Ne JAMAIS exposer aux organisations les colonnes de vérité terrain de la
simulation (drift_active, drift_alpha) : un vrai hôpital ne les connaît pas.
"""
import json
import time
from pathlib import Path

import numpy as np
import pandas as pd
import yaml

HIDDEN_FROM_ORGS = {"drift_active", "drift_alpha"}

ORG_COLUMNS = [
    "round", "client", "client_id", "n_examples", "acc_before", "f1_before",
    "acc_after", "f1_after", "train_loss", "drift_detected", "detector_estimation",
    "flagged", "e_ref", "delta_e", "decision", "agg_weight", "downweight_factor",
    "decision_source", "decision_reason",
    "model_hash", "hash_verified", "signature_valid", "ipfs_cid",
    "chunk_size", "n_train", "stream_pass", "passes_completed",
]
GLOBAL_COLUMNS = ["round", "accuracy", "f1", "loss", "acc_new", "f1_new",
                  "global_model_hash", "global_model_cid", "round_status", "round_reason"]


class RunNotFound(Exception):
    pass


def _records(df: pd.DataFrame, columns) -> list:
    cols = [c for c in columns if c in df.columns]
    out = df[cols].astype(object).where(pd.notna(df[cols]), None)
    rows = out.to_dict(orient="records")
    for r in rows:
        for k, v in r.items():
            if isinstance(v, (np.integer,)):
                r[k] = int(v)
            elif isinstance(v, (np.floating,)):
                r[k] = float(v)
    return rows


class Run:
    def __init__(self, path: Path, live_window_s: int):
        self.path = path
        self.name = path.name
        self.live_window_s = live_window_s

    # ---------- fichiers ----------
    def _csv(self, name) -> pd.DataFrame:
        p = self.path / name
        if not p.exists():
            return pd.DataFrame()
        try:
            return pd.read_csv(p)
        except pd.errors.EmptyDataError:
            return pd.DataFrame()

    def clients(self) -> pd.DataFrame:
        df = self._csv("metrics_clients.csv")
        if df.empty:
            return df
        # Influence = poids d'agrégation / somme des poids du round.
        weight = df["agg_weight"] if "agg_weight" in df else df.get("n_examples")
        if weight is not None:
            df["influence"] = weight / weight.groupby(df["round"]).transform("sum").replace(0, np.nan)
        return df

    def global_(self) -> pd.DataFrame:
        return self._csv("metrics_global.csv")

    def config(self) -> dict:
        p = self.path / "config_used.yaml"
        return yaml.safe_load(p.read_text(encoding="utf-8")) if p.exists() else {}

    def chain_info(self) -> dict:
        p = self.path / "chain.json"
        return json.loads(p.read_text(encoding="utf-8")) if p.exists() else {"enabled": False}

    # ---------- résumé ----------
    def summary(self) -> dict:
        cfg = self.config()
        g = self.global_()
        n_rounds = cfg.get("fl", {}).get("n_rounds")
        done = int(g["round"].max()) if not g.empty else 0
        files = [p for p in (self.path / "metrics_global.csv", self.path / "metrics_clients.csv")
                 if p.exists()]
        mtime = max((p.stat().st_mtime for p in files), default=0)
        live = bool(n_rounds and done < n_rounds and time.time() - mtime < self.live_window_s)
        chain = self.chain_info()
        return {
            "name": self.name,
            "n_rounds": n_rounds,
            "rounds_done": done,
            "live": live,
            "updated_at": mtime,
            "n_clients": cfg.get("data", {}).get("n_clients"),
            "drift": cfg.get("drift", {}).get("enabled", False),
            "drift_round": cfg.get("drift", {}).get("round"),
            "detection": cfg.get("detection", {}).get("method")
            if cfg.get("detection", {}).get("enabled") else None,
            "policy": cfg.get("strategy", {}).get("on_drift"),
            "tolerance": cfg.get("strategy", {}).get("recovery_tolerance"),
            "reference_window": cfg.get("strategy", {}).get("reference_window"),
            "blockchain": bool(chain.get("enabled")),
            "contract": chain.get("address"),
            "ipfs": bool(chain.get("ipfs", {}).get("enabled")),
        }

    # ---------- vues par rôle ----------
    def global_metrics(self) -> list:
        g = self.global_()
        return [] if g.empty else _records(g, GLOBAL_COLUMNS)

    def org_metrics(self, cid: int) -> list:
        df = self.clients()
        if df.empty:
            return []
        mine = df[df["client"] == cid]
        return _records(mine, ORG_COLUMNS + ["influence"])

    def org_status(self, cid: int) -> dict:
        summary = self.summary()
        mine = self.org_metrics(cid)
        g = self.global_metrics()
        last = mine[-1] if mine else None
        last_g = g[-1] if g else None
        return {
            "run": summary,
            "org": cid,
            "status": org_status_label(last),
            "last": last,
            "global": last_g,
            "rounds_participated": len(mine),
        }

    def overview(self) -> dict:
        """Vue coordinateur : dernier état de chaque organisation (pseudonymes)."""
        df = self.clients()
        orgs = []
        if not df.empty:
            for cid, grp in df.groupby("client"):
                rows = _records(grp, ORG_COLUMNS + ["influence"])
                last = rows[-1]
                orgs.append({
                    "org": int(cid),
                    "client_id": last.get("client_id"),
                    "status": org_status_label(last),
                    "last": last,
                    "alerts": int(sum(1 for r in rows if r.get("drift_detected"))),
                    "rounds_flagged": int(sum(1 for r in rows if r.get("flagged"))),
                    "rounds_excluded": int(sum(1 for r in rows if r.get("decision") == "excluded")),
                })
        return {"run": self.summary(), "organisations": orgs, "global": self.global_metrics()}

    def chain_txs(self) -> dict:
        """{(round, client): {"tx_hash", "block", "tx_kind"}} depuis chain_overhead.csv.

        Mode batch : une transaction par round, la même pour tous les clients.
        Mode per_client : les transactions client_update d'un round sont dans
        l'ordre des enregistrements, c'est-à-dire des clients triés par id
        (LoggedFedAvg.aggregate_fit trie les résultats avant d'écrire).
        """
        oh = self._csv("chain_overhead.csv")
        cl = self.clients()
        if oh.empty or cl.empty or "tx_kind" not in oh:
            return {}
        out = {}
        for rnd, grp in oh[oh["round"] > 0].groupby("round"):
            clients = sorted(cl.loc[cl["round"] == rnd, "client"].astype(int).tolist())
            batch = grp[grp["tx_kind"] == "record_round"]
            if not batch.empty:
                tx = batch.iloc[0]
                for c in clients:
                    out[(int(rnd), c)] = {"tx_hash": tx["tx_hash"], "block": int(tx["block"]),
                                          "tx_kind": "record_round"}
                continue
            updates = grp[grp["tx_kind"] == "client_update"]
            for c, (_, tx) in zip(clients, updates.iterrows()):
                out[(int(rnd), c)] = {"tx_hash": tx["tx_hash"], "block": int(tx["block"]),
                                      "tx_kind": "client_update"}
        return out

    def contributions(self, cid: int) -> list:
        """Participation de l'organisation, round par round, avec sa transaction."""
        txs = self.chain_txs()
        rows = self.org_metrics(cid)
        for r in rows:
            r.update(txs.get((r["round"], cid), {"tx_hash": None, "block": None, "tx_kind": None}))
        return rows

    def models(self) -> list:
        """Versions du modèle global par round (hash, CID, performances, clients retenus)."""
        g = self.global_metrics()
        df = self.clients()
        kept = {}
        if not df.empty and "decision" in df:
            kept = (df[df["decision"] != "excluded"].groupby("round").size()).to_dict()
        return [{**row, "n_kept": int(kept.get(row["round"], 0)) if row["round"] else None}
                for row in g]


def org_status_label(last) -> str:
    """Normal | Alerte de drift | Réduit | Écarté | En attente.

    « Alerte de drift » suit le marquage du serveur (flagged) : une détection
    sans dégradation mesurable ne met pas l'organisation en alerte. Les anciens
    runs sans colonne flagged utilisent drift_detected.
    """
    if not last:
        return "En attente"
    if last.get("decision") == "excluded":
        return "Écarté"
    if last.get("decision") == "downweighted":
        return "Réduit"
    flag = last.get("flagged")
    if (flag if flag is not None else last.get("drift_detected")):
        return "Alerte de drift"
    return "Normal"


class RunStore:
    def __init__(self, runs_dir: Path, live_window_s: int):
        self.runs_dir = Path(runs_dir)
        self.live_window_s = live_window_s

    def list(self) -> list:
        if not self.runs_dir.exists():
            return []
        runs = [Run(p, self.live_window_s) for p in self.runs_dir.iterdir()
                if p.is_dir() and (p / "metrics_global.csv").exists()]
        return sorted((r.summary() for r in runs), key=lambda s: s["updated_at"], reverse=True)

    def get(self, name: str | None) -> Run:
        if not name:
            runs = self.list()
            if not runs:
                raise RunNotFound("Aucun run disponible")
            name = runs[0]["name"]
        p = (self.runs_dir / name).resolve()
        # Empêche de sortir de runs/ (../).
        if self.runs_dir.resolve() not in p.parents or not (p / "metrics_global.csv").exists():
            raise RunNotFound(f"Run introuvable : {name}")
        return Run(p, self.live_window_s)
