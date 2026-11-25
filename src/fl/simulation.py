"""Assemble clients + serveur et lance la simulation Flower."""
import json
import warnings

from flwr.server import ServerApp, ServerAppComponents, ServerConfig
from flwr.simulation import run_simulation

from pathlib import Path

from src.chain.hashing import client_pseudonym
from src.chain.identity import load_client_addresses, signatures_enabled
from src.chain.ipfs import make_ipfs
from src.chain.ledger import make_ledger
from src.data.loader import load_dataset
from src.fl.client import make_client_app
from src.fl.strategy import LoggedFedAvg
from src.metrics.logger import RunLogger
from src.utils import make_run_dir, set_seed, timer
from src.drift.detectors import reset_detectors

def run_experiment(cfg, scenario_name: str):
    warnings.filterwarnings("ignore", category=FutureWarning)
    set_seed(cfg.seed)
    run_dir = make_run_dir(cfg, scenario_name)

    cfg.run_dir = str(run_dir)           # lu par les clients (état des détecteurs)
    reset_detectors(run_dir)             # repart d'un détecteur neuf
    
    logger = RunLogger(run_dir)

    # Chemin absolu : les clients tournent dans des processus Ray dont le
    # répertoire courant n'est pas garanti.
    if hasattr(cfg.blockchain, "client_keys_dir"):
        cfg.blockchain.client_keys_dir = str(Path(cfg.blockchain.client_keys_dir).resolve())

    # Blockchain : un contrat neuf par run (échoue tôt si le nœud est absent).
    ledger = make_ledger(cfg)
    ipfs = make_ipfs(cfg)
    info = ledger.info()
    if ledger.enabled:
        logger.log_chain(**ledger.deploy_row, round_fl_s=None, round_chain_s=None)
        print(f"Blockchain : DriftLedger déployé à {ledger.address} (mode {ledger.mode})")
        if signatures_enabled(cfg):
            # Le serveur n'enregistre que les ADRESSES publiques des clients.
            addresses = {
                client_pseudonym(k, cfg.blockchain.client_salt): addr
                for k, addr in load_client_addresses(cfg).items()
                if k < cfg.data.n_clients
            }
            for row in ledger.register_clients(addresses):
                logger.log_chain(**row, round_fl_s=None, round_chain_s=None)
            info["client_addresses"] = addresses
            print(f"Identité : {len(addresses)} clients enregistrés (signatures actives)")
    info["ipfs"] = {"enabled": ipfs.enabled, "api_url": getattr(ipfs, "api_url", None)}
    (run_dir / "chain.json").write_text(json.dumps(info, indent=2), encoding="utf-8")

    data = load_dataset(cfg)                      # test global côté serveur
    d_in = data["X_train"].shape[1]

    def server_fn(context):
        strategy = LoggedFedAvg(
            cfg, logger, (data["X_test"], data["y_test"]), d_in,
            data["feature_names"], ledger, ipfs,
        )
        return ServerAppComponents(
            strategy=strategy, config=ServerConfig(num_rounds=cfg.fl.n_rounds)
        )

    server_app = ServerApp(server_fn=server_fn)
    client_app = make_client_app(cfg)

    with timer() as t:
        run_simulation(
            server_app=server_app,
            client_app=client_app,
            num_supernodes=cfg.data.n_clients,
            backend_config={
                "client_resources": {"num_cpus": 1, "num_gpus": 0.0},
                "init_args": {"include_dashboard": False},
            },
        )
    logger.save()
    print(f"Terminé en {t['seconds']:.1f} s. Résultats dans {run_dir}")
    return run_dir