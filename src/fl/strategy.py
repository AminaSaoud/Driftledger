"""Stratégie serveur : FedAvg + évaluation globale + journalisation + blockchain."""
import time
from dataclasses import replace

from flwr.common import ndarrays_to_parameters, parameters_to_ndarrays
from flwr.server.strategy import FedAvg

from src.chain.hashing import client_pseudonym, hash_weights
from src.chain.identity import (
    client_digest, load_client_addresses, recover_signer, signatures_enabled,
)
from src.chain.ipfs import NullIPFS
from src.chain.ledger import NullLedger
from src.data.drift_injector import new_concept_test
from src.fl.drift_policy import DriftPolicy
from src.models.mlp import MLP
from src.models.training import evaluate, get_weights, set_weights


class LoggedFedAvg(FedAvg):
    def __init__(self, cfg, logger, test_data, d_in, feature_names=None, ledger=None,
                 ipfs=None):
        self.cfg = cfg
        self.logger = logger
        self.X_test, self.y_test = test_data
        self.feature_names = feature_names
        self.eval_model = MLP(d_in, cfg.model.hidden_sizes)
        # État de marquage des clients, conservé tout le run côté serveur.
        self.policy = DriftPolicy.from_config(cfg)
        # Journal d'audit (NullLedger si la blockchain est désactivée).
        self.ledger = ledger if ledger is not None else NullLedger()
        # Stockage des modèles (NullIPFS si IPFS désactivé : CID vide).
        self.ipfs = ipfs if ipfs is not None else NullIPFS()
        self.global_cids = {}
        # Identité niveau 2 : chaque client signe le hash de son modèle.
        self.signatures = signatures_enabled(cfg) and self.ledger.enabled
        self.client_addresses = load_client_addresses(cfg) if self.signatures else {}
        self.client_salt = cfg.blockchain.client_salt
        self._last_round_end = time.perf_counter()

        n = cfg.data.n_clients
        initial_weights = get_weights(MLP(d_in, cfg.model.hidden_sizes))
        # Hash du modèle global courant : reste inchangé si un round n'agrège
        # aucun client (tous exclus).
        self.global_hash = hash_weights(initial_weights)
        self.global_weights = initial_weights
        initial = ndarrays_to_parameters(initial_weights)
        super().__init__(
            fraction_fit=cfg.fl.fraction_fit,
            fraction_evaluate=0.0,            # pas d'évaluation côté client
            min_fit_clients=n,
            min_available_clients=n,
            initial_parameters=initial,
            evaluate_fn=self._evaluate_global,
            on_fit_config_fn=self._fit_config,
        )

    def _fit_config(self, rnd):
        """Configuration envoyée aux clients ; contrat et chaîne si signatures actives."""
        config = {"server_round": rnd}
        if self.signatures:
            config["contract_address"] = self.ledger.address
            config["chain_id"] = self.ledger.chain_id
        return config

    def _evaluate_global(self, server_round, parameters, config):
        """Teste le modèle global sur le jeu de test (jamais vu par les clients)."""
        set_weights(self.eval_model, parameters)
        r = evaluate(self.eval_model, self.X_test, self.y_test)

        # parameters = modèle global issu de l'agrégation de ce round. Les
        # rounds >= 1 sont sauvegardés (et envoyés sur IPFS) dans
        # aggregate_fit ; ici seulement le modèle initial (round 0).
        if server_round == 0:
            self.logger.save_model("round_000_global", parameters)
        row = {
            "round": server_round,
            "accuracy": r["accuracy"],
            "f1": r["f1"],
            "loss": r["loss"],
            "global_model_hash": hash_weights(parameters),
            "global_model_cid": self.global_cids.get(server_round, ""),
        }

        # Nouveau concept : même règle que le drift, appliquée au test global.
        # Les colonnes restent vides (absentes de la ligne) avant le drift.
        if self.cfg.drift.enabled and server_round >= self.cfg.drift.round:
            X_new, y_new = new_concept_test(
                self.X_test, self.y_test, self.cfg, self.feature_names
            )
            r_new = evaluate(self.eval_model, X_new, y_new)
            row["acc_new"] = r_new["accuracy"]
            row["f1_new"] = r_new["f1"]

        self.logger.log_global(**row)
        self.logger.save()                    # sauvegarde à chaque round
        print(f"round {server_round:2d} | global acc {r['accuracy']:.4f} | f1 {r['f1']:.4f}")
        return r["loss"], {"accuracy": r["accuracy"], "f1": r["f1"]}

    def aggregate_fit(self, server_round, results, failures):
        # ordre fixe (par client) pour un calcul reproductible
        results = sorted(results, key=lambda r: int(r[1].metrics["cid"]))
        decisions = self.policy.decide(server_round, [
            {
                "cid": fit_res.metrics["cid"],
                "num_examples": fit_res.num_examples,
                "acc_before": fit_res.metrics["acc_before"],
                "drift_detected": fit_res.metrics.get("drift_detected", 0),
            }
            for _, fit_res in results
        ])

        kept_results = []
        chain_records = []
        ipfs_s = 0.0
        for (proxy, fit_res), d in zip(results, decisions):
            m = fit_res.metrics
            cid = int(m["cid"])
            # Intégrité : le serveur recalcule le hash des poids reçus et le
            # compare à celui annoncé par le client.
            weights = parameters_to_ndarrays(fit_res.parameters)
            model_hash = hash_weights(weights)
            claimed = m.get("model_hash")
            hash_ok = claimed == model_hash
            if not hash_ok:
                print(f"round {server_round:2d} | client {cid} : hash du modèle "
                      "non conforme, mise à jour exclue")
                d = replace(d, decision="excluded", weight=0)
            client_id = client_pseudonym(cid, self.client_salt)
            # Sur la chaîne : le hash ENGAGÉ par le client (celui qu'il signe).
            # S'il diffère des poids reçus, le fichier sauvegardé ne passera pas
            # verifyLocal : l'altération reste visible à l'audit.
            committed_hash = claimed if _is_hash(claimed) else model_hash

            signature = m.get("client_signature", "") or ""
            sig_ok = None                     # non applicable sans signatures
            if self.signatures:
                digest = client_digest(self.ledger.chain_id, self.ledger.address,
                                       server_round, client_id, committed_hash)
                signer = recover_signer(digest, signature) if signature else None
                sig_ok = signer is not None and signer == self.client_addresses.get(cid)
                if not sig_ok:
                    print(f"round {server_round:2d} | client {cid} : signature "
                          "invalide, mise à jour exclue")
                    d = replace(d, decision="excluded", weight=0)

            path = self.logger.save_model(f"round_{server_round:03d}_client_{cid}", weights)
            t_ipfs = time.perf_counter()
            ipfs_cid = self.ipfs.add_file(path)
            ipfs_s += time.perf_counter() - t_ipfs
            self.logger.log_client(
                round=server_round, client=int(m["cid"]),
                n_examples=fit_res.num_examples,
                acc_before=m["acc_before"], f1_before=m["f1_before"],
                acc_after=m["acc_after"], f1_after=m["f1_after"],
                train_loss=m["train_loss"],
                client_id=client_id,
                model_hash=model_hash,
                hash_verified=int(hash_ok),
                signature_valid="" if sig_ok is None else int(sig_ok),
                ipfs_cid=ipfs_cid,
                # Décision de la politique serveur (strategy.on_drift).
                decision=d.decision,
                agg_weight=d.weight,
                flagged=int(d.flagged),
                e_ref=d.e_ref,
                delta_e=d.delta_e,
                downweight_factor=d.factor,
                # Métadonnées du flux (valeurs neutres si flux désactivé).
                stream_pass=m.get("stream_pass", -1),
                stream_slot=m.get("stream_slot", -1),
                chunk_size=m.get("chunk_size", fit_res.num_examples),
                n_train=m.get("n_train", fit_res.num_examples),
                passes_completed=m.get("passes_completed", 0),
                # Vérité terrain de l'injection (utile pour les futurs
                # détecteurs : vrais/faux positifs).
                drift_active=m.get("drift_active", 0),
                drift_alpha=m.get("drift_alpha", 0.0),

                drift_detected=m.get("drift_detected", 0),
                detector_raw_alarms=m.get("detector_raw_alarms", 0),
                detector_estimation=m.get("detector_estimation", 0.0),
                detector_width=m.get("detector_width", 0),
            )
            chain_records.append({
                "client_id": client_id,
                "model_hash": committed_hash,
                "acc_before": m["acc_before"],
                "acc_after": m["acc_after"],
                "f1_after": m["f1_after"],
                "drift_detected": m.get("drift_detected", 0),
                "decision": d.decision,
                "ipfs_cid": ipfs_cid,
                "signature": signature,
            })
            if d.decision == "excluded":
                continue
            if d.weight != fit_res.num_examples:
                # FedAvg pondère par num_examples : on le remplace par le poids
                # réduit (copie, l'objet reçu n'est pas modifié).
                fit_res = replace(fit_res, num_examples=d.weight)
            kept_results.append((proxy, fit_res))

        if not kept_results:
            # FedAvg renvoie None : Flower conserve le modèle global précédent.
            print(f"round {server_round:2d} | tous les clients sont écartés : "
                  "modèle global inchangé")
        params, metrics = super().aggregate_fit(server_round, kept_results, failures)
        if params is not None:
            self.global_weights = parameters_to_ndarrays(params)
            self.global_hash = hash_weights(self.global_weights)
        # Modèle global de ce round (inchangé si tous les clients sont exclus).
        path = self.logger.save_model(f"round_{server_round:03d}_global", self.global_weights)
        t_ipfs = time.perf_counter()
        global_cid = self.ipfs.add_file(path)
        ipfs_s += time.perf_counter() - t_ipfs
        self.global_cids[server_round] = global_cid

        # Temps FL du round (depuis la fin du round précédent), mesuré avant
        # l'écriture sur la chaîne pour calculer la part d'overhead.
        now = time.perf_counter()
        round_fl_s = now - self._last_round_end
        rows = self.ledger.record_round(
            server_round, chain_records, self.global_hash, len(kept_results),
            global_cid=global_cid,
        )
        # Durée réelle (horloge murale) de l'écriture sur la chaîne pour ce
        # round : en mode per_client les transactions sont concurrentes, on ne
        # peut donc pas additionner leurs latences.
        round_chain_s = time.perf_counter() - now
        for row in rows:
            self.logger.log_chain(**row, round_fl_s=round_fl_s,
                                  round_chain_s=round_chain_s, round_ipfs_s=ipfs_s)
        self._last_round_end = time.perf_counter()
        return params, metrics


def _is_hash(h) -> bool:
    """Chaîne ``0x`` + 64 caractères hexadécimaux ?"""
    if not isinstance(h, str) or len(h) != 66 or not h.startswith("0x"):
        return False
    try:
        bytes.fromhex(h[2:])
    except ValueError:
        return False
    return True
