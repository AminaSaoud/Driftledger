"""Assemble clients + serveur et lance la simulation Flower."""
import warnings

from flwr.server import ServerApp, ServerAppComponents, ServerConfig
from flwr.simulation import run_simulation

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

    data = load_dataset(cfg)                      # test global côté serveur
    d_in = data["X_train"].shape[1]

    def server_fn(context):
        strategy = LoggedFedAvg(
            cfg, logger, (data["X_test"], data["y_test"]), d_in,
            data["feature_names"],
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