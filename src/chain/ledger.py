"""Écriture du journal d'audit FL sur une blockchain EVM (réseau Besu privé).

Un contrat ``DriftLedger`` NEUF est déployé à chaque run : les rounds d'un run
ne peuvent donc pas entrer en collision avec ceux d'un run précédent. L'ABI et
le bytecode sont lus dans ``blockchain.contract_info``
(``blockchain/build/DriftLedger.json``, produit par ``blockchain/compile.py``).

Le serveur FL signe lui-même ses transactions avec sa clé privée, lue dans la
variable d'environnement ``blockchain.private_key_env`` (chargée depuis
``blockchain.env_file``, écrit par ``blockchain/besu/setup_network.py``).
Le nœud ne détient aucune clé : c'est ce qui permet de viser un vrai réseau
(Besu privé, ou plus tard un testnet public) et pas seulement un nœud de dev.

Seul le serveur écrit : les clients tournent dans des processus Ray et n'ont
pas accès à la chaîne.

Deux modes (``blockchain.mode``) :
- ``per_client`` : une transaction par client, puis une pour clôturer le round ;
  elles sont toutes envoyées avant d'attendre les reçus (même bloc possible) ;
- ``batch``      : une seule transaction par round (``recordRound``).

Chaque transaction renvoie une ligne d'overhead (gas, latence jusqu'à
l'inclusion dans un bloc, octets de calldata) qui finit dans
``runs/<run>/chain_overhead.csv``.
"""
import json
import os
import time
from pathlib import Path

from src.chain.hashing import to_bytes32
from src.chain.identity import signature_bytes

DECISION_CODE = {"kept": 0, "excluded": 1, "downweighted": 2}
MODES = ("batch", "per_client")
GAS_MARGIN = 1.2          # marge sur l'estimation (le gas est gratuit sur Besu)


def to_basis_points(x) -> int:
    """Accuracy/F1 dans [0, 1] -> entier dans [0, 10000] (uint16 du contrat)."""
    return int(round(min(1.0, max(0.0, float(x))) * 10000))


def _record_tuple(r: dict) -> tuple:
    """Dict Python -> tuple ``ClientRecord`` (même ordre que la struct Solidity)."""
    return (
        to_bytes32(r["client_id"]),
        to_bytes32(r["model_hash"]),
        to_basis_points(r["acc_before"]),
        to_basis_points(r["acc_after"]),
        to_basis_points(r["f1_after"]),
        bool(r["drift_detected"]),
        DECISION_CODE[r["decision"]],
        r.get("ipfs_cid", "") or "",
        signature_bytes(r.get("signature", "")),
    )


def load_contract_info(path) -> dict:
    path = Path(path)
    if not path.exists():
        raise FileNotFoundError(
            f"{path} introuvable : compilez le contrat (python blockchain/compile.py)."
        )
    return json.loads(path.read_text(encoding="utf-8"))


class NullLedger:
    """Utilisé quand ``blockchain.enabled: false`` : n'écrit rien."""
    enabled = False
    address = None

    def info(self) -> dict:
        return {"enabled": False}

    def record_round(self, rnd, records, global_hash, n_kept, global_cid="") -> list:
        return []


