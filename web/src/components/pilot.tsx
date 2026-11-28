import { useState } from "react";
import type { ReactNode } from "react";
import { Lock, Radio } from "lucide-react";
import type { ControlInfo, RunSummary } from "../lib/types";

/** Bandeau : peut-on piloter le run affiché ? Sinon, pourquoi. */
export function PilotBanner({ info, run }: { info: ControlInfo; run: RunSummary }) {
  if (info.controllable) {
    return (
      <div className="mb-6 flex items-center gap-2 rounded-lg border border-emerald-200 bg-emerald-50 px-4 py-3 text-sm text-emerald-900">
        <Radio size={16} />
        Run piloté depuis le portail : vos actions s'appliquent au round {run.rounds_done + 1}.
        {info.control.mode === "manuel" && " Mode manuel : chaque round attend votre ouverture."}
      </div>
    );
  }
  return (
    <div className="mb-6 flex items-start gap-2 rounded-lg border border-slate-200 bg-slate-50 px-4 py-3 text-sm text-slate-600">
      <Lock size={16} className="mt-0.5 shrink-0" />
      <div>
        <span className="font-medium text-slate-700">Lecture seule.</span>{" "}
        {info.launched_from_portal
          ? "Ce run est terminé : il n'y a plus de round à piloter."
          : "Ce run n'a pas été lancé depuis le portail. Lancez-en un depuis le Centre de simulation pour le piloter."}
      </div>
    </div>
  );
}

/** Bouton qui demande un motif (obligatoire par défaut) avant d'agir. */
export function ReasonAction({ label, confirmLabel, onConfirm, tone = "slate", disabled, placeholder, optional, icon }: {
  label: ReactNode; confirmLabel?: string; onConfirm: (reason: string) => Promise<void> | void;
  tone?: "slate" | "rose" | "brand" | "amber"; disabled?: boolean; placeholder?: string; optional?: boolean;
  icon?: ReactNode;
}) {
  const [open, setOpen] = useState(false);
  const [reason, setReason] = useState("");
  const [busy, setBusy] = useState(false);
  const cls = {
    slate: "border border-slate-200 text-slate-700 hover:bg-slate-50",
    rose: "border border-rose-200 text-rose-700 hover:bg-rose-50",
    amber: "border border-amber-200 text-amber-800 hover:bg-amber-50",
    brand: "bg-brand-600 text-white hover:bg-brand-700",
  }[tone];
  if (!open) {
    return (
      <button disabled={disabled} onClick={() => setOpen(true)}
        className={`inline-flex items-center gap-1.5 rounded-lg px-3 py-1.5 text-sm font-medium disabled:opacity-40 ${cls}`}>
        {icon}{label}
      </button>
    );
  }
  const submit = async () => {
    setBusy(true);
    try { await onConfirm(reason.trim()); setOpen(false); setReason(""); } finally { setBusy(false); }
  };
  return (
    <div className="flex items-center gap-2">
      <input autoFocus value={reason} onChange={(e) => setReason(e.target.value)}
        onKeyDown={(e) => { if (e.key === "Enter" && (optional || reason.trim())) submit(); if (e.key === "Escape") setOpen(false); }}
        placeholder={placeholder ?? (optional ? "Note (facultatif)" : "Motif (obligatoire)")}
        className="w-56 rounded-lg border border-slate-300 px-2.5 py-1.5 text-sm focus:border-brand-500 focus:outline-none" />
      <button disabled={busy || (!optional && !reason.trim())} onClick={submit}
        className={`rounded-lg px-3 py-1.5 text-sm font-medium disabled:opacity-40 ${cls}`}>
        {confirmLabel ?? "Confirmer"}
      </button>
      <button onClick={() => setOpen(false)} className="text-xs text-slate-500 hover:underline">annuler</button>
    </div>
  );
}

export const ROUND_STATE_LABEL: Record<string, string> = {
  planifie: "Planifié", collecte: "Collecte", agregation: "Agrégation",
  publication: "Publication", termine: "Terminé", annule: "Annulé",
};

export const SOURCE_LABEL: Record<string, string> = {
  "politique": "Politique", "forçage": "Forçage", "statut": "Statut", "intégrité": "Intégrité", "quorum": "Quorum",
};
