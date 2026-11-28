import { useApi } from "../../lib/data";
import type { CoordOverview } from "../../lib/types";
import { DECISION_LABEL, POLICY_LABEL, pct } from "../../lib/format";
import { GlobalChart } from "../../components/charts";
import { Badge, Card, Empty, ErrorBox, Hash, Loading, PageHeader, Stat, StatusBadge } from "../../components/ui";
import { CoordAlertsCard, CoordAuditCard } from "./AlertsCard";

export default function CoordOverview() {
  const { data, error, loading } = useApi<CoordOverview>("/coord/overview");
  if (error) return <ErrorBox message={error} />;
  if (loading || !data) return <Loading />;
  const { run, organisations, global } = data;
  const lastG = global.at(-1);
  const alerting = organisations.filter((o) => o.status !== "Normal").length;

  return (
    <>
      <PageHeader
        title="Vue d'ensemble du consortium"
        subtitle={<>Run <span className="mono">{run.name}</span></>}
        right={
          <div className="flex flex-wrap gap-2">
            <Badge tone="brand">Politique : {run.policy ? POLICY_LABEL[run.policy] ?? run.policy : "—"}</Badge>
            <Badge>Détecteur : {run.detection ?? "désactivé"}</Badge>
            <Badge tone={run.blockchain ? "emerald" : "slate"}>Blockchain {run.blockchain ? "active" : "inactive"}</Badge>
            <Badge tone={run.ipfs ? "emerald" : "slate"}>IPFS {run.ipfs ? "actif" : "inactif"}</Badge>
          </div>
        }
      />

      <div className="grid grid-cols-2 gap-4 lg:grid-cols-4">
        <Stat label="Round" value={`${run.rounds_done} / ${run.n_rounds ?? "?"}`}
          hint={run.live ? "En cours" : run.rounds_done >= (run.n_rounds ?? 0) ? "Terminé" : "En pause"} />
        <Stat label="Précision globale" value={pct(lastG?.accuracy)} hint={`F1 ${pct(lastG?.f1)}`} />
        <Stat label="Nouveau concept" value={pct(lastG?.acc_new)}
          hint={run.drift ? `Drift simulé à partir du round ${run.drift_round}` : "Pas de drift simulé"} />
        <Stat label="Organisations en alerte" value={`${alerting} / ${organisations.length}`}
          tone={alerting ? "warn" : "good"} />
      </div>

      <Card title="Modèle global" className="mt-6">
        <GlobalChart rows={global} markRound={run.drift ? run.drift_round : null} />
      </Card>

      <Card title="Organisations (pseudonymes)" className="mt-6">
        {organisations.length === 0 ? <Empty>Aucune organisation n'a encore répondu.</Empty> : (
          <div className="overflow-x-auto">
            <table className="w-full text-sm">
              <thead className="text-left text-xs uppercase tracking-wide text-slate-500">
                <tr>
                  <th className="pb-2">Organisation</th><th className="pb-2">Pseudonyme</th>
                  <th className="pb-2">Statut</th><th className="pb-2 text-right">Précision</th>
                  <th className="pb-2 text-right">Gravité</th><th className="pb-2 pl-6">Dernière décision</th>
                  <th className="pb-2 text-right">Influence</th><th className="pb-2 text-right">Alertes</th>
                  <th className="pb-2 text-right">Rounds écartés</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100 tabular-nums">
                {organisations.map((o) => (
                  <tr key={o.org}>
                    <td className="py-2 font-medium text-ink">Org {o.org}</td>
                    <td><Hash value={o.client_id} n={4} /></td>
                    <td><StatusBadge status={o.status} /></td>
                    <td className="text-right">{pct(o.last.acc_before)}</td>
                    <td className="text-right">{o.last.delta_e == null ? "—" : pct(o.last.delta_e)}</td>
                    <td className="pl-6">{o.last.decision ? DECISION_LABEL[o.last.decision] : "—"}</td>
                    <td className="text-right">{pct(o.last.influence)}</td>
                    <td className="text-right">{o.alerts}</td>
                    <td className="text-right">{o.rounds_excluded}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </Card>

      <div className="mt-6 grid gap-6 lg:grid-cols-3">
        <div className="lg:col-span-2"><CoordAlertsCard /></div>
        <CoordAuditCard />
      </div>
    </>
  );
}
