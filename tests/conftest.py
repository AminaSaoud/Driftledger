"""Fixtures partagées : accès au réseau Besu local pour les tests d'intégration.

Les tests qui en dépendent sont ignorés si le réseau n'est pas lancé
(cd blockchain/besu ; docker compose up -d) ou si la clé du serveur FL est
absente (python blockchain/besu/setup_network.py).
"""
import pytest

from src.config import load_config


def _besu_settings():
    cfg = load_config(overrides={"blockchain": {"enabled": True}})
    try:
        from src.chain.ledger import load_private_key
        key = load_private_key(cfg)
        from web3 import Web3
        w3 = Web3(Web3.HTTPProvider(cfg.blockchain.rpc_url, request_kwargs={"timeout": 3}))
        if not w3.is_connected() or w3.eth.chain_id != cfg.blockchain.chain_id:
            return None
    except Exception:
        return None
    return cfg, key


@pytest.fixture(scope="session")
def besu():
    settings = _besu_settings()
    if settings is None:
        pytest.skip("réseau Besu absent (cd blockchain/besu ; docker compose up -d)")
    return settings


@pytest.fixture
def new_ledger(besu):
    """Fabrique un Web3Ledger avec un contrat neuf : new_ledger(mode="batch")."""
    from src.chain.ledger import Web3Ledger
    cfg, key = besu

    def make(mode="batch"):
        bc = cfg.blockchain
        return Web3Ledger(bc.rpc_url, bc.contract_info, key,
                          chain_id=bc.chain_id, mode=mode, timeout=bc.timeout_s)
    return make
