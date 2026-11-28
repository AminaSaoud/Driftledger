import type { OrgRound } from "./types";
import { pct } from "./format";

const DECISION_WORD: Record<string, string> = { kept: "gardée", downweighted: "pondérée", excluded: "écartée" };

/** Explication en clair de la décision du serveur pour un round. */
export function explainDecision(r: OrgRound | null, tolerance: number | null): string {
  if (!r) return "Aucune participation enregistrée pour l'instant.";
  const tol = tolerance ?? 0.02;
  if (r.decision_source === "forçage")
    return `Décision imposée par le coordinateur (${DECISION_WORD[r.decision ?? "kept"]}) : ${r.decision_reason}.`;
  if (r.decision_source === "statut")
    return `Mise à jour écartée : ${r.decision_reason} par le coordinateur.`;
  if (r.decision_source === "quorum")
    return `Round annulé : ${r.decision_reason}. Le modèle global n'a pas changé.`;
  if (r.hash_verified === 0)
    return "Mise à jour écartée : le hash des poids reçus ne correspond pas à celui annoncé.";
  if (r.signature_valid === 0)
    return "Mise à jour écartée : la signature ne correspond pas à l'adresse de votre organisation.";
  const err = 1 - r.acc_before;
  const sev = r.delta_e != null && r.e_ref != null
    ? `L'erreur du modèle global sur vos patients est de ${pct(err)}, contre ${pct(r.e_ref)} en temps normal (écart ${pct(r.delta_e)}, tolérance ${pct(tol)}).`
    : "";
  switch (r.decision) {
    case "excluded":
      return `Votre mise à jour n'a pas été agrégée ce round. ${sev}`;
    case "downweighted":
      return `Votre mise à jour a été agrégée avec un poids réduit (facteur ${
        r.downweight_factor?.toFixed(2) ?? "?"}). ${sev}`;
    default:
      if (r.flagged)
        return `Votre mise à jour a été gardée, mais une alerte est en cours (politique « keep »). ${sev}`;
      return "Votre mise à jour a été agrégée normalement : aucune dégradation mesurable.";
  }
}
