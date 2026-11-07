"""Stratégie serveur : FedAvg + évaluation globale + journalisation."""
from flwr.common import ndarrays_to_parameters
from flwr.server.strategy import FedAvg

from src.models.mlp import MLP
from src.models.training import evaluate, get_weights, set_weights


class LoggedFedAvg(FedAvg):
    def __init__(self, cfg, logger, test_data, d_in):
        self.cfg = cfg
        self.logger = logger
        self.X_test, self.y_test = test_data
        self.eval_model = MLP(d_in, cfg.model.hidden_sizes)

        n = cfg.data.n_clients
        initial = ndarrays_to_parameters(get_weights(MLP(d_in, cfg.model.hidden_sizes)))
        super().__init__(
            fraction_fit=cfg.fl.fraction_fit,
            fraction_evaluate=0.0,            # pas d'évaluation côté client
            min_fit_clients=n,
            min_available_clients=n,
            initial_parameters=initial,
            evaluate_fn=self._evaluate_global,
            on_fit_config_fn=lambda rnd: {"server_round": rnd},
        )

    def _evaluate_global(self, server_round, parameters, config):
        """Teste le modèle global sur le jeu de test (jamais vu par les clients)."""
        set_weights(self.eval_model, parameters)
        r = evaluate(self.eval_model, self.X_test, self.y_test)
        self.logger.log_global(round=server_round, accuracy=r["accuracy"],
                               f1=r["f1"], loss=r["loss"])
        self.logger.save()                    # sauvegarde à chaque round
        print(f"round {server_round:2d} | global acc {r['accuracy']:.4f} | f1 {r['f1']:.4f}")
        return r["loss"], {"accuracy": r["accuracy"], "f1": r["f1"]}

    def aggregate_fit(self, server_round, results, failures):
        # ordre fixe (par client) pour un calcul reproductible
        results = sorted(results, key=lambda r: int(r[1].metrics["cid"]))
        for _, fit_res in results:
            m = fit_res.metrics
            self.logger.log_client(
                round=server_round, client=int(m["cid"]),
                n_examples=fit_res.num_examples,
                acc_before=m["acc_before"], f1_before=m["f1_before"],
                acc_after=m["acc_after"], f1_after=m["f1_after"],
                train_loss=m["train_loss"], decision="kept",
            )
        return super().aggregate_fit(server_round, results, failures)