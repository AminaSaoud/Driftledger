"""Vérification d'un run à partir de la blockchain et d'IPFS.

C'est la réponse à la question du projet : « quelle version exacte du modèle a
été utilisée à chaque round ? ». Le vérificateur :

1. relit le registre du run sur la chaîne (events ClientUpdate,
   RoundCommitted, ClientRegistered du contrat dont l'adresse est dans
   runs/<run>/chain.json) ;
2. récupère un fichier de modèle, soit dans runs/<run>/models/ (source
   « local »), soit sur IPFS à partir du CID inscrit sur la chaîne (source
   « ipfs ») ;
3. recalcule le hash SHA-256 des poids (src/chain/hashing.py) et le compare au
   hash enregistré, via les fonctions du contrat verifyGlobal / verifyLocal.

Il ne fait AUCUNE confiance aux CSV pour les hashs : tout ce qui est comparé
vient de la chaîne. Les CSV ne servent qu'à retrouver le sel des pseudonymes
(config_used.yaml).
"""
import io
import json
import time
from pathlib import Path

import numpy as np

from src.chain.hashing import client_pseudonym, hash_weights, load_model_file, to_bytes32
from src.chain.ledger import DECISION_CODE, load_contract_info

DECISION_NAME = {v: k for k, v in DECISION_CODE.items()}


class ChainUnavailable(Exception):
    pass


def _hex(b) -> str:
    return "0x" + bytes(b).hex()


# Besu refuse eth_getLogs sur plus de 5000 blocs (--rpc-max-logs-range) :
# au-delà, on lit les events par tranches.
LOGS_CHUNK = 4000


def get_logs_chunked(event, from_block: int, to_block: int, argument_filters=None) -> list:
    """event.get_logs par tranches de LOGS_CHUNK blocs (ordre chronologique)."""
    out = []
    start = from_block
    while start <= to_block:
        end = min(start + LOGS_CHUNK - 1, to_block)
        kw = {"from_block": start, "to_block": end}
        if argument_filters:
            kw["argument_filters"] = argument_filters
        out.extend(event.get_logs(**kw))
        start = end + 1
    return out


def _weights_from_bytes(data: bytes) -> list:
    with np.load(io.BytesIO(data)) as f:
        return [f[f"arr_{i}"] for i in range(len(f.files))]


