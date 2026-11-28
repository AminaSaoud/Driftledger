"""Alertes de drift d'une organisation, dérivées des métriques du run.

Une alerte = un ÉPISODE : elle commence au round où le détecteur de
l'organisation signale un drift (``drift_detected``) et dure tant que le
serveur garde l'organisation marquée (``flagged``). Elle est résolue
AUTOMATIQUEMENT au premier round où ``flagged`` repasse à 0, c'est-à-dire quand
``delta_e`` revient sous la tolérance (règle de src/fl/drift_policy.py). Une
détection sans dégradation mesurable (marquage immédiatement levé) donne une
alerte résolue dans le même round.

Cycle de vie (spécification du portail) :
    Ouverte -> Prise en compte -> Qualifiée -> Résolue
La partie humaine (prise en compte, cause, commentaires, résolution manuelle)
est stockée dans la base (api/db.py). La qualification est INFORMATIVE : elle
ne modifie pas l'agrégation.
"""

CAUSES = {
    "nouveau_protocole": "Nouveau protocole de soins",
    "changement_appareil": "Changement d'appareil de mesure",
    "epidemie": "Épidémie / changement de population",
    "panne_saisie": "Panne ou erreur de saisie",
    "inconnue": "Cause inconnue",
}

STATUS_LABEL = {
    "ouverte": "Ouverte",
    "prise_en_compte": "Prise en compte",
    "qualifiee": "Qualifiée",
    "resolue": "Résolue",
}


def severity_label(delta_e, thresholds) -> str:
    if delta_e is None:
        return "aucune"
    low, high = thresholds
    if delta_e <= low:
        return "faible"
    if delta_e <= high:
        return "moyenne"
    return "élevée"


def _flag(row) -> bool:
    """Marquage du round ; les anciens runs sans colonne flagged utilisent l'alerte."""
    f = row.get("flagged")
    return bool(f) if f is not None else bool(row.get("drift_detected"))


def detect_episodes(rows: list) -> list:
    """Épisodes d'alerte à partir des lignes (triées par round) d'une organisation."""
    episodes, cur = [], None
    for r in rows:
        if cur is not None:
            if _flag(r):
                cur["rounds"].append(r)
                continue
            cur["end_round"] = r["round"]          # rétablie à ce round
            episodes.append(cur)
            cur = None
        if r.get("drift_detected"):
            if _flag(r):
                cur = {"start_round": r["round"], "rounds": [r], "end_round": None}
            else:                                   # détection sans dégradation
                episodes.append({"start_round": r["round"], "rounds": [r],
                                 "end_round": r["round"], "no_degradation": True})
    if cur is not None:
        episodes.append(cur)
    return episodes


def build_alerts(run: str, org: int, rows: list, states: dict, comment_counts: dict,
                 thresholds) -> list:
    alerts = []
    for ep in detect_episodes(rows):
        aid = f"{run}:{org}:{ep['start_round']}"
        st = states.get(aid, {})
        first, last = ep["rounds"][0], ep["rounds"][-1]
        deltas = [r["delta_e"] for r in ep["rounds"] if r.get("delta_e") is not None]
        max_delta = max(deltas) if deltas else None
        auto_resolved = ep["end_round"] is not None
        if st.get("resolved_at") or auto_resolved:
            status = "resolue"
        elif st.get("cause"):
            status = "qualifiee"
        elif st.get("acknowledged_at"):
            status = "prise_en_compte"
        else:
            status = "ouverte"
        decisions = {}
        for r in ep["rounds"]:
            d = r.get("decision") or "kept"
            decisions[d] = decisions.get(d, 0) + 1
        alerts.append({
            "id": aid,
            "run": run,
            "org": org,
            "start_round": ep["start_round"],
            "end_round": ep["end_round"],
            "last_round": last["round"],
            "duration": len(ep["rounds"]),
            "no_degradation": bool(ep.get("no_degradation")),
            "e_ref": first.get("e_ref"),
            "error_start": 1 - first["acc_before"],
            "error_now": 1 - last["acc_before"],
            "delta_e_now": last.get("delta_e"),
            "delta_e_max": max_delta,
            "severity": severity_label(max_delta, thresholds),
            "decision_now": last.get("decision"),
            "decisions": decisions,
            "status": status,
            "status_label": STATUS_LABEL[status],
            "resolution": ("manuelle" if st.get("resolved_at")
                           else "automatique" if auto_resolved else None),
            "acknowledged_at": st.get("acknowledged_at"),
            "acknowledged_by": st.get("acknowledged_by"),
            "cause": st.get("cause"),
            "cause_label": CAUSES.get(st.get("cause")) if st.get("cause") else None,
            "cause_note": st.get("cause_note"),
            "qualified_at": st.get("qualified_at"),
            "qualified_by": st.get("qualified_by"),
            "resolved_at": st.get("resolved_at"),
            "resolved_by": st.get("resolved_by"),
            "resolution_note": st.get("resolution_note"),
            "comments": comment_counts.get(aid, 0),
        })
    # Plus récentes d'abord.
    return sorted(alerts, key=lambda a: a["start_round"], reverse=True)
