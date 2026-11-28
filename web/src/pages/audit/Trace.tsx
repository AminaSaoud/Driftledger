import { useEffect, useState } from "react";
import { ArrowRight, Search } from "lucide-react";
import { api } from "../../lib/api";
import { useApi, useRun } from "../../lib/data";
import type { Ledger, Trace } from "../../lib/types";
import { DECISION_LABEL, dateTime, pct } from "../../lib/format";
import { ChainBanner } from "../../components/chain";
import { Badge, Card, ErrorBox, Hash, Loading, PageHeader } from "../../components/ui";

export default function AuditTrace() {
  const { current } = useRun();
  const ledger = useApi<Ledger>("/ledger");
  const [mode, setMode] = useState<"round" | "date">("round");
  const [round, setRound] = useState<number | "">("");
  const [date, setDate] = useState("");
  const [trace, setTrace] = useState<Trace | null>(null);
  const [err, setErr] = useState<string | null>(null);

  const rounds = ledger.data?.rounds ?? [];
  useEffect(() => {
    if (rounds.length && round === "") setRound(rounds.at(-1)!.round);
  }, [rounds, round]);

  const search = async () => {
    setErr(null);
    let target = round;
    if (mode === "date") {
      // Dernier round clôturé AVANT la date : la version en service à ce moment-là.
      const t = new Date(date).getTime() / 1000;
      const hit = [...rounds].reverse().find((r) => r.timestamp <= t);
      if (!hit) { setErr("Aucun round n'était clôturé à cette date."); setTrace(null); return; }
      target = hit.round;
    }
    if (target === "") return;
    try {
      setTrace(await api<Trace>(`/trace?round=${target}&run=${encodeURIComponent(current?.name ?? "")}`));
    } catch (e) { setErr((e as Error).message); }
  };

  if (ledger.loading) return <Loading />;

  return (
    <>
      <PageHeader title="Traçabilité" subtitle="Quelle version du modèle au round X, quels clients, quelles décisions ?" />
      <ChainBanner />
      {ledger.data && (
        <Card>
          <div className="flex flex-wrap items-end gap-3">
            <div className="flex rounded-lg border border-slate-200 p-0.5 text-sm">
              {(["round", "date"] as const).map((m) => (
                <button key={m} onClick={() => setMode(m)}
                  className={`rounded-md px-3 py-1.5 ${mode === m ? "bg-slate-100 font-medium text-ink" : "text-slate-500"}`}>
                  Par {m}
                </button>
              ))}
            </div>
            {mode === "round" ? (
              <select value={round} onChange={(e) => setRound(+e.target.value)}
                className="rounded-lg border border-slate-200 px-2.5 py-2 text-sm">
                {rounds.map((r) => <option key={r.round} value={r.round}>Round {r.round}</option>)}
              </select>
            ) : (
              <input type="datetime-local" value={date} onChange={(e) => setDate(e.target.value)}
                className="rounded-lg border border-slate-200 px-2.5 py-2 text-sm" />
            )}
            <button onClick={search} disabled={mode === "date" && !date}
              className="inline-flex items-center gap-1.5 rounded-lg bg-brand-600 px-4 py-2 text-sm font-medium text-white hover:bg-brand-700 disabled:opacity-50">
              <Search size={14} /> Rechercher
            </button>
            {rounds.length > 0 && <span className="text-xs text-slate-400">
              Rounds du {dateTime(rounds[0].timestamp)} au {dateTime(rounds.at(-1)!.timestamp)}</span>}
          </div>
        </Card>
      )}
      {err && <div className="mt-4"><ErrorBox message={err} /></div>}

      {trace && (
        <>
          <div className="mt-6 grid items-stretch gap-4 lg:grid-cols-[1fr_auto_1fr]">
            <Card title="Modèle reçu par les organisations">
              {trace.received_model_hash
                ? <div className="mono break-all text-xs">{trace.received_model_hash}</div>
                : <p className="text-sm text-slate-500">Modèle initial (round 0, non publié sur la chaîne).</p>}
              <p className="mt-2 text-xs text-slate-500">Version globale publiée au round {trace.round - 1}.</p>
            </Card>
            <div className="hidden items-center text-slate-300 lg:flex"><ArrowRight size={28} /></div>
            <Card title={`Modèle publié au round ${trace.round}`}>
              <dl className="grid grid-cols-[auto_1fr] gap-x-3 gap-y-1 text-xs">
                <dt className="text-slate-500">Hash</dt><dd className="mono break-all">{trace.commit.global_model_hash}</dd>
                <dt className="text-slate-500">CID IPFS</dt><dd className="mono break-all">{trace.commit.global_model_cid || "—"}</dd>
                <dt className="text-slate-500">Bloc</dt><dd>{trace.commit.block} · {dateTime(trace.commit.timestamp)}</dd>
                <dt className="text-slate-500">Transaction</dt><dd className="mono break-all">{trace.commit.tx_hash}</dd>
                <dt className="text-slate-500">Agrégation</dt><dd>{trace.commit.n_kept} client(s) retenu(s) sur {trace.commit.n_clients}</dd>
              </dl>
            </Card>
          </div>

          <Card title="Organisations et décisions de ce round" className="mt-6">
            <table className="w-full text-sm">
              <thead className="text-left text-xs uppercase tracking-wide text-slate-500">
                <tr><th className="pb-2">Org</th><th className="pb-2">Pseudonyme</th><th className="pb-2">Hash envoyé</th>
                  <th className="pb-2 text-right">Précision</th><th className="pb-2 pl-4">Drift</th>
                  <th className="pb-2">Décision</th><th className="pb-2">Signature</th></tr>
              </thead>
              <tbody className="divide-y divide-slate-100 tabular-nums">
                {trace.clients.map((c) => (
                  <tr key={c.client_id}>
                    <td className="py-2 font-medium text-ink">{c.org ?? "?"}</td>
                    <td><Hash value={c.client_id} n={4} /></td>
                    <td><Hash value={c.model_hash} n={6} /></td>
                    <td className="text-right">{pct(c.acc_before)}</td>
                    <td className="pl-4">{c.drift_detected ? <Badge tone="amber">signalé</Badge> : "—"}</td>
                    <td>{DECISION_LABEL[c.decision]}</td>
                    <td>{c.signature_valid ? <Badge tone="emerald">valide</Badge> : <Badge tone="rose">invalide</Badge>}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </Card>
        </>
      )}
    </>
  );
}
