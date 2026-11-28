import { useState } from "react";
import { ArrowDownToLine, ArrowUpCircle, History, Rocket, ShieldCheck, Undo2 } from "lucide-react";
import { download, post } from "../../lib/api";
import { useApi, useRun } from "../../lib/data";
import { useAuth } from "../../lib/auth";
import type { Deployment, RunSummary, VerifyResult, VersionWithRelease } from "../../lib/types";
import { dateTime, pct } from "../../lib/format";
import { ChainBanner, VerifyResultView, useChainStatus } from "../../components/chain";
import { Badge, Card, Empty, ErrorBox, Hash, Loading, PageHeader, Stat } from "../../components/ui";

interface DeploymentState { run: RunSummary; current: Deployment | null; history: Deployment[] }

const btn = "inline-flex items-center gap-1 rounded-md px-2 py-1 text-xs font-medium disabled:opacity-40";

export default function OrgRegistry() {
  const { session } = useAuth();
  const { current: run } = useRun();
  const chain = useChainStatus();
  const models = useApi<{ run: RunSummary; versions: VersionWithRelease[] }>("/models");
  const dep = useApi<DeploymentState>("/org/deployment");
  const [result, setResult] = useState<VerifyResult | null>(null);
  const [busy, setBusy] = useState<string | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [localRound, setLocalRound] = useState<number | "">("");

  if (models.error) return <ErrorBox message={models.error} />;
  if (models.loading || !models.data) return <Loading />;
  const versions = models.data.versions.filter((v) => v.round > 0);
  // « Dernière version » = dernière version PUBLIÉE par le coordinateur s'il en a
  // publié, sinon le dernier round ; jamais une version retirée.
  const deployable = versions.filter((v) => v.release?.status !== "withdrawn");
  const published = deployable.filter((v) => v.release?.status === "published");
  const latest = (published.length ? published : deployable).at(-1);
  const deployed = dep.data?.current ?? null;
  const runQ = `?run=${encodeURIComponent(run?.name ?? "")}`;
  const onChain = !!chain?.available;

  const run_ = async (key: string, fn: () => Promise<void>) => {
    setBusy(key);
    setErr(null);
    try { await fn(); } catch (e) { setErr((e as Error).message); } finally { setBusy(null); }
  };
  const verify = (round: number, org: number | null = null, source = "local") =>
    run_(`v${round}${org}${source}`, async () => {
      setResult(await post<VerifyResult>(`/verify${runQ}`, { round, org, source }));
    });
  const deploy = (round: number) =>
    run_(`d${round}`, async () => {
      await post(`/org/deployment${runQ}`, { round });
      dep.reload();
    });
  const previous = deployed ? (published.length ? published : deployable).filter((v) => v.round < deployed.round).at(-1) : undefined;

  return (
    <>
      <PageHeader
        title="Registre des modèles"
        subtitle="Les versions du modèle global publiées par le consortium, et celle utilisée chez moi."
      />
      <ChainBanner />

      <div className="grid gap-4 lg:grid-cols-3">
        <Card title="Version déployée chez moi" className="lg:col-span-2">
          {deployed ? (
            <div className="flex flex-wrap items-center justify-between gap-4">
              <div>
                <div className="flex items-center gap-2 text-lg font-semibold text-ink">
                  Round {deployed.round}
                  {deployed.verified === true && <Badge tone="emerald">intégrité vérifiée</Badge>}
                  {deployed.verified == null && <Badge>non vérifiée (chaîne absente)</Badge>}
                  {latest && deployed.round < latest.round && <Badge tone="amber">nouvelle version disponible</Badge>}
                </div>
                <div className="mt-1 text-xs text-slate-500">
                  <Hash value={deployed.model_hash} n={8} /> · déployée le {dateTime(deployed.ts)}
                </div>
              </div>
              <div className="flex gap-2">
                <button disabled={!latest || latest.round === deployed.round || !!busy}
                  onClick={() => latest && deploy(latest.round)}
                  className={`${btn} bg-brand-600 px-3 py-2 text-sm text-white hover:bg-brand-700`}>
                  <ArrowUpCircle size={15} /> Passer à la dernière version
                </button>
                <button disabled={!previous || !!busy} onClick={() => previous && deploy(previous.round)}
                  className={`${btn} border border-slate-200 px-3 py-2 text-sm text-slate-700 hover:bg-slate-50`}>
                  <Undo2 size={15} /> Revenir à la précédente
                </button>
              </div>
            </div>
          ) : (
            <div className="flex flex-wrap items-center justify-between gap-4">
              <p className="text-sm text-slate-500">Aucune version déployée pour l'instant.</p>
              <button disabled={!latest || !!busy} onClick={() => latest && deploy(latest.round)}
                className={`${btn} bg-brand-600 px-3 py-2 text-sm text-white hover:bg-brand-700`}>
                <Rocket size={15} /> Déployer la dernière version (round {latest?.round})
              </button>
            </div>
          )}
          {onChain && <p className="mt-3 text-xs text-slate-400">
            Avant chaque déploiement, l'API recalcule le hash du fichier et le compare à la blockchain ;
            une version falsifiée est refusée.</p>}
        </Card>

        <Stat label="Versions publiées" value={versions.length}
          hint={latest ? `Dernière : round ${latest.round} · ${pct(latest.accuracy)}` : undefined} />
      </div>

      {err && <div className="mt-4"><ErrorBox message={err} /></div>}
      {result && <div className="mt-4"><VerifyResultView r={result} /></div>}

      <div className="mt-6 grid gap-6 lg:grid-cols-3">
        <Card title="Versions du modèle global" className="lg:col-span-2">
          {versions.length === 0 ? <Empty>Aucune version.</Empty> : (
            <div className="max-h-[520px] overflow-auto">
              <table className="w-full text-sm">
                <thead className="sticky top-0 bg-white text-left text-xs uppercase tracking-wide text-slate-500">
                  <tr>
                    <th className="pb-2">Round</th><th className="pb-2">Hash</th><th className="pb-2">CID</th>
                    <th className="pb-2 text-right">Précision</th><th className="pb-2 text-right">Retenus</th>
                    <th className="pb-2 text-right">Actions</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100 tabular-nums">
                  {[...versions].reverse().map((v) => (
                    <tr key={v.round} className={deployed?.round === v.round ? "bg-brand-50/50" : ""}>
                      <td className="py-2 font-medium text-ink">
                        {v.round}
                        {deployed?.round === v.round && <span className="ml-2"><Badge tone="brand">chez moi</Badge></span>}
                        {v.release?.status === "published" && <span className="ml-1"><Badge tone="emerald">publiée</Badge></span>}
                        {v.release?.status === "withdrawn" && <span className="ml-1" title={v.release.withdraw_reason ?? ""}><Badge tone="rose">retirée</Badge></span>}
                      </td>
                      <td><Hash value={v.global_model_hash} n={4} /></td>
                      <td><Hash value={v.global_model_cid || null} n={4} /></td>
                      <td className="text-right">{pct(v.accuracy)}</td>
                      <td className="text-right">{v.n_kept}</td>
                      <td className="whitespace-nowrap text-right">
                        <button title="Vérifier l'intégrité (fichier local)" disabled={!onChain || !!busy}
                          onClick={() => verify(v.round)} className={`${btn} text-brand-700 hover:bg-brand-50`}>
                          <ShieldCheck size={13} /> Vérifier
                        </button>
                        <button title="Vérifier via IPFS" disabled={!onChain || !v.global_model_cid || !!busy}
                          onClick={() => verify(v.round, null, "ipfs")} className={`${btn} text-brand-700 hover:bg-brand-50`}>
                          IPFS
                        </button>
                        <button title="Télécharger le fichier .npz" disabled={!!busy}
                          onClick={() => run_(`f${v.round}`, () => download(`/models/${v.round}/file${runQ}`, `modele_round_${v.round}.npz`))}
                          className={`${btn} text-slate-600 hover:bg-slate-100`}>
                          <ArrowDownToLine size={13} />
                        </button>
                        <button title="Déployer cette version" disabled={deployed?.round === v.round || v.release?.status === "withdrawn" || !!busy}
                          onClick={() => deploy(v.round)} className={`${btn} text-slate-600 hover:bg-slate-100`}>
                          <Rocket size={13} />
                        </button>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </Card>

        <div className="space-y-6">
          <Card title="Vérifier mes contributions">
            <p className="text-sm text-slate-600">
              Recalcule le hash du modèle que mon organisation a envoyé et le compare à l'enregistrement
              signé sur la chaîne.
            </p>
            <div className="mt-3 flex gap-2">
              <select value={localRound} onChange={(e) => setLocalRound(e.target.value ? +e.target.value : "")}
                className="flex-1 rounded-lg border border-slate-200 px-2 py-1.5 text-sm">
                <option value="">Round…</option>
                {versions.map((v) => <option key={v.round} value={v.round}>Round {v.round}</option>)}
              </select>
              <button disabled={!onChain || localRound === "" || !!busy}
                onClick={() => localRound !== "" && verify(localRound, session?.org ?? null, run?.ipfs ? "ipfs" : "local")}
                className={`${btn} bg-slate-800 px-3 py-1.5 text-sm text-white hover:bg-slate-900`}>
                Vérifier
              </button>
            </div>
          </Card>

          <Card title="Historique des déploiements">
            {!dep.data?.history.length ? <Empty>Aucun déploiement.</Empty> : (
              <ol className="space-y-2">
                {dep.data.history.slice(0, 8).map((d, i) => (
                  <li key={d.ts} className="flex items-center gap-2 text-sm">
                    <History size={13} className="text-slate-400" />
                    <span className="font-medium text-ink">Round {d.round}</span>
                    {i === 0 && <Badge tone="brand">actuelle</Badge>}
                    <span className="ml-auto text-xs text-slate-500">{dateTime(d.ts)}</span>
                  </li>
                ))}
              </ol>
            )}
          </Card>
        </div>
      </div>
    </>
  );
}
