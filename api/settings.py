"""Réglages de l'API, lus dans la section ``api`` de config.yaml."""
import os
import secrets
import warnings
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from src.config import load_config


@dataclass
class Settings:
    runs_dir: Path
    roles_file: Path
    secret: str
    token_ttl_min: int
    challenge_ttl_s: int
    domain: str
    chain_id: int
    live_window_s: int
    cors_origins: list
    db_path: Path = Path("portal_data/portal.sqlite")
    ipfs_gateway: str = "http://127.0.0.1:8090"
    alert_severity: tuple = (0.05, 0.15)
    contract_info: Path = Path("blockchain/build/DriftLedger.json")
    ipfs_api: str = "http://127.0.0.1:5001"
    besu_nodes: tuple = ("http://127.0.0.1:8545",)
    control_dir: Path = Path("portal_data/control")
    sim_log_dir: Path = Path("portal_data/sim")


def _load_secret(env_file, var) -> str:
    if not os.environ.get(var) and env_file and Path(env_file).exists():
        from dotenv import load_dotenv
        load_dotenv(env_file, override=False)
    value = os.environ.get(var)
    if value:
        return value
    warnings.warn(
        f"{var} absent : secret de session temporaire (les sessions seront perdues "
        "au redémarrage). Lancez python blockchain/besu/setup_network.py."
    )
    return secrets.token_hex(32)


def settings_from_config(cfg) -> Settings:
    a = cfg.api
    return Settings(
        runs_dir=Path(a.runs_dir),
        roles_file=Path(a.roles_file),
        secret=_load_secret(getattr(a, "env_file", None), a.secret_env),
        token_ttl_min=int(a.token_ttl_min),
        challenge_ttl_s=int(a.challenge_ttl_s),
        domain=a.domain,
        chain_id=int(a.chain_id),
        live_window_s=int(a.live_window_s),
        cors_origins=list(a.cors_origins),
        db_path=Path(a.db_path),
        ipfs_gateway=a.ipfs_gateway.rstrip("/"),
        alert_severity=tuple(a.alert_severity),
        contract_info=Path(cfg.blockchain.contract_info),
        ipfs_api=cfg.ipfs.api_url,
        besu_nodes=tuple(a.besu_nodes),
        control_dir=Path(a.control_dir),
        sim_log_dir=Path(a.sim_log_dir),
    )


@lru_cache
def get_settings() -> Settings:
    return settings_from_config(load_config())
