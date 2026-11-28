import { useState } from "react";
import { FlaskConical, ListChecks, ShieldCheck } from "lucide-react";
import { post } from "../../lib/api";
import { useApi, useRun } from "../../lib/data";
import type { Ledger, VerifyAll, VerifyResult } from "../../lib/types";
import { ChainBanner, VerifyResultView } from "../../components/chain";
import { Card, ErrorBox, Loading, PageHeader, Stat } from "../../components/ui";

const btn = "inline-flex items-center gap-1.5 rounded-lg px-4 py-2 text-sm font-medium disabled:opacity-50";

export default function AuditVerification() {
  const { current } = useRun();
  const ledger = useApi<Ledger>("/ledger");
  const [round, setRound] = useState<number | "">("");
  const [org, setOrg] = useState<string>("global");
  const [source, setSource] = useState("local");
  const [result, setResult] = useState<VerifyResult | null>(null);
  const [all, setAll] = useState<VerifyAll | null>(null);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);

  if (ledger.loading) return <Loading />;
  const rounds = ledger.data?.rounds ?? [];
  const orgs = [...new Set((ledger.data?.updates ?? []).map((u) => u.org))].filter((o) => o != null).sort();
  const r = round === "" ? rounds.at(-1)?.round ?? 1 : round;
  const q = `?run=${encodeURIComponent(current?.name ?? "")}`;
  const body = { round: r, org: org === "global" ? null : +org, source };

  const call = async (fn: () => Promise<void>) => {
    setBusy(true); setErr(null);
    try { await fn(); } catch (e) { setErr((e as Error).message); } finally { setBusy(false); }
  };

  return (
    <>
      <PageHeader title="Vérification" subtitle="Recalcul du hash d'un fichier de modèle et comparaison avec l'enregistrement sur la blockchain." />
      <ChainBanner />
      {ledger.data && (
        <div className="grid gap-6 lg:grid-cols-3">
          <Card title="Vérifier un modèle" className="lg:col-span-2">
            <div className="grid gap-3 sm:grid-cols-3">
              <label className="text-xs text-slate-500">Round
                <select value={r} onChange={(e) => setRound(+e.target.value)} className="mt-1 w-full rounded-lg border border-slate-200 px-2 py-2 text-sm text-ink">
                  {rounds.map((x) => <option key={x.round} value={x.round}>Round {x.round}</option>)}
                </select>
              </label>
              <label className="text-xs text-slate-500">Modèle
                <select value={org} onChange={(e) => setOrg(e.target.value)} className="mt-1 w-full rounded-lg border border-slate-200 px-2 py-2 text-sm text-ink">
                  <option value="global">Modèle global</option>
                  {orgs.map((o) => <option key={o} value={String(o)}>Modèle local de l'org {o}</option>)}
                </select>
              </label>
              <label className="text-xs text-slate-500">Source du fichier
                <select value={source} onChange={(e) => setSource(e.target.value)} className="mt-1 w-full rounded-lg border border-slate-200 px-2 py-2 text-sm text-ink">
                  <option value="local">Fichier du run (serveur)</option>
                  <option value="ipfs">IPFS (CID inscrit sur la chaîne)</option>
                </select>
              </label>
            </div>
            <div className="mt-4 flex flex-wrap gap-2">
              <button disabled={busy} onClick={() => call(async () => setResult(await post(`/verify${q}`, body)))}
                className={`${btn} bg-brand-600 text-white hover:bg-brand-700`}>
                <ShieldCheck size={15} /> Vérifier
              </button>
              <button disabled={busy} onClick={() => call(async () => setResult(await post(`/verify/tamper${q}`, body)))}
                className={`${btn} border border-rose-200 text-rose-700 hover:bg-rose-50`}>
                <FlaskConical size={15} /> Démonstration de falsification
              </button>
            </div>
            <p className="mt-3 text-xs text-slate-500">
              La démonstration modifie un seul poids d'une <strong>copie</strong> du fichier, du plus petit écart
              possible : le hash change complètement et le contrat répond « falsifié ». Le fichier d'origine n'est pas touché.
            </p>
            {err && <div className="mt-4"><ErrorBox message={err} /></div>}
            {result && <div className="mt-4"><VerifyResultView r={result} /></div>}
          </Card>

          <Card title="Vérifier tout le run">
            <p className="text-sm text-slate-600">
              Tous les modèles globaux et locaux enregistrés, comparés aux hashs du registre.
            </p>
            <button disabled={busy} onClick={() => call(async () => setAll(await post(`/verify/all${q}&source=${source}`)))}
              className={`${btn} mt-3 w-full justify-center bg-slate-800 text-white hover:bg-slate-900`}>
              <ListChecks size={15} /> {busy ? "Vérification…" : "Tout vérifier"}
            </button>
            {all && (
              <div className="mt-4 space-y-3">
                <Stat label="Modèles globaux" value={`${all.global_ok} / ${all.global_total}`} tone={all.global_ok === all.global_total ? "good" : "bad"} />
                <Stat label="Modèles locaux" value={`${all.local_ok} / ${all.local_total}`} tone={all.local_ok === all.local_total ? "good" : "bad"} />
                <Stat label="Signatures valides" value={`${all.signatures_ok} / ${all.signatures_total}`} tone={all.signatures_ok === all.signatures_total ? "good" : "warn"} />
                <p className="text-xs text-slate-500">Source : {all.source} · {all.duration_s} s</p>
                {all.failures.length > 0 && (
                  <ul className="space-y-1 text-xs text-rose-700">
                    {all.failures.slice(0, 10).map((f) => (
                      <li key={`${f.round}-${f.org}`}>Round {f.round}, {f.org == null ? "global" : `org ${f.org}`} : {f.verdict}{f.error ? ` (${f.error})` : ""}</li>
                    ))}
                  </ul>
                )}
              </div>
            )}
          </Card>
        </div>
      )}
    </>
  );
}
