"""Identité des clients (niveau 2) : chaque organisation signe son modèle.

Chaque client FL possède sa propre clé (``blockchain.client_keys_dir/
client_K.key``, générée par ``blockchain/besu/setup_network.py``). À chaque
round, il signe le message :

    digest = keccak256(abi.encode(chainId, adresseContrat, round, clientId, modelHash))

avec le préfixe standard « Ethereum Signed Message » (EIP-191). Le digest est
lié à la chaîne, au contrat (donc au run) et au round : une signature ne peut
pas être rejouée ailleurs. Le serveur vérifie la signature avant d'agréger, et
le contrat la revérifie avec ``ecrecover`` (``DriftLedger.recoverSigner``).

Le serveur ne connaît que les ADRESSES publiques des clients
(``addresses.json``), jamais leurs clés.
"""
import json
from pathlib import Path

from eth_abi import encode
from eth_account import Account
from eth_account.messages import encode_defunct
from eth_utils import keccak

from src.chain.hashing import to_bytes32


def client_digest(chain_id: int, contract: str, rnd: int, client_id: str, model_hash: str) -> bytes:
    """Même calcul que ``DriftLedger.clientDigest`` (abi.encode, pas encodePacked)."""
    return keccak(encode(
        ["uint256", "address", "uint32", "bytes32", "bytes32"],
        [int(chain_id), contract, int(rnd), to_bytes32(client_id), to_bytes32(model_hash)],
    ))


def sign_digest(private_key: str, digest: bytes) -> str:
    """Signature EIP-191 (65 octets r,s,v) en hexadécimal ``0x…``."""
    signed = Account.sign_message(encode_defunct(primitive=digest), private_key)
    return "0x" + bytes(signed.signature).hex()


def recover_signer(digest: bytes, signature: str):
    """Adresse qui a signé, ou None si la signature est illisible."""
    try:
        return Account.recover_message(encode_defunct(primitive=digest), signature=signature)
    except Exception:
        return None


def signature_bytes(signature) -> bytes:
    if not signature:
        return b""
    return bytes.fromhex(signature[2:] if signature.startswith("0x") else signature)


def load_client_key(cfg, cid: int) -> str:
    path = Path(cfg.blockchain.client_keys_dir) / f"client_{int(cid)}.key"
    if not path.exists():
        raise FileNotFoundError(
            f"{path} introuvable : lancez python blockchain/besu/setup_network.py"
        )
    return path.read_text(encoding="utf-8").strip()


def load_client_addresses(cfg) -> dict:
    """{cid (int): adresse} pour tous les clients."""
    path = Path(cfg.blockchain.client_keys_dir) / "addresses.json"
    if not path.exists():
        raise FileNotFoundError(
            f"{path} introuvable : lancez python blockchain/besu/setup_network.py"
        )
    return {int(k): v for k, v in json.loads(path.read_text(encoding="utf-8")).items()}


def signatures_enabled(cfg) -> bool:
    bc = getattr(cfg, "blockchain", None)
    return bool(bc and getattr(bc, "enabled", False) and getattr(bc, "client_signatures", False))
