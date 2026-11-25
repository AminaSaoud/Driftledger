"""Client Flower : un hôpital qui entraîne le modèle sur ses données locales."""
import torch
from flwr.client import ClientApp, NumPyClient
from flwr.common import Context

from src.data.drift_injector import apply_drift
from src.data.loader import load_dataset
from src.data.partition import partition_data
from src.data.stream import build_stream_slice
from src.models.mlp import MLP
from src.models.training import evaluate, get_weights, set_weights, train_local

from src.drift.detectors import load_detector, save_detector
from src.chain.hashing import client_pseudonym, hash_weights
from src.chain.identity import client_digest, load_client_key, sign_digest
_CACHE = {}   # chaque processus Ray charge les données une seule fois


def get_client_data(cfg):
    """Retourne les partitions par client et les noms de variables.

    Le cache ne garde pas seulement les partitions : ``feature_names`` est
    nécessaire à l'injection de drift (``ap_hi``, ``weight``, etc.).
    """
    key = (cfg.seed, cfg.data.partition, cfg.data.dirichlet_alpha, cfg.data.n_clients)
    if key not in _CACHE:
        d = load_dataset(cfg)
        _CACHE[key] = {
            "clients": partition_data(d["X_train"], d["y_train"], cfg),
            "feature_names": list(d["feature_names"]),
        }
    return _CACHE[key]


class FLClient(NumPyClient):
    def __init__(self, cid, cfg, clients_data, feature_names=None):
        self.cid = cid
        self.cfg = cfg
        self.data = clients_data[cid]
        self.feature_names = feature_names
        d_in = self.data["X_train"].shape[1]
        self.model = MLP(d_in, cfg.model.hidden_sizes)

        stream = getattr(cfg.data, "stream", None)
        self.stream_enabled = bool(getattr(stream, "enabled", False))
        self.stream_chunk_size = getattr(stream, "chunk_size", None)
        self.stream_min_chunk_size = int(getattr(stream, "min_chunk_size", 128))
        self.stream_order = getattr(stream, "order", "shuffled")
        self.stream_reshuffle = bool(getattr(stream, "reshuffle_each_pass", True))
        self.n_train = len(self.data["y_train"])

    def _train_data_for_round(self, rnd, X_all, y_all):
        """Retourne (X, y, métadonnées) pour le round courant.

        ``X_all``/``y_all`` sont les tableaux COMPLETS du client, déjà driftés
        pour ce round. La tranche du flux est extraite après l'application du
        drift : le tirage par échantillon ne dépend donc pas du découpage.

        Le flux désactivé conserve exactement le comportement historique :
        tout le jeu d'entraînement local est utilisé à chaque round.
        """
        if not self.stream_enabled:
            return X_all, y_all, {
                "stream_pass": -1,
                "stream_slot": -1,
                "chunk_size": self.n_train,
                "n_train": self.n_train,
                "passes_completed": 0,
            }

        sl = build_stream_slice(
            self.n_train,
            rnd,
            self.cfg.fl.n_rounds,
            chunk_size=self.stream_chunk_size,
            min_chunk_size=self.stream_min_chunk_size,
            order=self.stream_order,
            reshuffle_each_pass=self.stream_reshuffle,
            seed=self.cfg.seed,
            client_id=self.cid,
        )
        return X_all[sl.indices], y_all[sl.indices], {
            "stream_pass": sl.pass_id,
            "stream_slot": sl.slot,
            "chunk_size": sl.chunk_size,
            "n_train": sl.n_train,
            "passes_completed": sl.passes_completed,
        }

    def fit(self, parameters, config):
        rnd = int(config["server_round"])
        set_weights(self.model, parameters)

        # Injection sur le tableau COMPLET, avant tout découpage en tranches.
        # apply_drift renvoie les mêmes tableaux si le drift est inactif : dans
        # ce cas le comportement historique est strictement conservé.
        Xtr_all, ytr_all, _ = apply_drift(
            self.data["X_train"], self.data["y_train"],
            self.cfg, self.cid, rnd, "train", self.feature_names,
        )
        X_train, y_train, stream_meta = self._train_data_for_round(
            rnd, Xtr_all, ytr_all
        )

        # Validation driftée : même règle que l'entraînement, mais tirage
        # distinct (salt « val »). Avant le round de drift, c'est un no-op.
        X_val, y_val, alpha = apply_drift(
            self.data["X_val"], self.data["y_val"],
            self.cfg, self.cid, rnd, "val", self.feature_names,
        )

        # 1) évaluation AVANT entraînement (le signal lu par le détecteur)
        before = evaluate(self.model, X_val, y_val)

        # détection : le détecteur lit le flux d'erreurs 0/1 de ce round
        det = {"detected": False, "raw_alarms": 0, "estimation": 0.0, "width": 0}
        if self.cfg.detection.enabled:
            detector = load_detector(self.cfg, self.cid)
            det = detector.update_round(before["errors"], rnd)
            save_detector(self.cfg, self.cid, detector)

        # 2) entraînement local sur la tranche du round (ou tout le jeu si flux off)
        loss = train_local(
            self.model, X_train, y_train,
            epochs=self.cfg.fl.local_epochs, lr=self.cfg.model.lr,
            batch_size=self.cfg.model.batch_size,
            seed=self.cfg.seed + 1000 * rnd + self.cid,
        )

        # 3) évaluation APRÈS entraînement sur la même validation driftée
        after = evaluate(self.model, X_val, y_val)

        weights = get_weights(self.model)
        metrics = {
            "cid": self.cid,
            # Empreinte du modèle local ; le serveur la recalcule à la
            # réception pour vérifier que les poids n'ont pas été altérés.
            "model_hash": hash_weights(weights),
            "client_signature": "",
            "acc_before": before["accuracy"],
            "f1_before": before["f1"],
            "acc_after": after["accuracy"],
            "f1_after": after["f1"],
            "train_loss": float(loss),
            "drift_active": int(alpha > 0),
            "drift_alpha": float(alpha),
            "drift_detected": int(det["detected"]),
            "detector_raw_alarms": int(det["raw_alarms"]),
            "detector_estimation": float(det["estimation"]),
            "detector_width": int(det["width"]),
            **stream_meta,
        }
        # Identité niveau 2 : le serveur envoie l'adresse du contrat quand les
        # signatures sont activées ; le client signe alors le hash de son modèle
        # avec SA clé (le serveur ne la connaît pas).
        if config.get("contract_address"):
            digest = client_digest(
                config["chain_id"], config["contract_address"], rnd,
                client_pseudonym(self.cid, self.cfg.blockchain.client_salt),
                metrics["model_hash"],
            )
            metrics["client_signature"] = sign_digest(
                load_client_key(self.cfg, self.cid), digest
            )
        # num_examples = taille de la tranche (et non la taille locale totale) :
        # la pondération FedAvg diffère donc des runs sans flux.
        return weights, len(y_train), metrics


def make_client_app(cfg) -> ClientApp:
    def client_fn(context: Context):
        torch.set_num_threads(1)
        cid = int(context.node_config["partition-id"])
        cached = get_client_data(cfg)
        return FLClient(
            cid, cfg, cached["clients"], cached["feature_names"]
        ).to_client()

    return ClientApp(client_fn=client_fn)