class Web3Ledger:
    enabled = True

    def __init__(self, rpc_url, contract_info, private_key, chain_id=None,
                 mode="batch", timeout=60, network="besu"):
        from eth_account import Account
        from web3 import Web3

        if mode not in MODES:
            raise ValueError(f"blockchain.mode inconnu : {mode} (attendu : {MODES})")
        if not private_key:
            raise ValueError("Clé privée du serveur FL absente")
        info = load_contract_info(contract_info)

        self.w3 = Web3(Web3.HTTPProvider(rpc_url, request_kwargs={"timeout": timeout}))
        if not self.w3.is_connected():
            raise ConnectionError(
                f"Nœud blockchain injoignable sur {rpc_url} "
                "(cd blockchain/besu ; docker compose up -d)."
            )
        self.chain_id = self.w3.eth.chain_id
        if chain_id is not None and int(chain_id) != self.chain_id:
            raise ValueError(
                f"chainId du nœud = {self.chain_id}, attendu {chain_id} (config)"
            )
        self.rpc_url = rpc_url
        self.network = network
        self.mode = mode
        self.timeout = timeout
        self.account = Account.from_key(private_key)
        self.server = self.account.address
        self.abi = info["abi"]
        self._nonce = self.w3.eth.get_transaction_count(self.server, "pending")

        factory = self.w3.eth.contract(abi=self.abi, bytecode=info["bytecode"])
        [self.deploy_row] = self._send_all(0, [("deploy", factory.constructor())])
        receipt = self.w3.eth.get_transaction_receipt(self.deploy_row["tx_hash"])
        self.address = receipt.contractAddress
        self.contract = self.w3.eth.contract(address=self.address, abi=self.abi)

    def info(self) -> dict:
        return {
            "enabled": True,
            "network": self.network,
            "rpc_url": self.rpc_url,
            "chain_id": self.chain_id,
            "address": self.address,
            "server": self.server,
            "mode": self.mode,
            "deploy_tx": self.deploy_row["tx_hash"],
            "deploy_gas": self.deploy_row["gas_used"],
        }

    def _build(self, fn) -> dict:
        tx = fn.build_transaction({
            "from": self.server,
            "nonce": self._nonce,
            "chainId": self.chain_id,
            "gasPrice": self.w3.eth.gas_price,
        })
        tx["gas"] = int(tx["gas"] * GAS_MARGIN)
        self._nonce += 1
        return tx

    def _send_all(self, rnd, calls) -> list:
        """Signe et envoie toutes les transactions, puis attend tous les reçus.

        La latence d'une transaction va de son envoi à son inclusion dans un
        bloc (attente du consensus QBFT comprise).
        """
        sent = []
        for kind, fn in calls:
            tx = self._build(fn)
            signed = self.account.sign_transaction(tx)
            t0 = time.perf_counter()
            tx_hash = self.w3.eth.send_raw_transaction(signed.raw_transaction)
            sent.append((kind, tx, tx_hash, t0))

        rows = []
        for kind, tx, tx_hash, t0 in sent:
            receipt = self.w3.eth.wait_for_transaction_receipt(
                tx_hash, timeout=self.timeout, poll_latency=0.05
            )
            latency = time.perf_counter() - t0
            if receipt.status != 1:
                raise RuntimeError(f"Transaction {kind} du round {rnd} annulée (revert)")
            rows.append({
                "round": rnd,
                "tx_kind": kind,
                "tx_hash": "0x" + bytes(tx_hash).hex(),
                "block": receipt.blockNumber,
                "gas_used": receipt.gasUsed,
                "latency_s": latency,
                "calldata_bytes": len(bytes.fromhex(tx["data"][2:])),
            })
        return rows

    def register_clients(self, addresses: dict) -> list:
        """Enregistre {clientId (0x…): adresse} dans le contrat (avant le round 1)."""
        ids = [to_bytes32(c) for c in addresses]
        accounts = list(addresses.values())
        return self._send_all(0, [("register_clients",
                                   self.contract.functions.registerClients(ids, accounts))])

    def revoke_client(self, client_id: str) -> list:
        """Révoque un client sur le contrat (ses signatures deviennent invalides)."""
        return self._send_all(0, [("revoke_client",
                                   self.contract.functions.revokeClient(to_bytes32(client_id)))])

    def record_round(self, rnd, records, global_hash, n_kept, global_cid="") -> list:
        """Enregistre les clients du round puis le hash (et CID) du modèle global."""
        recs = [_record_tuple(r) for r in records]
        gh = to_bytes32(global_hash)
        f = self.contract.functions
        if self.mode == "per_client":
            calls = [("client_update", f.recordClientUpdate(rnd, rec)) for rec in recs]
            calls.append(("commit_round", f.commitRound(rnd, gh, n_kept, global_cid)))
        else:
            calls = [("record_round", f.recordRound(rnd, recs, gh, n_kept, global_cid))]
        return self._send_all(rnd, calls)


def load_private_key(cfg) -> str:
    """Lit la clé du serveur FL : variable d'environnement, sinon fichier .env."""
    bc = cfg.blockchain
    var = getattr(bc, "private_key_env", "DRIFTLEDGER_PRIVATE_KEY")
    env_file = getattr(bc, "env_file", None)
    if not os.environ.get(var) and env_file and Path(env_file).exists():
        from dotenv import load_dotenv
        load_dotenv(env_file, override=False)
    key = os.environ.get(var)
    if not key:
        raise ValueError(
            f"Variable {var} absente : lancez python blockchain/besu/setup_network.py "
            f"(qui écrit {env_file}) ou définissez-la dans l'environnement."
        )
    return key


def make_ledger(cfg):
    """NullLedger si la blockchain est désactivée, sinon un contrat neuf."""
    bc = getattr(cfg, "blockchain", None)
    if bc is None or not getattr(bc, "enabled", False):
        return NullLedger()
    return Web3Ledger(
        bc.rpc_url, bc.contract_info, load_private_key(cfg),
        chain_id=getattr(bc, "chain_id", None),
        mode=getattr(bc, "mode", "batch"),
        timeout=getattr(bc, "timeout_s", 60),
        network=getattr(bc, "network", "besu"),
    )
