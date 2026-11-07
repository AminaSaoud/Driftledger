"""Client Flower : un hôpital qui entraîne le modèle sur ses données locales."""
import torch
from flwr.client import ClientApp, NumPyClient
from flwr.common import Context

from src.data.loader import load_dataset
from src.data.partition import partition_data
from src.models.mlp import MLP
from src.models.training import evaluate, get_weights, set_weights, train_local

_CACHE = {}   # chaque processus Ray charge les données une seule fois


def get_client_data(cfg):
    key = (cfg.seed, cfg.data.partition, cfg.data.dirichlet_alpha, cfg.data.n_clients)
    if key not in _CACHE:
        d = load_dataset(cfg)
        _CACHE[key] = partition_data(d["X_train"], d["y_train"], cfg)
    return _CACHE[key]


class FLClient(NumPyClient):
    def __init__(self, cid, cfg, clients_data):
        self.cid = cid
        self.cfg = cfg
        self.data = clients_data[cid]
        d_in = self.data["X_train"].shape[1]
        self.model = MLP(d_in, cfg.model.hidden_sizes)

    def fit(self, parameters, config):
        rnd = int(config["server_round"])
        set_weights(self.model, parameters)

        # 1) évaluation AVANT entraînement (le futur signal pour le détecteur)
        before = evaluate(self.model, self.data["X_val"], self.data["y_val"])

        # 2) entraînement local
        loss = train_local(
            self.model, self.data["X_train"], self.data["y_train"],
            epochs=self.cfg.fl.local_epochs, lr=self.cfg.model.lr,
            batch_size=self.cfg.model.batch_size,
            seed=self.cfg.seed + 1000 * rnd + self.cid,
        )

        # 3) évaluation APRÈS entraînement
        after = evaluate(self.model, self.data["X_val"], self.data["y_val"])

        metrics = {
            "cid": self.cid,
            "acc_before": before["accuracy"],
            "f1_before": before["f1"],
            "acc_after": after["accuracy"],
            "f1_after": after["f1"],
            "train_loss": float(loss),
        }
        return get_weights(self.model), len(self.data["y_train"]), metrics


def make_client_app(cfg) -> ClientApp:
    def client_fn(context: Context):
        torch.set_num_threads(1)
        cid = int(context.node_config["partition-id"])
        return FLClient(cid, cfg, get_client_data(cfg)).to_client()

    return ClientApp(client_fn=client_fn)