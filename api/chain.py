"""Accès blockchain / IPFS pour l'API : vérificateurs par run, état des nœuds,
statistiques d'overhead et rapport CSV."""
import csv
import io
import threading
import time

import requests

from src.chain.verifier import ChainUnavailable, RunVerifier


class VerifierPool:
    """Un RunVerifier par run (connexion + ABI), et le registre mis en cache
    quelques secondes (il ne change pas une fois le run terminé)."""

    def __init__(self, contract_info, ipfs_api, ledger_ttl_s=10, factory=None):
        self.contract_info = contract_info
        self.ipfs_api = ipfs_api
        self.ledger_ttl_s = ledger_ttl_s
        self.factory = factory or self._default_factory
        self._verifiers = {}
        self._ledgers = {}
        self._lock = threading.Lock()

    def _ipfs(self):
        from src.chain.ipfs import IPFSClient
        try:
            return IPFSClient(self.ipfs_api, timeout=10)
        except ConnectionError:
            return None

    def _default_factory(self, run_dir):
        return RunVerifier(run_dir, self.contract_info, ipfs=self._ipfs())

    def get(self, run) -> RunVerifier:
        """Lève ChainUnavailable avec un message lisible si la chaîne est absente."""
        with self._lock:
            v = self._verifiers.get(run.name)
        if v is None:
            v = self.factory(run.path)
            with self._lock:
                self._verifiers[run.name] = v
        return v

    def ledger(self, run) -> dict:
        now = time.time()
        with self._lock:
            hit = self._ledgers.get(run.name)
        if hit and now - hit[0] < self.ledger_ttl_s:
            return hit[1]
        led = self.get(run).ledger()
        with self._lock:
            self._ledgers[run.name] = (now, led)
        return led

    def forget(self, run_name):
        with self._lock:
            self._verifiers.pop(run_name, None)
            self._ledgers.pop(run_name, None)


def node_status(url: str) -> dict:
    def rpc(method):
        r = requests.post(url, json={"jsonrpc": "2.0", "id": 1, "method": method, "params": []}, timeout=2)
        return r.json()["result"]
    t0 = time.perf_counter()
    try:
        block = int(rpc("eth_blockNumber"), 16)
        peers = int(rpc("net_peerCount"), 16)
        return {"url": url, "ok": True, "block": block, "peers": peers,
                "latency_ms": round((time.perf_counter() - t0) * 1000, 1)}
    except Exception as e:
        return {"url": url, "ok": False, "error": type(e).__name__}


def ipfs_status(api_url: str) -> dict:
    t0 = time.perf_counter()
    try:
        r = requests.post(f"{api_url}/api/v0/id", timeout=2)
        r.raise_for_status()
        repo = requests.post(f"{api_url}/api/v0/repo/stat", timeout=3).json()
        return {"url": api_url, "ok": True, "peer_id": r.json()["ID"],
                "objects": repo.get("NumObjects"), "size_bytes": repo.get("RepoSize"),
                "latency_ms": round((time.perf_counter() - t0) * 1000, 1)}
    except Exception as e:
        return {"url": api_url, "ok": False, "error": type(e).__name__}


def overhead_stats(run) -> dict:
    """Coût de la blockchain et d'IPFS par round (chain_overhead.csv)."""
    oh = run._csv("chain_overhead.csv")
    if oh.empty:
        return {"available": False}
    tx = oh[oh["round"] > 0]
    per_round = tx.groupby("round").agg(
        gas=("gas_used", "sum"), txs=("tx_kind", "count"), calldata=("calldata_bytes", "sum"),
        chain_s=("round_chain_s", "first"), fl_s=("round_fl_s", "first"),
        **({"ipfs_s": ("round_ipfs_s", "first")} if "round_ipfs_s" in tx else {}),
    ).reset_index()
    steady = per_round[per_round["round"] > 1]   # round 1 : démarrage de Ray
    deploy = oh[oh["tx_kind"] == "deploy"]
    total = steady["fl_s"] + steady["chain_s"] + (steady["ipfs_s"] if "ipfs_s" in steady else 0)

    def mean(col):
        return float(steady[col].mean()) if col in steady and len(steady) else None

    rows = per_round.astype(object).where(per_round.notna(), None).to_dict(orient="records")
    return {
        "available": True,
        "mode": run.chain_info().get("mode"),
        "deploy_gas": int(deploy["gas_used"].iloc[0]) if not deploy.empty else None,
        "total_gas": int(tx["gas_used"].sum()),
        "total_txs": int(len(tx)),
        "gas_per_round": mean("gas"),
        "txs_per_round": mean("txs"),
        "calldata_per_round": mean("calldata"),
        "chain_s_per_round": mean("chain_s"),
        "ipfs_s_per_round": mean("ipfs_s"),
        "fl_s_per_round": mean("fl_s"),
        "chain_share": float((steady["chain_s"] / total).mean()) if len(steady) else None,
        "ipfs_share": float((steady["ipfs_s"] / total).mean()) if "ipfs_s" in steady and len(steady) else None,
        "rounds": rows,
    }


def ledger_csv(ledger: dict) -> str:
    """Rapport d'audit : un enregistrement par ligne (clients puis rounds)."""
    buf = io.StringIO()
    w = csv.writer(buf, lineterminator="\n")
    w.writerow(["type", "round", "organisation", "pseudonyme", "hash_modele", "cid_ipfs",
                "precision_avant", "precision_apres", "f1_apres", "drift_detecte", "decision",
                "signature_valide", "clients_retenus", "bloc", "transaction", "horodatage_utc"])
    for u in ledger["updates"]:
        w.writerow(["client", u["round"], u["org"], u["client_id"], u["model_hash"], u["ipfs_cid"],
                    u["acc_before"], u["acc_after"], u["f1_after"], int(u["drift_detected"]),
                    u["decision"], int(u["signature_valid"]), "", u["block"], u["tx_hash"],
                    time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(u["timestamp"]))])
    for r in ledger["rounds"]:
        w.writerow(["modele_global", r["round"], "", "", r["global_model_hash"], r["global_model_cid"],
                    "", "", "", "", "", "", r["n_kept"], r["block"], r["tx_hash"],
                    time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(r["timestamp"]))])
    return buf.getvalue()


__all__ = ["ChainUnavailable", "VerifierPool", "ipfs_status", "ledger_csv", "node_status",
           "overhead_stats"]
