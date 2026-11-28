import { Link } from "react-router-dom";
import { ArrowRight, Info, MessageSquareWarning } from "lucide-react";
import { useApi } from "../../lib/data";
import type { Alert, OrgMetrics, OrgStatus } from "../../lib/types";
import { DECISION_LABEL, pct } from "../../lib/format";
import { explainDecision } from "../../lib/explain";
import { ErrorChart } from "../../components/charts";
import { Card, ErrorBox, Hash, Loading, PageHeader, Stat, StatusBadge } from "../../components/ui";

export default function OrgDashboard() {
  const status = useApi<OrgStatus>("/org/status");
  const metrics = useApi<OrgMetrics>("/org/metrics");
  const alerts = useApi<{ alerts: Alert[] }>("/org/alerts");
  const activeAlert = alerts.data?.alerts.find((a) => a.status !== "resolue") ?? null;
  const alertLink = activeAlert ? `/org/alertes/${encodeURIComponent(activeAlert.id)}` : "/org/alertes";

  if (status.error) return <ErrorBox message={status.error} />;
  if (status.loading || !status.data) return <Loading />;
  const s = status.data;
  const last = s.last;
  const run = s.run;
  const inAlert = s.status !== "Normal" && s.status !== "En attente";

  return (
    <>
      <PageHeader
        title={`Organisation ${s.org}`}
        subtitle={<>Pseudonyme sur la chaîne : <Hash value={last?.client_id} n={8} /></>}
        right={<StatusBadge status={s.status} large />}
      />

      <div className="grid grid-cols-2 gap-4 lg:grid-cols-4">
        <Stat
          label="Round"
          value={`${run.rounds_done} / ${run.n_rounds ?? "?"}`}
          hint={run.live ? "Run en cours" : run.rounds_done >= (run.n_rounds ?? 0) ? "Run terminé" : "En pause"}
        />
        <Stat
          label="Précision sur mes patients"
          value={pct(last?.acc_before)}
          hint="Modèle global reçu, avant entraînement local"
          tone={inAlert ? "warn" : "default"}
        />
        <Stat
          label="Mon influence"
          value={pct(last?.influence)}
          hint={last?.agg_weight != null ? `Poids ${last.agg_weight} dans l'agrégation` : undefined}
          tone={last?.decision === "excluded" ? "bad" : last?.decision === "downweighted" ? "warn" : "default"}
        />
        <Stat
          label="Version du modèle"
          value={<Hash value={s.global?.global_model_hash} n={4} />}
          hint={`Round ${s.global?.round ?? "—"} · précision globale ${pct(s.global?.accuracy)}`}
        />
      </div>

      <div className="mt-6 grid gap-6 lg:grid-cols-3">
        <Card
          title="Erreur sur mes patients"
          className="lg:col-span-2"
          action={<Link to="/org/sante" className="inline-flex items-center gap-1 text-xs font-medium text-brand-700 hover:underline">Santé du modèle <ArrowRight size={12} /></Link>}
        >
          {metrics.data ? (
            <ErrorChart
              rows={metrics.data.rounds}
              window={run.reference_window ?? 3}
              tolerance={run.tolerance ?? 0.02}
              height={240}
            />
          ) : <Loading />}
        </Card>

        <Card title="Dernière décision du serveur">
          <div className="flex items-center gap-2">
            <span className="text-lg font-semibold text-ink">
              {last?.decision ? DECISION_LABEL[last.decision] : "—"}
            </span>
            {last && <span className="text-xs text-slate-500">round {last.round}</span>}
          </div>
          <p className="mt-2 text-sm leading-relaxed text-slate-600">
            {explainDecision(last, run.tolerance)}
          </p>
          {activeAlert ? (
            <div className="mt-5 flex flex-col gap-2">
              <Link
                to={alertLink}
                className="inline-flex items-center justify-center gap-2 rounded-lg bg-brand-600 px-3 py-2 text-sm font-medium text-white hover:bg-brand-700"
              >
                <MessageSquareWarning size={15} />
                {activeAlert.cause ? "Modifier la cause" : "Qualifier la cause"}
              </Link>
              <Link
                to={alertLink}
                className="inline-flex items-center justify-center gap-2 rounded-lg border border-slate-200 px-3 py-2 text-sm text-slate-700 hover:bg-slate-50"
              >
                Voir l'alerte du round {activeAlert.start_round}
              </Link>
            </div>
          ) : (
            <p className="mt-5 flex items-start gap-1.5 text-xs text-slate-400">
              <Info size={12} className="mt-0.5 shrink-0" />
              Aucune alerte active.{" "}
              <Link to="/org/alertes" className="text-brand-700 hover:underline">Historique des alertes</Link>
            </p>
          )}
        </Card>
      </div>
    </>
  );
}