class RunVerifier:
    def __init__(self, run_dir, contract_info, ipfs=None, rpc_url=None, timeout=10):
        self.run_dir = Path(run_dir)
        chain_file = self.run_dir / "chain.json"
        if not chain_file.exists():
            raise ChainUnavailable("Ce run n'a pas été enregistré sur la blockchain.")
        self.info = json.loads(chain_file.read_text(encoding="utf-8"))
        if not self.info.get("enabled") or not self.info.get("address"):
            raise ChainUnavailable("Ce run n'a pas été enregistré sur la blockchain.")
        self.ipfs = ipfs

        from web3 import Web3
        from web3.middleware import ExtraDataToPOAMiddleware
        url = rpc_url or self.info["rpc_url"]
        self.w3 = Web3(Web3.HTTPProvider(url, request_kwargs={"timeout": timeout}))
        # QBFT met les validateurs et leurs signatures dans extraData (> 32 octets) :
        # sans ce middleware, web3 refuse de lire les en-têtes de bloc.
        self.w3.middleware_onion.inject(ExtraDataToPOAMiddleware, layer=0)
        try:
            connected = self.w3.is_connected()
        except Exception:
            connected = False
        if not connected:
            raise ChainUnavailable(f"Nœud blockchain injoignable ({url}).")
        if not self.w3.eth.get_code(self.info["address"]):
            raise ChainUnavailable(
                "Contrat introuvable sur la chaîne : le réseau a probablement été "
                "réinitialisé (docker compose down -v) depuis ce run."
            )
        abi = load_contract_info(contract_info)["abi"]
        self.contract = self.w3.eth.contract(address=self.info["address"], abi=abi)
        self.f = self.contract.functions

        cfg_file = self.run_dir / "config_used.yaml"
        import yaml
        cfg = yaml.safe_load(cfg_file.read_text(encoding="utf-8")) if cfg_file.exists() else {}
        self.salt = cfg.get("blockchain", {}).get("client_salt", "driftledger-salt")
        self.n_clients = cfg.get("data", {}).get("n_clients", 4)
        self._block_ts = {}

    # ---------------- lecture du registre ----------------

    def client_id(self, org: int) -> str:
        return client_pseudonym(org, self.salt)

    def _ts(self, block: int) -> int:
        if block not in self._block_ts:
            self._block_ts[block] = int(self.w3.eth.get_block(block)["timestamp"])
        return self._block_ts[block]

    def _from_block(self) -> int:
        tx = self.info.get("deploy_tx")
        if tx:
            try:
                return self.w3.eth.get_transaction_receipt(tx).blockNumber
            except Exception:
                pass
        return 0

    def ledger(self) -> dict:
        """Tout le registre du run : enregistrements clients, rounds, inscriptions."""
        start = self._from_block()
        latest = self.w3.eth.block_number
        org_of = {self.client_id(k): k for k in range(self.n_clients)}
        ev = self.contract.events
        updates = [{
            "round": e.args.round,
            "client_id": _hex(e.args.clientId),
            "org": org_of.get(_hex(e.args.clientId)),
            "model_hash": _hex(e.args.modelHash),
            "acc_before": e.args.accBefore / 10000,
            "acc_after": e.args.accAfter / 10000,
            "f1_after": e.args.f1After / 10000,
            "drift_detected": bool(e.args.driftDetected),
            "decision": DECISION_NAME.get(e.args.decision, str(e.args.decision)),
            "ipfs_cid": e.args.ipfsCid,
            "signature_valid": bool(e.args.signatureValid),
            "block": e.blockNumber,
            "tx_hash": _hex(e.transactionHash),
            "timestamp": self._ts(e.blockNumber),
        } for e in get_logs_chunked(ev.ClientUpdate(), start, latest)]
        rounds = [{
            "round": e.args.round,
            "global_model_hash": _hex(e.args.globalModelHash),
            "global_model_cid": e.args.globalModelCid,
            "n_clients": e.args.nClients,
            "n_kept": e.args.nKept,
            "block": e.blockNumber,
            "tx_hash": _hex(e.transactionHash),
            "timestamp": self._ts(e.blockNumber),
        } for e in get_logs_chunked(ev.RoundCommitted(), start, latest)]
        registered = [{
            "client_id": _hex(e.args.clientId),
            "org": org_of.get(_hex(e.args.clientId)),
            "account": e.args.account,
            "block": e.blockNumber,
        } for e in get_logs_chunked(ev.ClientRegistered(), start, latest)]
        revoked = []
        if hasattr(ev, "ClientRevoked"):                    # contrats des anciens runs : absent
            revoked = [{
                "client_id": _hex(e.args.clientId),
                "org": org_of.get(_hex(e.args.clientId)),
                "previous_account": e.args.previousAccount,
                "block": e.blockNumber,
            } for e in get_logs_chunked(ev.ClientRevoked(), start, latest)]
        return {
            "contract": self.info["address"],
            "chain_id": self.w3.eth.chain_id,
            "server": self.f.server().call(),
            "last_committed_round": self.f.lastCommittedRound().call(),
            "updates": sorted(updates, key=lambda u: (u["round"], u["org"] if u["org"] is not None else 99)),
            "rounds": sorted(rounds, key=lambda r: r["round"]),
            "registered": registered,
            "revoked": revoked,
        }

    def trace(self, rnd: int) -> dict:
        """« Quelle version du modèle au round X, quels clients, quelles décisions ? »"""
        led = self.ledger()
        commit = next((r for r in led["rounds"] if r["round"] == rnd), None)
        if commit is None:
            raise KeyError(f"Round {rnd} absent du registre")
        previous = next((r for r in led["rounds"] if r["round"] == rnd - 1), None)
        return {
            "round": rnd,
            "commit": commit,
            # Modèle que les clients ont REÇU au début du round = global du round précédent.
            "received_model_hash": previous["global_model_hash"] if previous else None,
            "clients": [u for u in led["updates"] if u["round"] == rnd],
        }

    # ---------------- récupération des fichiers ----------------

    def _local_path(self, rnd: int, org: int | None) -> Path:
        name = f"round_{rnd:03d}_global.npz" if org is None else f"round_{rnd:03d}_client_{org}.npz"
        return self.run_dir / "models" / name

    def _load(self, rnd: int, org: int | None, source: str, cid: str | None):
        if source == "ipfs":
            if not cid:
                raise FileNotFoundError("Aucun CID IPFS enregistré pour ce modèle")
            if self.ipfs is None or not getattr(self.ipfs, "enabled", False):
                raise ChainUnavailable("IPFS n'est pas joignable")
            return _weights_from_bytes(self.ipfs.cat(cid))
        path = self._local_path(rnd, org)
        if not path.exists():
            raise FileNotFoundError(f"Fichier absent : {path.name}")
        return load_model_file(path)

    # ---------------- vérifications ----------------

    def _result(self, rnd, org, source, file_hash, chain_hash, ok, cid, t0, extra=None):
        return {
            "round": rnd, "org": org, "source": source, "cid": cid or None,
            "file_hash": file_hash, "chain_hash": chain_hash,
            "verdict": "intègre" if ok else "falsifié",
            "ok": bool(ok), "duration_ms": round((time.perf_counter() - t0) * 1000, 1),
            **(extra or {}),
        }

    def verify_global(self, rnd: int, source: str = "local") -> dict:
        t0 = time.perf_counter()
        if not self.f.committed(rnd).call():
            raise KeyError(f"Round {rnd} absent du registre")
        chain_hash = _hex(self.f.globalModelOf(rnd).call())
        cid = self.f.globalModelCidOf(rnd).call()
        file_hash = hash_weights(self._load(rnd, None, source, cid))
        ok = self.f.verifyGlobal(rnd, to_bytes32(file_hash)).call()
        return self._result(rnd, None, source, file_hash, chain_hash, ok, cid, t0)

    def verify_local(self, rnd: int, org: int, source: str = "local",
                     ipfs_cid: str | None = None) -> dict:
        t0 = time.perf_counter()
        cid_on_chain = self.client_id(org)
        chain_hash = _hex(self.f.localModelOf(rnd, to_bytes32(cid_on_chain)).call())
        if int(chain_hash, 16) == 0:
            raise KeyError(f"Aucun enregistrement de l'organisation {org} au round {rnd}")
        if ipfs_cid is None and source == "ipfs":
            upd = next(iter(get_logs_chunked(
                self.contract.events.ClientUpdate(), self._from_block(), self.w3.eth.block_number,
                argument_filters={"round": rnd, "clientId": to_bytes32(cid_on_chain)})), None)
            ipfs_cid = upd.args.ipfsCid if upd else None
        file_hash = hash_weights(self._load(rnd, org, source, ipfs_cid))
        ok = self.f.verifyLocal(rnd, to_bytes32(cid_on_chain), to_bytes32(file_hash)).call()
        registered = self.f.clientAddressOf(to_bytes32(cid_on_chain)).call()
        return self._result(rnd, org, source, file_hash, chain_hash, ok, ipfs_cid, t0, {
            "client_id": cid_on_chain,
            "signature_valid": bool(self.f.signatureValidOf(rnd, to_bytes32(cid_on_chain)).call()),
            "registered_account": registered if int(registered, 16) else None,
        })

    def tamper_demo(self, rnd: int, org: int | None = None) -> dict:
        """Démonstration : on modifie UN poids d'une copie du fichier (le plus petit
        écart représentable en float32) et on montre que la vérification échoue."""
        t0 = time.perf_counter()
        weights = [w.copy() for w in self._load(rnd, org, "local", None)]
        before = weights[0].flat[0]
        weights[0].flat[0] = np.nextafter(before, np.float32(np.inf), dtype=np.float32)
        file_hash = hash_weights(weights)
        if org is None:
            chain_hash = _hex(self.f.globalModelOf(rnd).call())
            ok = self.f.verifyGlobal(rnd, to_bytes32(file_hash)).call()
        else:
            cid_on_chain = to_bytes32(self.client_id(org))
            chain_hash = _hex(self.f.localModelOf(rnd, cid_on_chain).call())
            ok = self.f.verifyLocal(rnd, cid_on_chain, to_bytes32(file_hash)).call()
        return self._result(rnd, org, "copie modifiée", file_hash, chain_hash, ok, None, t0, {
            "modification": {"tableau": 0, "indice": 0,
                             "avant": float(before), "après": float(weights[0].flat[0])},
        })

    def verify_all(self, source: str = "local") -> dict:
        """Vérifie tous les modèles globaux et locaux enregistrés pour ce run.

        Les hashs de référence viennent des events du contrat, lus en une seule
        fois (ledger) : c'est la même donnée que verifyGlobal / verifyLocal,
        sans un appel au nœud par modèle (≈ 15 s -> quelques secondes).
        """
        t0 = time.perf_counter()
        led = self.ledger()

        def check(rnd, org, chain_hash, cid):
            t = time.perf_counter()
            file_hash = hash_weights(self._load(rnd, org, source, cid))
            return self._result(rnd, org, source, file_hash, chain_hash,
                                file_hash == chain_hash, cid, t)

        results = []
        for r in led["rounds"]:
            results.append(self._safe(lambda: check(r["round"], None, r["global_model_hash"],
                                                    r["global_model_cid"]), r["round"], None, source))
        for u in led["updates"]:
            if u["org"] is not None:
                results.append(self._safe(lambda: check(u["round"], u["org"], u["model_hash"],
                                                        u["ipfs_cid"]), u["round"], u["org"], source))
        glob = [x for x in results if x["org"] is None]
        loc = [x for x in results if x["org"] is not None]
        return {
            "source": source,
            "global_ok": sum(x["ok"] for x in glob), "global_total": len(glob),
            "local_ok": sum(x["ok"] for x in loc), "local_total": len(loc),
            "signatures_ok": sum(1 for u in led["updates"] if u["signature_valid"]),
            "signatures_total": len(led["updates"]),
            "failures": [x for x in results if not x["ok"]],
            "duration_s": round(time.perf_counter() - t0, 2),
        }

    @staticmethod
    def _safe(fn, rnd, org, source):
        try:
            return fn()
        except Exception as e:                       # fichier absent, CID manquant…
            return {"round": rnd, "org": org, "source": source, "ok": False,
                    "verdict": "invérifiable", "error": str(e)}
