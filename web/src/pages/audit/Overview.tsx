import { useApi } from "../../lib/data";
import type { ModelVersion, RunSummary } from "../../lib/types";
import { pct } from "../../lib/format";
import { GlobalChart } from "../../components/charts";
import { Badge, Card, Empty, ErrorBox, Hash, Loading, PageHeader, Stat } from "../../components/ui";

export default function AuditOverview() {
  const { data, error, loading } = useApi<{ run: RunSummary; versions: ModelVersion[] }>("/models");
  if (error) return <ErrorBox message={error} />;
  if (loading || !data) return <Loading />;
  const { run, versions } = data;
  const last = versions.at(-1);

  return (
    <>
      <PageHeader
        title="Audit du modèle global"
        subtitle="Lecture seule : versions publiées du modèle et leurs performances."
        right={run.contract
          ? <Badge tone="emerald">Contrat <span className="mono">{run.contract.slice(0, 10)}…</span></Badge>
          : <Badge>Run sans blockchain</Badge>}
      />
      <div className="grid grid-cols-2 gap-4 lg:grid-cols-3">
        <Stat label="Versions publiées" value={versions.filter((v) => v.round > 0).length} />
        <Stat label="Dernière précision" value={pct(last?.accuracy)} hint={`Round ${last?.round ?? "—"}`} />
        <Stat label="Stockage IPFS" value={run.ipfs ? "Actif" : "Inactif"} />
      </div>

      <Card title="Performances du modèle global" className="mt-6">
        <GlobalChart rows={versions} />
      </Card>

      <Card title="Versions du modèle" className="mt-6"
        action={<a href="/audit/verification" className="text-xs font-medium text-brand-700 hover:underline">Vérifier sur la chaîne →</a>}>
        {versions.length === 0 ? <Empty>Aucune version.</Empty> : (
          <div className="max-h-[480px] overflow-auto">
            <table className="w-full text-sm">
              <thead className="sticky top-0 bg-white text-left text-xs uppercase tracking-wide text-slate-500">
                <tr>
                  <th className="pb-2">Round</th><th className="pb-2">Hash du modèle</th>
                  <th className="pb-2">CID IPFS</th><th className="pb-2 text-right">Précision</th>
                  <th className="pb-2 text-right">F1</th><th className="pb-2 text-right">Clients retenus</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100 tabular-nums">
                {[...versions].reverse().map((v) => (
                  <tr key={v.round}>
                    <td className="py-1.5">{v.round === 0 ? "0 (initial)" : v.round}</td>
                    <td><Hash value={v.global_model_hash} /></td>
                    <td><Hash value={v.global_model_cid || null} /></td>
                    <td className="text-right">{pct(v.accuracy)}</td>
                    <td className="text-right">{pct(v.f1)}</td>
                    <td className="text-right">{v.round === 0 ? "—" : v.n_kept}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </Card>
    </>
  );
}
