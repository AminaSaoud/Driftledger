"""Stockage des modèles sur IPFS (nœud Kubo local, API HTTP).

Les fichiers .npz des modèles (locaux et globaux) sont ajoutés et épinglés
sur IPFS ; seul leur CID (identifiant dérivé du contenu) est écrit sur la
chaîne. Pour vérifier un round, on récupère le fichier par son CID, on
recalcule le hash des poids et on le compare au hash enregistré dans le
contrat.

Le CID identifie le FICHIER .npz, pas les poids : deux sauvegardes des mêmes
poids peuvent avoir des CID différents (métadonnées zip). L'intégrité des
poids repose sur le hash SHA-256 enregistré sur la chaîne.
"""
from pathlib import Path

import requests


class NullIPFS:
    """Utilisé quand ``ipfs.enabled: false`` : aucun envoi, CID vide."""
    enabled = False

    def add_file(self, path) -> str:
        return ""


class IPFSClient:
    enabled = True

    def __init__(self, api_url="http://127.0.0.1:5001", timeout=30):
        self.api_url = api_url.rstrip("/")
        self.timeout = timeout
        try:
            self._post("id")
        except requests.RequestException as e:
            raise ConnectionError(
                f"Nœud IPFS injoignable sur {self.api_url} "
                "(cd blockchain/besu ; docker compose up -d)."
            ) from e

    def _post(self, endpoint, **kwargs):
        r = requests.post(f"{self.api_url}/api/v0/{endpoint}", timeout=self.timeout, **kwargs)
        r.raise_for_status()
        return r

    def add_bytes(self, data: bytes, name="model.npz") -> str:
        """Ajoute et épingle un contenu, renvoie son CID (CIDv1)."""
        r = self._post("add", params={"cid-version": 1, "pin": "true"},
                       files={"file": (name, data)})
        return r.json()["Hash"]

    def add_file(self, path) -> str:
        path = Path(path)
        return self.add_bytes(path.read_bytes(), path.name)

    def cat(self, cid: str) -> bytes:
        """Récupère le contenu d'un CID."""
        return self._post("cat", params={"arg": cid}).content


def make_ipfs(cfg):
    ip = getattr(cfg, "ipfs", None)
    if ip is None or not getattr(ip, "enabled", False):
        return NullIPFS()
    return IPFSClient(ip.api_url, timeout=getattr(ip, "timeout_s", 30))
