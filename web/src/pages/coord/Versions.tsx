import { useState } from "react";
import { Megaphone, MessageSquarePlus, Undo } from "lucide-react";
import { post } from "../../lib/api";
import { useApi, useRun } from "../../lib/data";
import type { RunSummary, VersionWithRelease } from "../../lib/types";
import { dateTime, pct } from "../../lib/format";
import { ReasonAction } from "../../components/pilot";
import { Badge, Card, ErrorBox, Hash, Loading, PageHeader, Stat } from "../../components/ui";

export default function CoordVersions() {
  const { current } = useRun();
  const { data, error, loading, reload } = useApi<{ run: RunSummary; versions: VersionWithRelease[] }>("/models");
  const [err, setErr] = useState<string | null>(null);
  if (error) return <ErrorBox message={error} />;
  if (loading || !data) return <Loading />;
  const versions = data.versions.filter((v) => v.round > 0);
  const q = `?run=${encodeURIComponent(current?.name ?? "")}`;
  const act = (round: number, action: string, body: object) => async () => {
    setErr(null);
    try { await post(`/coord/versions/${round}/${action}${q}`, body); reload(); }
    catch (e) { setErr((e as Error).message); }
  };
  const published = versions.filter((v) => v.release.status === "published");
  const best = versions.reduce<VersionWithRelease | null>((b, v) => (!b || v.accuracy > b.accuracy ? v : b), null);

  return (
    <>
      <PageHeader title="Versions et publication"
        subtitle="Chaque round produit une version candidate ; le coordinateur publie celles que les organisations peuvent déployer." />
      {err && <div className="mb-4"><ErrorBox message={err} /></div>}
      <div className="grid grid-cols-2 gap-4 lg:grid-cols-4">
        <Stat label="Versions candidates" value={versions.length} />
        <Stat label="Publiées" value={published.length}
          hint={published.length ? `Dernière : round ${published.at(-1)!.round}` : "« Dernière version » = dernier round"} />
        <Stat label="Retirées" value={versions.filter((v) => v.release.status === "withdrawn").length} />
        <Stat label="Meilleure précision" value={pct(best?.accuracy)} hint={best ? `Round ${best.round}` : undefined} />
      </div>

      <Card title="Versions du modèle global" className="mt-6">
        <div className="max-h-[600px] overflow-auto">
          <table className="w-full text-sm">
            <thead className="sticky top-0 z-10 bg-white text-left text-xs uppercase tracking-wide text-slate-500">
              <tr><th className="pb-2">Round</th><th className="pb-2">Statut</th><th className="pb-2 text-right">Précision</th>
                <th className="pb-2 text-right">Nouv. concept</th><th className="pb-2 text-right">Retenus</th>
                <th className="pb-2 pl-4">Hash</th><th className="pb-2">Notes</th><th className="pb-2 text-right">Actions</th></tr>
            </thead>
            <tbody className="divide-y divide-slate-100 tabular-nums">
              {[...versions].reverse().map((v) => {
                const st = v.release.status;
                return (
                  <tr key={v.round} className={st === "withdrawn" ? "opacity-60" : ""}>
                    <td className="py-2 font-medium text-ink">{v.round}</td>
                    <td>
                      {st === "published" && <Badge tone="emerald">publiée</Badge>}
                      {st === "withdrawn" && <span title={v.release.withdraw_reason ?? ""}><Badge tone="rose">retirée</Badge></span>}
                      {!st && <Badge>candidate</Badge>}
                      {v.round_status === "annule" && <span className="ml-1"><Badge tone="amber">round annulé</Badge></span>}
                    </td>
                    <td className="text-right">{pct(v.accuracy)}</td>
                    <td className="text-right">{pct(v.acc_new)}</td>
                    <td className="text-right">{v.n_kept}</td>
                    <td className="pl-4"><Hash value={v.global_model_hash} n={4} /></td>
                    <td className="max-w-56 text-xs text-slate-600">
                      {v.release.withdraw_reason && <div className="text-rose-700">Retrait : {v.release.withdraw_reason}</div>}
                      {v.release.notes.map((n) => <div key={n.ts} title={dateTime(n.ts)}>• {n.text}</div>)}
                    </td>
                    <td className="py-1">
                      <div className="flex flex-wrap justify-end gap-1">
                        {st !== "published" && (
                          <ReasonAction label="Publier" tone="brand" optional icon={<Megaphone size={13} />}
                            placeholder="Note de version (facultatif)" confirmLabel="Publier"
                            onConfirm={(note) => act(v.round, "publish", { note })()} />
                        )}
                        {st !== "withdrawn" && (
                          <ReasonAction label="Retirer" tone="rose" icon={<Undo size={13} />} confirmLabel="Retirer"
                            onConfirm={(reason) => act(v.round, "withdraw", { reason })()} />
                        )}
                        <ReasonAction label="" icon={<MessageSquarePlus size={13} />} placeholder="Annotation"
                          confirmLabel="Ajouter" onConfirm={(note) => act(v.round, "annotate", { note })()} />
                      </div>
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
        <p className="mt-3 text-xs text-slate-500">
          Une version retirée ne peut plus être déployée par les organisations. Les publications sont tracées dans le
          journal d'audit du portail ; le hash de chaque version, lui, est déjà sur la blockchain.
        </p>
      </Card>
    </>
  );
}
