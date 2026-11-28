import { useMemo, useState } from "react";
import { Download } from "lucide-react";
import { download } from "../../lib/api";
import { useApi, useRun } from "../../lib/data";
import type { Ledger } from "../../lib/types";
import { DECISION_LABEL, dateTime, pct } from "../../lib/format";
import { ChainBanner } from "../../components/chain";
import { Badge, Card, Empty, ErrorBox, Hash, Loading, PageHeader, Stat } from "../../components/ui";

const sel = "rounded-lg border border-slate-200 bg-white px-2 py-1.5 text-sm";

export default function AuditLedger() {
  const { current } = useRun();
  const { data, error, loading } = useApi<Ledger>("/ledger");
  const [round, setRound] = useState("");
  const [org, setOrg] = useState("");
  const [decision, setDecision] = useState("");
  const [onlyDrift, setOnlyDrift] = useState(false);
  const [err, setErr] = useState<string | null>(null);

  const rows = useMemo(() => (data?.updates ?? []).filter((u) =>
    (!round || u.round === +round) && (!org || String(u.org) === org) &&
    (!decision || u.decision === decision) && (!onlyDrift || u.drift_detected)), [data, round, org, decision, onlyDrift]);

  if (loading) return <Loading />;
  if (error || !data) return <><PageHeader title="Registre" /><ChainBanner />{error && <ErrorBox message={error} />}</>;

  const orgs = [...new Set(data.updates.map((u) => u.org))].filter((o) => o != null).sort();
  const exportCsv = () => download(`/reports/ledger.csv?run=${encodeURIComponent(current?.name ?? "")}`,
    `registre_${current?.name}.csv`).catch((e) => setErr(e.message));

  return (
    <>
      <PageHeader
        title="Registre"
        subtitle={<>Lu directement sur la blockchain · contrat <span className="mono">{data.contract}</span></>}
        right={<button onClick={exportCsv} className="inline-flex items-center gap-1.5 rounded-lg border border-slate-200 bg-white px-3 py-2 text-sm text-slate-700 shadow-sm hover:bg-slate-50">
          <Download size={14} /> Exporter en CSV</button>}
      />
      {err && <div className="mb-4"><ErrorBox message={err} /></div>}
      <div className="grid grid-cols-2 gap-4 lg:grid-cols-4">
        <Stat label="Enregistrements clients" value={data.updates.length} />
        <Stat label="Rounds clôturés" value={data.rounds.length} hint={`Dernier : ${data.last_committed_round}`} />
        <Stat label="Signatures valides" value={`${data.updates.filter((u) => u.signature_valid).length} / ${data.updates.length}`}
          tone={data.updates.every((u) => u.signature_valid) ? "good" : "warn"} />
        <Stat label="Organisations inscrites" value={data.registered.length} hint={`chainId ${data.chain_id}`} />
      </div>

      <Card className="mt-6" title="Enregistrements des organisations" action={
        <div className="flex flex-wrap items-center gap-2">
          <select value={round} onChange={(e) => setRound(e.target.value)} className={sel}>
            <option value="">Tous les rounds</option>
            {data.rounds.map((r) => <option key={r.round} value={r.round}>Round {r.round}</option>)}
          </select>
          <select value={org} onChange={(e) => setOrg(e.target.value)} className={sel}>
            <option value="">Toutes les organisations</option>
            {orgs.map((o) => <option key={o} value={String(o)}>Org {o}</option>)}
          </select>
          <select value={decision} onChange={(e) => setDecision(e.target.value)} className={sel}>
            <option value="">Toutes les décisions</option>
            {Object.entries(DECISION_LABEL).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
          </select>
          <label className="flex items-center gap-1.5 text-xs text-slate-600">
            <input type="checkbox" checked={onlyDrift} onChange={(e) => setOnlyDrift(e.target.checked)} /> drift signalé
          </label>
        </div>}>
        {rows.length === 0 ? <Empty>Aucun enregistrement pour ces filtres.</Empty> : (
          <div className="max-h-[560px] overflow-auto">
            <table className="w-full text-sm">
              <thead className="sticky top-0 bg-white text-left text-xs uppercase tracking-wide text-slate-500">
                <tr>
                  <th className="pb-2">Round</th><th className="pb-2">Pseudonyme</th><th className="pb-2">Hash</th>
                  <th className="pb-2 text-right">Précision</th><th className="pb-2 pl-4">Drift</th>
                  <th className="pb-2">Décision</th><th className="pb-2">Signature</th><th className="pb-2">CID</th>
                  <th className="pb-2">Bloc</th><th className="pb-2">Date</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100 tabular-nums">
                {rows.map((u) => (
                  <tr key={`${u.round}-${u.client_id}`}>
                    <td className="py-1.5">{u.round}</td>
                    <td><Hash value={u.client_id} n={4} /></td>
                    <td><Hash value={u.model_hash} n={4} /></td>
                    <td className="text-right">{pct(u.acc_before)}</td>
                    <td className="pl-4">{u.drift_detected ? <Badge tone="amber">oui</Badge> : <span className="text-slate-400">—</span>}</td>
                    <td>{DECISION_LABEL[u.decision] ?? u.decision}</td>
                    <td>{u.signature_valid ? <Badge tone="emerald">valide</Badge> : <Badge tone="rose">invalide</Badge>}</td>
                    <td><Hash value={u.ipfs_cid || null} n={4} /></td>
                    <td>{u.block}</td>
                    <td className="whitespace-nowrap text-xs text-slate-500">{dateTime(u.timestamp)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </Card>

      <Card className="mt-6" title="Modèles globaux publiés">
        <div className="max-h-80 overflow-auto">
          <table className="w-full text-sm">
            <thead className="sticky top-0 bg-white text-left text-xs uppercase tracking-wide text-slate-500">
              <tr><th className="pb-2">Round</th><th className="pb-2">Hash du modèle global</th><th className="pb-2">CID</th>
                <th className="pb-2 text-right">Clients retenus</th><th className="pb-2">Bloc</th><th className="pb-2">Transaction</th></tr>
            </thead>
            <tbody className="divide-y divide-slate-100 tabular-nums">
              {[...data.rounds].reverse().map((r) => (
                <tr key={r.round}>
                  <td className="py-1.5">{r.round}</td><td><Hash value={r.global_model_hash} n={6} /></td>
                  <td><Hash value={r.global_model_cid || null} n={4} /></td>
                  <td className="text-right">{r.n_kept} / {r.n_clients}</td><td>{r.block}</td>
                  <td><Hash value={r.tx_hash} n={4} /></td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </Card>
    </>
  );
}
