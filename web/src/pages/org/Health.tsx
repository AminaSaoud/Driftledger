import { useMemo, useState } from "react";
import { useApi } from "../../lib/data";
import type { OrgMetrics } from "../../lib/types";
import { DECISION_LABEL, pct } from "../../lib/format";
import { BeforeAfterChart, ErrorChart, GlobalChart } from "../../components/charts";
import { Badge, Card, Empty, ErrorBox, Loading, PageHeader, Stat } from "../../components/ui";

export default function OrgHealth() {
  const { data, error, loading } = useApi<OrgMetrics>("/org/metrics");
  const max = data?.rounds.at(-1)?.round ?? 1;
  const [range, setRange] = useState<[number, number] | null>(null);
  const [from, to] = range ?? [1, max];

  const rows = useMemo(
    () => (data?.rounds ?? []).filter((r) => r.round >= from && r.round <= to),
    [data, from, to],
  );
  const global = useMemo(
    () => (data?.global ?? []).filter((r) => r.round >= from && r.round <= to),
    [data, from, to],
  );

  if (error) return <ErrorBox message={error} />;
  if (loading || !data) return <Loading />;
  if (!data.rounds.length) return <Empty>Aucun round pour l'instant.</Empty>;

  const run = data.run;
  const last = data.rounds.at(-1)!;
  const alerts = data.rounds.filter((r) => r.drift_detected);
  const flagged = data.rounds.filter((r) => r.flagged);
  const lastG = data.global.at(-1);

  return (
    <>
      <PageHeader
        title="Santé du modèle"
        subtitle="Comment le modèle global se comporte sur les patients de mon organisation."
        right={
          <div className="flex items-center gap-2 rounded-lg border border-slate-200 bg-white px-3 py-2 text-sm shadow-sm">
            <span className="text-slate-500">Période : rounds</span>
            <input type="number" min={1} max={to} value={from}
              onChange={(e) => setRange([Math.max(1, +e.target.value), to])}
              className="w-14 rounded border border-slate-200 px-1.5 py-0.5 text-center tabular-nums" />
            <span className="text-slate-400">→</span>
            <input type="number" min={from} max={max} value={to}
              onChange={(e) => setRange([from, Math.min(max, +e.target.value)])}
              className="w-14 rounded border border-slate-200 px-1.5 py-0.5 text-center tabular-nums" />
            {range && <button onClick={() => setRange(null)} className="text-xs text-brand-700 hover:underline">tout</button>}
          </div>
        }
      />

      <div className="grid grid-cols-2 gap-4 lg:grid-cols-4">
        <Stat label="Erreur actuelle" value={pct(1 - last.acc_before)}
          tone={last.flagged ? "warn" : "default"} hint={`Round ${last.round}`} />
        <Stat label="Niveau normal (référence)" value={pct(last.e_ref)}
          hint={last.e_ref == null ? "Défini au déclenchement d'une alerte" : "Figé au début de l'alerte"} />
        <Stat label="Gravité (delta_e)" value={last.delta_e == null ? "—" : pct(last.delta_e)}
          tone={last.delta_e != null && last.delta_e > (run.tolerance ?? 0.02) ? "warn" : "default"}
          hint={`Tolérance de retour : ${pct(run.tolerance ?? 0.02)}`} />
        <Stat label="Alertes" value={alerts.length}
          hint={`${flagged.length} round(s) sous alerte`} tone={alerts.length ? "warn" : "default"} />
      </div>

      <Card title="Erreur sur mes patients et niveau normal" className="mt-6">
        <ErrorChart rows={rows} window={run.reference_window ?? 3} tolerance={run.tolerance ?? 0.02} />
        <p className="mt-2 text-xs text-slate-500">
          La bande verte est le niveau d'erreur habituel (référence + tolérance). Un triangle
          orange marque un round où le détecteur ({run.detection ?? "aucun"}) a signalé un drift.
        </p>
      </Card>

      <div className="mt-6 grid gap-6 lg:grid-cols-2">
        <Card title="Modèle global reçu vs après mon entraînement">
          <BeforeAfterChart rows={rows} />
          <p className="mt-2 text-xs text-slate-500">
            L'écart montre ce que mes données locales apportent au modèle à chaque round.
          </p>
        </Card>
        <Card title="Modèle global (test commun du consortium)"
          action={lastG && <span className="text-xs text-slate-500">dernier : {pct(lastG.accuracy)}{lastG.acc_new != null && ` · nouveau concept ${pct(lastG.acc_new)}`}</span>}>
          <GlobalChart rows={global} />
        </Card>
      </div>

      {flagged.length > 0 && (
        <Card title="Rounds sous alerte" className="mt-6">
          <div className="overflow-x-auto">
            <table className="w-full text-sm">
              <thead className="text-left text-xs uppercase tracking-wide text-slate-500">
                <tr>
                  <th className="pb-2">Round</th><th className="pb-2">Erreur</th>
                  <th className="pb-2">Référence</th><th className="pb-2">Gravité</th>
                  <th className="pb-2">Décision</th><th className="pb-2">Influence</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100 tabular-nums">
                {flagged.filter((r) => r.round >= from && r.round <= to).map((r) => (
                  <tr key={r.round}>
                    <td className="py-1.5">{r.round}{r.drift_detected ? <Badge tone="amber">alerte</Badge> : null}</td>
                    <td>{pct(1 - r.acc_before)}</td><td>{pct(r.e_ref)}</td><td>{pct(r.delta_e)}</td>
                    <td>{r.decision ? DECISION_LABEL[r.decision] : "—"}</td><td>{pct(r.influence)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </Card>
      )}
    </>
  );
}
