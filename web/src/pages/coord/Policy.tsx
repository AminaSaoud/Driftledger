import { useEffect, useState } from "react";
import { api } from "../../lib/api";
import { useApi, useRun } from "../../lib/data";
import type { PolicyData, PolicySettings } from "../../lib/types";
import { POLICY_LABEL, dateTime, shortHash } from "../../lib/format";
import { PilotBanner } from "../../components/pilot";
import { Card, ErrorBox, Loading, PageHeader } from "../../components/ui";

const FIELDS: { key: keyof PolicySettings; label: string; help: string; step: number; min: number; max?: number }[] = [
  { key: "reference_window", label: "Fenêtre de référence", help: "Rounds sains moyennés pour le niveau normal (e_ref).", step: 1, min: 1 },
  { key: "recovery_tolerance", label: "Tolérance de retour", help: "Écart d'erreur sous lequel l'organisation est réintégrée.", step: 0.005, min: 0 },
  { key: "min_factor", label: "Facteur minimal", help: "Poids minimal en pondération (0,05 = 5 % du poids normal).", step: 0.01, min: 0.01, max: 1 },
  { key: "severity_slope", label: "Pente de gravité", help: "facteur = max(minimal, 1 − pente × écart).", step: 0.5, min: 0 },
];

export default function CoordPolicy() {
  const { current } = useRun();
  const { data, error, loading, reload } = useApi<PolicyData>("/coord/policy");
  const [form, setForm] = useState<PolicySettings | null>(null);
  const [reason, setReason] = useState("");
  const [err, setErr] = useState<string | null>(null);
  const [ok, setOk] = useState<string | null>(null);

  useEffect(() => { if (data) setForm(data.effective); }, [data]);
  if (error) return <ErrorBox message={error} />;
  if (loading || !data || !form) return <Loading />;
  const changed = JSON.stringify(form) !== JSON.stringify(data.effective);

  const save = async () => {
    setErr(null); setOk(null);
    try {
      const res = await api<{ from_round: number }>(`/coord/policy?run=${encodeURIComponent(current?.name ?? "")}`,
        { method: "PUT", body: JSON.stringify({ ...form, reason }) });
      setOk(`Politique enregistrée : elle s'applique à partir du round ${res.from_round}.`);
      setReason("");
      reload();
    } catch (e) { setErr((e as Error).message); }
  };
  const disabled = !data.controllable;

  return (
    <>
      <PageHeader title="Politique de réaction" subtitle="Ce que fait le serveur quand une organisation signale un drift." />
      <PilotBanner info={data} run={data.run} />
      {err && <div className="mb-4"><ErrorBox message={err} /></div>}
      {ok && <div className="mb-4 rounded-lg border border-emerald-200 bg-emerald-50 px-4 py-3 text-sm text-emerald-800">{ok}</div>}

      <div className="grid gap-6 lg:grid-cols-3">
        <Card title="Réglages" className="lg:col-span-2">
          <div className="grid gap-3 sm:grid-cols-3">
            {data.policies.map((p) => (
              <button key={p} disabled={disabled} onClick={() => setForm({ ...form, on_drift: p })}
                className={`rounded-xl border p-4 text-left transition disabled:cursor-not-allowed ${form.on_drift === p
                  ? "border-brand-500 bg-brand-50 ring-1 ring-brand-500" : "border-slate-200 hover:bg-slate-50"}`}>
                <div className="font-medium text-ink">{POLICY_LABEL[p] ?? p}</div>
                <div className="mt-1 text-xs text-slate-500">
                  {p === "keep" && "L'organisation en alerte reste agrégée normalement."}
                  {p === "exclude" && "L'organisation en alerte est retirée de l'agrégation."}
                  {p === "downweight" && "Son poids diminue avec la gravité de la dégradation."}
                </div>
              </button>
            ))}
          </div>
          <div className="mt-5 grid gap-4 sm:grid-cols-2">
            {FIELDS.map((f) => (
              <label key={f.key} className="text-sm">
                <span className="font-medium text-slate-700">{f.label}</span>
                {data.initial[f.key] !== form[f.key] && <span className="ml-2 text-xs text-amber-700">initial : {String(data.initial[f.key])}</span>}
                <input type="number" step={f.step} min={f.min} max={f.max} disabled={disabled}
                  value={form[f.key] as number}
                  onChange={(e) => setForm({ ...form, [f.key]: f.step === 1 ? parseInt(e.target.value || "1") : parseFloat(e.target.value) })}
                  className="mt-1 w-full rounded-lg border border-slate-200 px-2.5 py-1.5 tabular-nums disabled:bg-slate-50" />
                <span className="mt-0.5 block text-xs text-slate-500">{f.help}</span>
              </label>
            ))}
          </div>
          {!disabled && (
            <div className="mt-5 flex flex-wrap items-center gap-2 border-t border-slate-100 pt-4">
              <input value={reason} onChange={(e) => setReason(e.target.value)} placeholder="Motif du changement (obligatoire)"
                className="min-w-64 flex-1 rounded-lg border border-slate-200 px-2.5 py-2 text-sm" />
              <button disabled={!changed || !reason.trim()} onClick={save}
                className="rounded-lg bg-brand-600 px-4 py-2 text-sm font-medium text-white hover:bg-brand-700 disabled:opacity-40">
                Appliquer au round {data.run.rounds_done + 1}
              </button>
            </div>
          )}
          <p className="mt-3 text-xs text-slate-500">
            Un changement ne s'applique qu'au round suivant ; l'état des organisations (alerte, niveau de référence) est conservé.
          </p>
        </Card>

        <Card title="Historique des changements">
          {data.history.length === 0 ? <p className="text-sm text-slate-500">Aucun changement sur ce run.</p> : (
            <ol className="space-y-3">
              {data.history.map((h) => {
                const d = h.details as { avant: PolicySettings; apres: PolicySettings; a_partir_du_round: number };
                return (
                  <li key={h.id} className="text-sm">
                    <div className="text-xs text-slate-500">{dateTime(h.ts)} · <span className="mono">{shortHash(h.actor, 4)}</span></div>
                    <div className="text-ink">{POLICY_LABEL[d.avant.on_drift] ?? d.avant.on_drift} → {POLICY_LABEL[d.apres.on_drift] ?? d.apres.on_drift}
                      <span className="text-xs text-slate-500"> (round {d.a_partir_du_round})</span></div>
                    {h.reason && <div className="text-xs text-slate-500">« {h.reason} »</div>}
                  </li>
                );
              })}
            </ol>
          )}
        </Card>
      </div>
    </>
  );
}
