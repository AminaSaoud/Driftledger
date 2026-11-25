"""Empreintes (hash) des modèles et identités pseudonymes des clients.

Le hash d'un modèle est un SHA-256 (32 octets, donc un ``bytes32`` Solidity)
calculé sur une sérialisation FIXE des poids :

    b"DLv1" + pour chaque tableau : ndim (uint32), shape (uint64 chacun),
    puis les valeurs en float32 little-endian, ordre C.

Les shapes sont incluses pour que deux modèles avec les mêmes valeurs mais
des formes différentes n'aient pas le même hash. L'entraînement étant 100 %
CPU et seedé, un même run redonne exactement les mêmes hashs.
"""
import hashlib
import struct

import numpy as np

_PREFIX = b"DLv1"


def _serialize(weights) -> bytes:
    parts = [_PREFIX, struct.pack("<I", len(weights))]
    for w in weights:
        a = np.ascontiguousarray(np.asarray(w, dtype="<f4"))
        parts.append(struct.pack("<I", a.ndim))
        parts.append(struct.pack(f"<{a.ndim}Q", *a.shape))
        parts.append(a.tobytes(order="C"))
    return b"".join(parts)


def hash_weights(weights) -> str:
    """Liste de tableaux numpy -> hash ``0x`` + 64 caractères hexadécimaux."""
    return "0x" + hashlib.sha256(_serialize(weights)).hexdigest()


def hash_parameters(parameters) -> str:
    """Même hash, à partir d'un objet ``flwr.common.Parameters``."""
    from flwr.common import parameters_to_ndarrays
    return hash_weights(parameters_to_ndarrays(parameters))


def client_pseudonym(cid: int, salt: str) -> str:
    """Identité pseudonyme stable d'un client : SHA-256(salt || ':' || cid).

    Le vrai numéro du client n'apparaît pas sur la chaîne ; seul celui qui
    connaît le sel peut faire le lien.
    """
    return "0x" + hashlib.sha256(f"{salt}:{int(cid)}".encode()).hexdigest()


def to_bytes32(h: str) -> bytes:
    """``0x…`` (64 hex) -> 32 octets, pour web3."""
    b = bytes.fromhex(h[2:] if h.startswith("0x") else h)
    if len(b) != 32:
        raise ValueError(f"hash de {len(b)} octets, 32 attendus")
    return b


def load_model_file(path) -> list:
    """Relit un fichier .npz écrit par ``RunLogger.save_model`` (ordre conservé)."""
    with np.load(path) as f:
        return [f[f"arr_{i}"] for i in range(len(f.files))]
