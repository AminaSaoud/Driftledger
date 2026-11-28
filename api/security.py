"""Connexion par signature (MetaMask) et sessions.

Principe « Sign-In with Ethereum » (inspiré d'EIP-4361) :
1. le portail demande un défi pour son adresse (``issue_challenge``) ;
2. MetaMask signe ce message avec ``personal_sign`` (EIP-191) : la clé privée
   ne quitte jamais le portefeuille, et la signature ne coûte rien ;
3. l'API retrouve le signataire (``verify_challenge``). Le défi est à usage
   unique et expire ; l'adresse doit figurer dans roles.json ;
4. l'API délivre un jeton de session signé (JWT HS256) qui porte le rôle.

Le JWT est implémenté ici (HMAC-SHA256, ~20 lignes) pour ne pas ajouter de
dépendance au projet.
"""
import base64
import hashlib
import hmac
import json
import secrets
import threading
import time
from datetime import datetime, timezone

from eth_account import Account
from eth_account.messages import encode_defunct
from eth_utils import is_address, to_checksum_address


class AuthError(Exception):
    pass


# ---------------- défis de connexion ----------------

class ChallengeStore:
    """Défis en mémoire : un par adresse, à usage unique, avec expiration."""

    def __init__(self, ttl_s: int):
        self.ttl_s = ttl_s
        self._items = {}
        self._lock = threading.Lock()

    def issue(self, address: str, domain: str, chain_id: int) -> dict:
        if not is_address(address):
            raise AuthError("Adresse Ethereum invalide")
        address = to_checksum_address(address)
        nonce = secrets.token_hex(16)
        now = time.time()
        message = _siwe_message(address, domain, chain_id, nonce, now, now + self.ttl_s)
        with self._lock:
            self._items[address] = (message, now + self.ttl_s)
        return {"address": address, "message": message, "nonce": nonce,
                "expires_at": _iso(now + self.ttl_s)}

    def consume(self, address: str) -> str:
        """Renvoie le message à vérifier et le supprime (usage unique)."""
        address = to_checksum_address(address)
        with self._lock:
            item = self._items.pop(address, None)
        if item is None:
            raise AuthError("Aucun défi en attente pour cette adresse : recommencez")
        message, expires = item
        if time.time() > expires:
            raise AuthError("Défi expiré : recommencez la connexion")
        return message


def _iso(ts: float) -> str:
    return datetime.fromtimestamp(ts, tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _siwe_message(address, domain, chain_id, nonce, issued, expires) -> str:
    return (
        f"{domain} vous demande de vous connecter avec votre compte Ethereum :\n"
        f"{address}\n\n"
        "Connexion au portail DriftLedger. Cette signature est gratuite et "
        "n'autorise aucune transaction.\n\n"
        f"URI: http://{domain}\n"
        "Version: 1\n"
        f"Chain ID: {chain_id}\n"
        f"Nonce: {nonce}\n"
        f"Issued At: {_iso(issued)}\n"
        f"Expiration Time: {_iso(expires)}"
    )


def recover_address(message: str, signature: str) -> str:
    try:
        return Account.recover_message(encode_defunct(text=message), signature=signature)
    except Exception as e:
        raise AuthError("Signature illisible") from e


# ---------------- rôles ----------------

def resolve_role(address: str, roles: dict) -> dict:
    """{'role': 'organisation'|'coordinator'|'auditor', 'org': K ou None}."""
    a = to_checksum_address(address)
    if roles.get("coordinator") and to_checksum_address(roles["coordinator"]) == a:
        return {"role": "coordinator", "org": None}
    for k, addr in roles.get("organisations", {}).items():
        if to_checksum_address(addr) == a:
            return {"role": "organisation", "org": int(k)}
    if any(to_checksum_address(x) == a for x in roles.get("auditors", [])):
        return {"role": "auditor", "org": None}
    raise AuthError("Cette adresse n'est enregistrée dans aucun rôle du consortium")


# ---------------- jetons de session (JWT HS256) ----------------

def _b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def _unb64(s: str) -> bytes:
    return base64.urlsafe_b64decode(s + "=" * (-len(s) % 4))


def make_token(claims: dict, secret: str, ttl_min: int) -> str:
    now = int(time.time())
    payload = {**claims, "iat": now, "exp": now + 60 * ttl_min}
    head = _b64(json.dumps({"alg": "HS256", "typ": "JWT"}, separators=(",", ":")).encode())
    body = _b64(json.dumps(payload, separators=(",", ":")).encode())
    sig = hmac.new(secret.encode(), f"{head}.{body}".encode(), hashlib.sha256).digest()
    return f"{head}.{body}.{_b64(sig)}"


def read_token(token: str, secret: str) -> dict:
    try:
        head, body, sig = token.split(".")
        expected = hmac.new(secret.encode(), f"{head}.{body}".encode(), hashlib.sha256).digest()
        if not hmac.compare_digest(expected, _unb64(sig)):
            raise AuthError("Jeton invalide")
        if json.loads(_unb64(head)).get("alg") != "HS256":
            raise AuthError("Algorithme de jeton refusé")
        claims = json.loads(_unb64(body))
    except AuthError:
        raise
    except (ValueError, TypeError) as e:          # base64 / JSON invalides
        raise AuthError("Jeton mal formé") from e
    if claims.get("exp", 0) < time.time():
        raise AuthError("Session expirée : reconnectez-vous")
    return claims
