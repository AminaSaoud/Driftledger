export const pct = (x: number | null | undefined, digits = 1) =>
  x == null ? "—" : `${(x * 100).toFixed(digits)} %`;

export const num = (x: number | null | undefined, digits = 3) =>
  x == null ? "—" : x.toFixed(digits);

export const shortHash = (h: string | null | undefined, n = 6) =>
  !h ? "—" : h.length <= 2 * n + 2 ? h : `${h.slice(0, n + 2)}…${h.slice(-n)}`;

export const DECISION_LABEL: Record<string, string> = {
  kept: "Gardé",
  downweighted: "Pondéré",
  excluded: "Écarté",
};

export const POLICY_LABEL: Record<string, string> = {
  keep: "Garder (keep)",
  exclude: "Exclure (exclude)",
  downweight: "Pondérer (downweight)",
};

export const dateTime = (ts: number | null | undefined) =>
  ts == null ? "—" : new Date(ts * 1000).toLocaleString("fr-FR", {
    day: "2-digit", month: "2-digit", year: "numeric", hour: "2-digit", minute: "2-digit",
  });

export const SEVERITY_TONE: Record<string, "slate" | "amber" | "rose" | "sky"> = {
  aucune: "slate", faible: "sky", moyenne: "amber", "élevée": "rose",
};

export const AUDIT_ACTION_LABEL: Record<string, string> = {
  "alerte.prise_en_compte": "a pris en compte l'alerte",
  "alerte.qualification": "a qualifié la cause",
  "alerte.commentaire": "a commenté",
  "alerte.resolution_manuelle": "a résolu l'alerte",
};
