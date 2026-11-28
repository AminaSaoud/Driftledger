import { useMemo, useState } from "react";
import { Gavel, X } from "lucide-react";
import { post } from "../../lib/api";
import { useApi, useRun } from "../../lib/data";
import type { DecisionRow, DecisionsData } from "../../lib/types";
import { DECISION_LABEL, dateTime, pct } from "../../lib/format";
import { PilotBanner, ReasonAction, SOURCE_LABEL } from "../../components/pilot";
import { Badge, Card, ErrorBox, Loading, PageHeader } from "../../components/ui";

const CELL = {
  kept: "bg-emerald-100 text-emerald-800",
  downweighted: "bg-sky-100 text-sky-800",
  excluded: "bg-rose-100 text-rose-800",
} as const;

export default function CoordDecisions() {
  const { current } = useRun();
  const { data, error, loading, reload } = useApi<DecisionsData>("/coord/decisions");
  const [sel, setSel] = useState<DecisionRow | null>(null);
  const [form, setForm] = useState({ org: 0, decision: "excluded", factor: 0.3, scope: "next", reason: "" });
  const [err, setErr] = useState<string | null>(null);

  const grid = useMemo(() => {
    const g: Record<number, Record<number, DecisionRow>> = {};
    for (const r of data?.rows ?? []) (g[r.round] ??= {})[r.client] = r;
    return g;
  }, [data]);

  if (error) return <ErrorBox message={error} />;
  if (loading || !data) return <Loading />;
  const orgs = [...new Set(data.rows.map((r) => r.client))].sort((a, b) => a - b);
  const rounds = Object.keys(grid).map(Number).sort((a, b) => a - b);
  const q = `?run=${encodeURIComponent(current?.name ?? "")}`;
  const notPolicy = data.rows.filter((r) => r.decision_source && r.decision_source !== "politique");

  const submit = async () => {
    setErr(null);
    try {
      await post(`/coord/decisions/override${q}`, {
        org: form.org, decision: form.decision, scope: form.scope, reason: form.reason,
        factor: form.decision === "downweighted" ? form.factor : null,
      });
      setForm({ ...form, reason: "" });
      reload();
    } catch (e) { setErr((e as Error).message); }
  };
  const cancel = async (org: string, reason: string) => {
    setErr(null);
    try { await post(`/coord/decisions/override/${org}/cancel${q}`, { reason }); reload(); }
    catch (e) { setErr((e as Error).message); }
  };

  return (
    <>
      <PageHeader title="Décisions" subtitle="Qui a été gardé, pondéré ou exclu à chaque round, et pourquoi." />
      <PilotBanner info={data} run={data.run} />
      {err && <div className="mb-4"><ErrorBox message={err} /></div>}

      <div className="grid gap-6 lg:grid-cols-3">
        <Card title="Décisions par round et par organisation" className="lg:col-span-2"
          action={<div className="flex gap-2 text-xs">{(["kept", "downweighted", "excluded"] as const).map((d) =>
            <span key={d} className={`rounded px-1.5 py-0.5 ${CELL[d]}`}>{DECISION_LABEL[d]}</span>)}</div>}>
          <div className="max-h-[480px] overflow-auto">
            <table className="w-full text-sm">
              <thead className="sticky top-0 bg-white text-xs uppercase tracking-wide text-slate-500">
                <tr><th className="pb-2 text-left">Round</th>
                  {orgs.map((o) => <th key={o} className="pb-2">Org {o}</th>)}</tr>
              </thead>
              <tbody className="tabular-nums">
                {[...rounds].reverse().map((rnd) => (
                  <tr key={rnd}>
                    <td className="py-0.5 pr-2 text-slate-600">{rnd}</td>
                    {orgs.map((o) => {
                      const r = grid[rnd][o];
                      if (!r) return <td key={o} />;
                      const special = r.decision_source && r.decision_source !== "politique";
                      return (
                        <td key={o} className="p-0.5">
                          <button onClick={() => setSel(r)} title={r.decision_reason || DECISION_LABEL[r.decision]}
                            className={`w-full rounded px-1 py-1 text-xs font-medium ${CELL[r.decision]} ${sel === r ? "ring-2 ring-ink" : ""} ${special ? "underline decoration-dotted" : ""}`}>
                            {r.decision === "downweighted" ? pct(r.influence, 0) : DECISION_LABEL[r.decision]}
                            {special && " *"}
                          </button>
                        </td>
                      );
                    })}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <p className="mt-2 text-xs text-slate-500">* décision qui ne vient pas de la politique (forçage, statut, intégrité ou quorum). Cliquez sur une case pour le détail.</p>
        </Card>

        <div className="space-y-6">
          <Card title={sel ? `Round ${sel.round} · Org ${sel.client}` : "Détail"}>
            {!sel ? <p className="text-sm text-slate-500">Sélectionnez une case du tableau.</p> : (
              <dl className="grid grid-cols-[auto_1fr] gap-x-3 gap-y-1.5 text-sm">
                <dt className="text-slate-500">Décision</dt><dd className="font-medium">{DECISION_LABEL[sel.decision]}</dd>
                <dt className="text-slate-500">Origine</dt><dd>{SOURCE_LABEL[sel.decision_source ?? "politique"] ?? sel.decision_source}</dd>
                <dt className="text-slate-500">Raison</dt><dd>{sel.decision_reason || "aucune dégradation"}</dd>
                <dt className="text-slate-500">Gravité</dt><dd>{sel.delta_e == null ? "—" : pct(sel.delta_e)}</dd>
                <dt className="text-slate-500">Influence</dt><dd>{pct(sel.influence)} (poids {sel.agg_weight ?? "—"})</dd>
                <dt className="text-slate-500">Précision reçue</dt><dd>{pct(sel.acc_before)}</dd>
              </dl>
            )}
          </Card>

          {data.controllable && (
            <Card title={<span className="inline-flex items-center gap-1.5"><Gavel size={15} />Forcer une décision</span>}>
              <div className="grid grid-cols-2 gap-2 text-sm">
                <select value={form.org} onChange={(e) => setForm({ ...form, org: +e.target.value })} className="rounded-lg border border-slate-200 px-2 py-1.5">
                  {orgs.map((o) => <option key={o} value={o}>Org {o}</option>)}
                </select>
                <select value={form.decision} onChange={(e) => setForm({ ...form, decision: e.target.value })} className="rounded-lg border border-slate-200 px-2 py-1.5">
                  <option value="excluded">Exclure</option><option value="downweighted">Pondérer</option><option value="kept">Garder</option>
                </select>
                {form.decision === "downweighted" && (
                  <label className="col-span-2 flex items-center gap-2 text-xs text-slate-600">Facteur
                    <input type="number" min={0.05} max={0.95} step={0.05} value={form.factor}
                      onChange={(e) => setForm({ ...form, factor: +e.target.value })} className="w-20 rounded border border-slate-200 px-2 py-1" />
                  </label>
                )}
                <select value={form.scope} onChange={(e) => setForm({ ...form, scope: e.target.value })} className="col-span-2 rounded-lg border border-slate-200 px-2 py-1.5">
                  <option value="next">Round suivant uniquement</option><option value="until_revoked">Jusqu'à annulation</option>
                </select>
                <input value={form.reason} onChange={(e) => setForm({ ...form, reason: e.target.value })}
                  placeholder="Motif (obligatoire)" className="col-span-2 rounded-lg border border-slate-200 px-2.5 py-1.5" />
              </div>
              <button disabled={!form.reason.trim()} onClick={submit}
                className="mt-3 w-full rounded-lg bg-brand-600 py-2 text-sm font-medium text-white hover:bg-brand-700 disabled:opacity-40">
                Appliquer au round {data.run.rounds_done + 1}
              </button>
              <p className="mt-2 text-xs text-slate-500">Un forçage ne peut jamais réintégrer une mise à jour dont le hash ou la signature est invalide.</p>
            </Card>
          )}

          {Object.keys(data.overrides).length > 0 && (
            <Card title="Forçages actifs">
              <ul className="space-y-3">
                {Object.entries(data.overrides).map(([org, ov]) => (
                  <li key={org} className="text-sm">
                    <div className="flex items-center justify-between">
                      <span className="font-medium text-ink">Org {org} : {DECISION_LABEL[ov.decision]}{ov.factor ? ` (×${ov.factor})` : ""}</span>
                      <Badge>{ov.scope === "next" ? `round ${ov.from_round}` : `dès le round ${ov.from_round}`}</Badge>
                    </div>
                    <div className="text-xs text-slate-500">« {ov.reason} » · {dateTime(ov.at)}</div>
                    {data.controllable && <div className="mt-1"><ReasonAction label={<><X size={12} />Annuler</>} onConfirm={(r) => cancel(org, r)} /></div>}
                  </li>
                ))}
              </ul>
            </Card>
          )}
        </div>
      </div>

      {notPolicy.length > 0 && (
        <Card title="Décisions hors politique" className="mt-6">
          <table className="w-full text-sm">
            <thead className="text-left text-xs uppercase tracking-wide text-slate-500">
              <tr><th className="pb-2">Round</th><th className="pb-2">Org</th><th className="pb-2">Décision</th><th className="pb-2">Origine</th><th className="pb-2">Raison</th></tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {[...notPolicy].reverse().map((r) => (
                <tr key={`${r.round}-${r.client}`}>
                  <td className="py-1.5">{r.round}</td><td>{r.client}</td><td>{DECISION_LABEL[r.decision]}</td>
                  <td><Badge tone={r.decision_source === "intégrité" ? "rose" : "amber"}>{SOURCE_LABEL[r.decision_source!] ?? r.decision_source}</Badge></td>
                  <td className="text-slate-600">{r.decision_reason}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </Card>
      )}
    </>
  );
}
