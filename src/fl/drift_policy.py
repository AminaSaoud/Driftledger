"""Politique serveur face au drift : keep, exclude ou downweight.

Module pur (pas d'import Flower ni torch) : il reçoit les métriques des
clients d'un round et renvoie, pour chacun, une décision et un poids
d'agrégation FedAvg.

Principe :

1. Un client est MARQUÉ au round où son détecteur signale un drift
   (``drift_detected``).
2. À ce moment, on fige une erreur de référence ``e_ref`` : la moyenne de
   ``1 - acc_before`` sur les ``reference_window`` derniers rounds où le
   client n'était pas marqué. ``acc_before`` est l'accuracy du modèle GLOBAL
   sur la validation locale, avant entraînement local.
3. À chaque round où il est marqué, on mesure la gravité
   ``delta_e = (1 - acc_before) - e_ref`` : de combien le modèle global se
   trompe plus qu'avant sur ce client.
   On n'utilise PAS ``erreur_après - erreur_avant`` : l'entraînement local
   adapte le modèle au nouveau concept, donc l'erreur après entraînement
   baisse justement quand il y a drift (facteur toujours égal à 1).
4. Le client redevient ``kept`` dès que ``delta_e <= recovery_tolerance``
   (sa performance est revenue au niveau de référence). C'est aussi le cas
   si, au round même de la détection, aucune dégradation n'est mesurable.

Décisions :
- ``keep``       : le marquage est calculé et journalisé, mais le client est
                   toujours agrégé avec son poids normal.
- ``exclude``    : le client marqué est retiré de l'agrégation.
- ``downweight`` : ``factor = max(min_factor, 1 - severity_slope * delta_e)``
                   (borné à 1), poids = ``max(1, round(num_examples * factor))``.
"""
from dataclasses import dataclass, field

POLICIES = ("keep", "exclude", "downweight")


@dataclass
class ClientState:
    """État d'un client conservé par le serveur d'un round à l'autre."""
    history: list = field(default_factory=list)   # erreurs des rounds non marqués
    flagged: bool = False
    e_ref: float = None
    flagged_since: int = None


@dataclass
class Decision:
    cid: int
    decision: str            # kept | excluded | downweighted
    weight: int              # num_examples utilisé par FedAvg (0 si exclu)
    flagged: bool
    error: float             # 1 - acc_before de ce round
    e_ref: float = None      # None si le client n'est pas marqué
    delta_e: float = None
    factor: float = 1.0


class DriftPolicy:
    def __init__(self, on_drift="keep", reference_window=3,
                 recovery_tolerance=0.02, min_factor=0.05, severity_slope=2.0):
        if on_drift not in POLICIES:
            raise ValueError(
                f"strategy.on_drift inconnu : {on_drift} (attendu : {POLICIES})"
            )
        if reference_window < 1:
            raise ValueError("strategy.reference_window doit être >= 1")
        self.on_drift = on_drift
        self.reference_window = int(reference_window)
        self.recovery_tolerance = float(recovery_tolerance)
        self.min_factor = float(min_factor)
        self.severity_slope = float(severity_slope)
        self.states = {}

    @classmethod
    def from_config(cls, cfg):
        s = cfg.strategy
        return cls(
            on_drift=s.on_drift,
            reference_window=getattr(s, "reference_window", 3),
            recovery_tolerance=getattr(s, "recovery_tolerance", 0.02),
            min_factor=getattr(s, "min_factor", 0.05),
            severity_slope=getattr(s, "severity_slope", 2.0),
        )

    def update(self, on_drift=None, reference_window=None, recovery_tolerance=None,
               min_factor=None, severity_slope=None) -> None:
        """Change les réglages en cours de run (portail coordinateur).

        L'état des clients (marquage, référence, historique) est CONSERVÉ : un
        client déjà marqué le reste, seule la réaction change au round suivant.
        """
        if on_drift is not None:
            if on_drift not in POLICIES:
                raise ValueError(f"strategy.on_drift inconnu : {on_drift}")
            self.on_drift = on_drift
        if reference_window is not None:
            if int(reference_window) < 1:
                raise ValueError("reference_window doit être >= 1")
            self.reference_window = int(reference_window)
        if recovery_tolerance is not None:
            self.recovery_tolerance = float(recovery_tolerance)
        if min_factor is not None:
            if not 0 < float(min_factor) <= 1:
                raise ValueError("min_factor doit être dans ]0, 1]")
            self.min_factor = float(min_factor)
        if severity_slope is not None:
            self.severity_slope = float(severity_slope)

    def settings(self) -> dict:
        return {"on_drift": self.on_drift, "reference_window": self.reference_window,
                "recovery_tolerance": self.recovery_tolerance, "min_factor": self.min_factor,
                "severity_slope": self.severity_slope}

    def _factor(self, delta_e: float) -> float:
        return min(1.0, max(self.min_factor, 1.0 - self.severity_slope * delta_e))

    def decide_client(self, rnd: int, cid: int, num_examples: int,
                      acc_before: float, drift_detected: bool) -> Decision:
        """Met à jour l'état du client et renvoie sa décision pour ce round."""
        st = self.states.setdefault(cid, ClientState())
        error = 1.0 - float(acc_before)

        # 1) Nouveau marquage : la référence vient des rounds sains précédents.
        if drift_detected and not st.flagged:
            st.flagged = True
            st.flagged_since = rnd
            ref = st.history[-self.reference_window:]
            # Sans historique (détection dès le 1er round), la gravité ne peut
            # pas être mesurée : on prend la référence la plus stricte (0),
            # donc delta_e = erreur courante.
            st.e_ref = sum(ref) / len(ref) if ref else 0.0

        delta_e = None
        if st.flagged:
            delta_e = error - st.e_ref
            # 2) Rétablissement : performance revenue au niveau de référence.
            if delta_e <= self.recovery_tolerance:
                st.flagged = False
                st.flagged_since = None

        e_ref = st.e_ref if delta_e is not None else None

        if not st.flagged:
            # Seuls les rounds sains alimentent la future référence.
            st.history.append(error)
            del st.history[:-self.reference_window]
            return Decision(cid, "kept", int(num_examples), False, error,
                            e_ref, delta_e, 1.0)

        if self.on_drift == "exclude":
            return Decision(cid, "excluded", 0, True, error, e_ref, delta_e, 0.0)
        if self.on_drift == "downweight":
            factor = self._factor(delta_e)
            weight = max(1, round(num_examples * factor))
            return Decision(cid, "downweighted", weight, True, error,
                            e_ref, delta_e, factor)
        # keep : marqué (journalisé) mais agrégé normalement.
        return Decision(cid, "kept", int(num_examples), True, error,
                        e_ref, delta_e, 1.0)

    def decide(self, rnd: int, reports) -> list:
        """reports : itérable de dicts {cid, num_examples, acc_before, drift_detected}."""
        return [
            self.decide_client(rnd, int(r["cid"]), int(r["num_examples"]),
                               float(r["acc_before"]), bool(r["drift_detected"]))
            for r in reports
        ]
