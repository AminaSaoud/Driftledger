import { useState } from "react";
import { Download, FileCheck2, Printer } from "lucide-react";
import { download, post } from "../../lib/api";
import { useApi, useRun } from "../../lib/data";
import { useAuth } from "../../lib/auth";
import type { Ledger, Overhead, RunSummary, VerifyAll } from "../../lib/types";
import { DECISION_LABEL, POLICY_LABEL, dateTime, pct } from "../../lib/format";
import { ChainBanner } from "../../components/chain";
import { Card, ErrorBox, Loading, PageHeader } from "../../components/ui";

function Row({ k, v }: { k: string; v: React.ReactNode }) {
  return <div className="flex justify-between gap-4 border-b border-slate-100 py-1.5 text-sm"><span className="text-slate-500">{k}</span><span className="text-right text-ink">{v}</span></div>;
}

export default function AuditReports() {
  const { current } = useRun();
  const { session } = useAuth();
  const ledger = useApi<Ledger>("/ledger");
  const overhead = useApi<{ run: RunSummary } & Overhead>("/overhead");
  const [check, setCheck] = useState<VerifyAll | null>(null);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);

  if (ledger.loading) return <Loading />;
  const q = `?run=${encodeURIComponent(current?.name ?? "")}`;
  const L = ledger.data;
  const o = overhead.data;
  const decisions = (L?.updates ?? []).reduce<Record<string, number>>((acc, u) => {
    acc[u.decision] = (acc[u.decision] ?? 0) + 1; return acc;
  }, {});

  const verify = async () => {
    setBusy(true); setErr(null);
    try { setCheck(await post<VerifyAll>(`/verify/all${q}&source=ipfs`)); }
    catch (e) { setErr((e as Error).message); } finally { setBusy(false); }
  };

  return (
    <>
      <div className="print:hidden">
        <PageHeader title="Rapports" subtitle="Rapport d'audit complet du run, à exporter en PDF (impression) ou en CSV."
          right={<div className="flex gap-2">
            <button disabled={!L || busy} onClick={verify} className="inline-flex items-center gap-1.5 rounded-lg border border-slate-200 bg-white px-3 py-2 text-sm text-slate-700 shadow-sm hover:bg-slate-50 disabled:opacity-50">
              <FileCheck2 size={14} /> {busy ? "Vérification…" : "Inclure une vérification complète"}</button>
            <button disabled={!L} onClick={() => download(`/reports/ledger.csv${q}`, `registre_${current?.name}.csv`).catch((e) => setErr(e.message))}
              className="inline-flex items-center gap-1.5 rounded-lg border border-slate-200 bg-white px-3 py-2 text-sm text-slate-700 shadow-sm hover:bg-slate-50 disabled:opacity-50">
              <Download size={14} /> CSV</button>
            <button onClick={() => window.print()} className="inline-flex items-center gap-1.5 rounded-lg bg-brand-600 px-3 py-2 text-sm font-medium text-white hover:bg-brand-700">
              <Printer size={14} /> PDF</button>
          </div>} />
        <ChainBanner />
        {err && <div className="mb-4"><ErrorBox message={err} /></div>}
      </div>

      {L && (
        <article className="space-y-6 print:space-y-4">
          <header className="hidden print:block">
            <h1 className="text-xl font-semibold">Rapport d'audit DriftLedger</h1>
          </header>
          <Card title="Identification">
            <Row k="Run" v={<span className="mono">{current?.name}</span>} />
            <Row k="Contrat" v={<span className="mono">{L.contract}</span>} />
            <Row k="Réseau" v={`Hyperledger Besu privé (QBFT), chainId ${L.chain_id}`} />
            <Row k="Serveur FL (signataire des transactions)" v={<span className="mono">{L.server}</span>} />
            <Row k="Période" v={L.rounds.length ? `${dateTime(L.rounds[0].timestamp)} → ${dateTime(L.rounds.at(-1)!.timestamp)}` : "—"} />
            <Row k="Rapport généré le" v={`${new Date().toLocaleString("fr-FR")} par ${session?.address}`} />
          </Card>
          <Card title="Contenu du registre">
            <Row k="Rounds clôturés" v={L.rounds.length} />
            <Row k="Enregistrements d'organisations" v={L.updates.length} />
            <Row k="Organisations inscrites" v={L.registered.length} />
            <Row k="Signatures valides" v={`${L.updates.filter((u) => u.signature_valid).length} / ${L.updates.length}`} />
            <Row k="Drifts signalés" v={L.updates.filter((u) => u.drift_detected).length} />
            <Row k="Décisions" v={Object.entries(decisions).map(([d, n]) => `${DECISION_LABEL[d] ?? d} : ${n}`).join(" · ")} />
            <Row k="Politique de réaction" v={current?.policy ? POLICY_LABEL[current.policy] ?? current.policy : "—"} />
          </Card>
          <Card title="Intégrité des modèles">
            {check ? (<>
              <Row k="Modèles globaux intègres" v={`${check.global_ok} / ${check.global_total}`} />
              <Row k="Modèles locaux intègres" v={`${check.local_ok} / ${check.local_total}`} />
              <Row k="Source des fichiers" v={check.source === "ipfs" ? "IPFS (CID inscrits sur la chaîne)" : "fichiers du run"} />
              <Row k="Écarts" v={check.failures.length ? check.failures.map((f) => `r${f.round}/${f.org ?? "g"}`).join(", ") : "aucun"} />
            </>) : <p className="text-sm text-slate-500">Cliquez sur « Inclure une vérification complète » pour l'ajouter au rapport.</p>}
          </Card>
          {o?.available && (
            <Card title="Coût de la traçabilité">
              <Row k="Mode d'écriture" v={o.mode} />
              <Row k="Gas par round (moyenne)" v={o.gas_per_round ? Math.round(o.gas_per_round).toLocaleString("fr-FR") : "—"} />
              <Row k="Transactions" v={o.total_txs} />
              <Row k="Temps blockchain par round" v={o.chain_s_per_round != null ? `${(o.chain_s_per_round * 1000).toFixed(0)} ms` : "—"} />
              <Row k="Part du temps de round" v={`${pct(o.chain_share)} blockchain${o.ipfs_share != null ? ` · ${pct(o.ipfs_share)} IPFS` : ""}`} />
            </Card>
          )}
        </article>
      )}
    </>
  );
}
