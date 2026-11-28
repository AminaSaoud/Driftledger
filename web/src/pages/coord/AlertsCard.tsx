import { useApi } from "../../lib/data";
import type { Alert, AuditEntry } from "../../lib/types";
import { AUDIT_ACTION_LABEL, SEVERITY_TONE, dateTime, pct } from "../../lib/format";
import { Badge, Card, Empty } from "../../components/ui";
import { AlertStatusBadge } from "../org/Alerts";

/** Alertes de toutes les organisations, avec la cause qu'elles ont qualifiée. */
export function CoordAlertsCard() {
  const { data } = useApi<{ alerts: Alert[] }>("/coord/alerts");
  const alerts = data?.alerts ?? [];
  return (
    <Card title="Alertes des organisations"
      action={<span className="text-xs text-slate-400">Les causes sont qualifiées par les organisations</span>}>
      {alerts.length === 0 ? <Empty>Aucune alerte sur ce run.</Empty> : (
        <div className="max-h-96 overflow-auto">
          <table className="w-full text-sm">
            <thead className="sticky top-0 bg-white text-left text-xs uppercase tracking-wide text-slate-500">
              <tr>
                <th className="pb-2">Organisation</th><th className="pb-2">Début</th>
                <th className="pb-2">Gravité</th><th className="pb-2">Statut</th>
                <th className="pb-2">Cause qualifiée</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100 tabular-nums">
              {alerts.map((a) => (
                <tr key={a.id}>
                  <td className="py-2 font-medium text-ink">Org {a.org}</td>
                  <td>Round {a.start_round}{a.end_round == null && <span className="ml-1 text-xs text-amber-700">en cours</span>}</td>
                  <td>
                    <Badge tone={SEVERITY_TONE[a.severity]}>{a.severity}</Badge>
                    {a.delta_e_max != null && <span className="ml-1.5 text-xs text-slate-500">+{pct(a.delta_e_max)}</span>}
                  </td>
                  <td><AlertStatusBadge a={a} /></td>
                  <td className="text-slate-600">
                    {a.cause_label ?? <span className="text-slate-400">non qualifiée</span>}
                    {a.cause_note && <div className="text-xs text-slate-500">« {a.cause_note} »</div>}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </Card>
  );
}

/** Dernières actions humaines du run (journal d'audit). */
export function CoordAuditCard() {
  const { data } = useApi<{ entries: AuditEntry[] }>("/coord/audit");
  const entries = data?.entries.slice(0, 12) ?? [];
  return (
    <Card title="Journal d'audit (actions humaines)">
      {entries.length === 0 ? <Empty>Aucune action enregistrée.</Empty> : (
        <ol className="space-y-2.5">
          {entries.map((e) => (
            <li key={e.id} className="text-sm">
              <div className="text-xs text-slate-500">{dateTime(e.ts)}</div>
              <div className="text-slate-700">
                <span className="font-medium">{e.org != null ? `Org ${e.org}` : e.role}</span>{" "}
                {AUDIT_ACTION_LABEL[e.action] ?? e.action}
                {e.target && <span className="text-slate-400"> · round {e.target.split(":").pop()}</span>}
              </div>
              {e.reason && <div className="text-xs text-slate-500">« {e.reason} »</div>}
            </li>
          ))}
        </ol>
      )}
    </Card>
  );
}
