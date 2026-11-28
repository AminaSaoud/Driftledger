import { useMemo, useState } from "react";
import { Link } from "react-router-dom";
import { ChevronRight, MessageSquare } from "lucide-react";
import { useApi } from "../../lib/data";
import type { Alert, RunSummary } from "../../lib/types";
import { DECISION_LABEL, SEVERITY_TONE, pct } from "../../lib/format";
import { Badge, Card, Empty, ErrorBox, Loading, PageHeader, Stat } from "../../components/ui";

export const STATUS_TONE: Record<string, "amber" | "sky" | "brand" | "emerald"> = {
  ouverte: "amber", prise_en_compte: "sky", qualifiee: "brand", resolue: "emerald",
};

export function AlertStatusBadge({ a }: { a: Alert }) {
  return (
    <Badge tone={STATUS_TONE[a.status]}>
      {a.status_label}{a.resolution === "automatique" ? " (auto)" : ""}
    </Badge>
  );
}

type Filter = "actives" | "toutes";

export default function OrgAlerts() {
  const { data, error, loading } = useApi<{ run: RunSummary; alerts: Alert[] }>("/org/alerts");
  const [filter, setFilter] = useState<Filter>("actives");

  const shown = useMemo(
    () => (data?.alerts ?? []).filter((a) => filter === "toutes" || a.status !== "resolue"),
    [data, filter],
  );

  if (error) return <ErrorBox message={error} />;
  if (loading || !data) return <Loading />;
  const all = data.alerts;
  const active = all.filter((a) => a.status !== "resolue");
  const toQualify = active.filter((a) => !a.cause);

  return (
    <>
      <PageHeader
        title="Alertes"
        subtitle="Une alerte s'ouvre quand le détecteur de mon organisation signale un drift. Elle se résout seule quand l'erreur revient au niveau normal."
      />
      <div className="grid grid-cols-2 gap-4 lg:grid-cols-4">
        <Stat label="Alertes actives" value={active.length} tone={active.length ? "warn" : "good"} />
        <Stat label="À qualifier" value={toQualify.length} tone={toQualify.length ? "warn" : "default"}
          hint="Cause non renseignée" />
        <Stat label="Résolues" value={all.length - active.length} />
        <Stat label="Total sur le run" value={all.length} />
      </div>

      <Card
        className="mt-6"
        title="Liste des alertes"
        action={
          <div className="flex rounded-lg border border-slate-200 p-0.5 text-xs">
            {(["actives", "toutes"] as Filter[]).map((f) => (
              <button key={f} onClick={() => setFilter(f)}
                className={`rounded-md px-2.5 py-1 capitalize ${filter === f ? "bg-slate-100 font-medium text-ink" : "text-slate-500"}`}>
                {f}
              </button>
            ))}
          </div>
        }
      >
        {shown.length === 0 ? (
          <Empty>{filter === "actives" ? "Aucune alerte active." : "Aucune alerte sur ce run."}</Empty>
        ) : (
          <table className="w-full text-sm">
            <thead className="text-left text-xs uppercase tracking-wide text-slate-500">
              <tr>
                <th className="pb-2">Début</th><th className="pb-2">Durée</th>
                <th className="pb-2">Gravité</th><th className="pb-2 text-right">Erreur actuelle</th>
                <th className="pb-2 pl-6">Décision</th><th className="pb-2">Cause</th>
                <th className="pb-2">Statut</th><th />
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100 tabular-nums">
              {shown.map((a) => (
                <tr key={a.id} className="group">
                  <td className="py-2.5 font-medium text-ink">Round {a.start_round}</td>
                  <td>{a.end_round != null ? `${a.duration} round(s)` : `${a.duration} round(s), en cours`}</td>
                  <td>
                    <Badge tone={SEVERITY_TONE[a.severity]}>{a.severity}</Badge>
                    {a.delta_e_max != null && <span className="ml-1.5 text-xs text-slate-500">+{pct(a.delta_e_max)}</span>}
                  </td>
                  <td className="text-right">{pct(a.error_now)}</td>
                  <td className="pl-6">{a.decision_now ? DECISION_LABEL[a.decision_now] : "—"}</td>
                  <td className="max-w-48 truncate text-slate-600">
                    {a.cause_label ?? <span className="text-slate-400">non qualifiée</span>}
                    {a.comments > 0 && (
                      <span className="ml-2 inline-flex items-center gap-0.5 text-xs text-slate-400">
                        <MessageSquare size={11} />{a.comments}
                      </span>
                    )}
                  </td>
                  <td><AlertStatusBadge a={a} /></td>
                  <td className="text-right">
                    <Link to={`/org/alertes/${encodeURIComponent(a.id)}`}
                      className="inline-flex items-center gap-0.5 text-xs font-medium text-brand-700 hover:underline">
                      Détail <ChevronRight size={12} />
                    </Link>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </Card>
    </>
  );
}
