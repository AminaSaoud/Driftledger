import { useState } from "react";
import { Ban, PauseCircle, RotateCcw } from "lucide-react";
import { post } from "../../lib/api";
import { useApi } from "../../lib/data";
import type { AuditEntry, OrgAdmin, RunSummary } from "../../lib/types";
import { dateTime, shortHash } from "../../lib/format";
import { ReasonAction } from "../../components/pilot";
import { Badge, Card, ErrorBox, Loading, PageHeader } from "../../components/ui";

interface Data { run: RunSummary; organisations: OrgAdmin[]; chain_error: string | null; history: AuditEntry[] }

const STATUS = {
  active: { label: "Active", tone: "emerald" },
  suspended: { label: "Suspendue", tone: "amber" },
  revoked: { label: "Révoquée", tone: "rose" },
} as const;

const ACTION_LABEL: Record<string, string> = {
  "organisation.active": "réintégrée", "organisation.suspended": "suspendue", "organisation.revoked": "révoquée",
};

export default function CoordOrganisations() {
  const { data, error, loading, reload } = useApi<Data>("/coord/organisations");
  const [err, setErr] = useState<string | null>(null);
  if (error) return <ErrorBox message={error} />;
  if (loading || !data) return <Loading />;
  const setStatus = (org: number, status: string) => async (reason: string) => {
    setErr(null);
    try { await post(`/coord/organisations/${org}/status`, { status, reason }); reload(); }
    catch (e) { setErr((e as Error).message); }
  };

  return (
    <>
      <PageHeader title="Organisations" subtitle="Les membres du consortium, leur compte et leur statut." />
      {err && <div className="mb-4"><ErrorBox message={err} /></div>}
      <Card title="Participants">
        <table className="w-full text-sm">
          <thead className="text-left text-xs uppercase tracking-wide text-slate-500">
            <tr><th className="pb-2">Organisation</th><th className="pb-2">Adresse publique</th><th className="pb-2">Statut</th>
              <th className="pb-2">Inscription sur le contrat</th><th className="pb-2 text-right">Actions</th></tr>
          </thead>
          <tbody className="divide-y divide-slate-100">
            {data.organisations.map((o) => (
              <tr key={o.org}>
                <td className="py-3 font-medium text-ink">Org {o.org}</td>
                <td className="mono text-xs text-slate-600">{o.address}</td>
                <td>
                  <Badge tone={STATUS[o.status].tone}>{STATUS[o.status].label}</Badge>
                  {o.status_reason && o.status !== "active" && <div className="mt-1 text-xs text-slate-500">« {o.status_reason} » · {dateTime(o.status_since)}</div>}
                </td>
                <td className="text-xs text-slate-600">
                  {!data.run.blockchain ? <span className="text-slate-400">run sans blockchain</span>
                    : data.chain_error ? <span className="text-amber-700">chaîne injoignable</span>
                    : o.revoked_block ? <span className="text-rose-700">révoquée au bloc {o.revoked_block}</span>
                    : o.registered_block ? `inscrite au bloc ${o.registered_block}` : <span className="text-slate-400">non inscrite</span>}
                </td>
                <td>
                  <div className="flex flex-wrap justify-end gap-1">
                    {o.status !== "active" && <ReasonAction label="Réintégrer" icon={<RotateCcw size={13} />} confirmLabel="Réintégrer" onConfirm={setStatus(o.org, "active")} />}
                    {o.status === "active" && <ReasonAction label="Suspendre" tone="amber" icon={<PauseCircle size={13} />} confirmLabel="Suspendre" onConfirm={setStatus(o.org, "suspended")} />}
                    {o.status !== "revoked" && <ReasonAction label="Révoquer" tone="rose" icon={<Ban size={13} />} confirmLabel="Révoquer" onConfirm={setStatus(o.org, "revoked")} />}
                  </div>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
        <div className="mt-4 grid gap-2 text-xs text-slate-500 sm:grid-cols-2">
          <p><span className="font-medium text-amber-800">Suspendre</span> : l'organisation garde son accès au portail, mais ses mises à jour sont écartées de l'agrégation dans les runs pilotés.</p>
          <p><span className="font-medium text-rose-700">Révoquer</span> : en plus, elle ne peut plus se connecter, et son adresse est retirée du contrat du run en cours (ses signatures deviennent invalides).</p>
        </div>
      </Card>

      <Card title="Historique" className="mt-6">
        {data.history.length === 0 ? <p className="text-sm text-slate-500">Aucun changement de statut.</p> : (
          <ol className="space-y-2">
            {data.history.map((h) => (
              <li key={h.id} className="text-sm">
                <span className="text-xs text-slate-500">{dateTime(h.ts)} · <span className="mono">{shortHash(h.actor, 4)}</span></span>{" "}
                Org {h.target?.split(":")[1]} {ACTION_LABEL[h.action] ?? h.action}
                {h.reason && <span className="text-slate-500"> — « {h.reason} »</span>}
              </li>
            ))}
          </ol>
        )}
      </Card>
    </>
  );
}
