import { Bar, CartesianGrid, ComposedChart, Legend, Line, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { CircleCheck, CircleX, Database, Server } from "lucide-react";
import { useApi } from "../../lib/data";
import type { Infrastructure as Infra } from "../../lib/types";
import { pct } from "../../lib/format";
import { Card, Empty, ErrorBox, Loading, PageHeader, Stat } from "../../components/ui";

const AXIS = { fontSize: 12, fill: "#64748b" };

function Up({ ok }: { ok: boolean }) {
  return ok ? <CircleCheck size={16} className="text-emerald-600" /> : <CircleX size={16} className="text-rose-600" />;
}

export default function CoordInfrastructure() {
  const { data, error, loading } = useApi<Infra>("/coord/infrastructure");
  if (error) return <ErrorBox message={error} />;
  if (loading || !data) return <Loading />;
  const o = data.overhead;
  const rounds = (o.rounds ?? []).filter((r) => r.round > 1).map((r) => ({
    round: r.round, fl: r.fl_s, chain: r.chain_s, ipfs: r.ipfs_s ?? 0, gas: r.gas,
  }));
  const maxBlock = Math.max(...data.nodes.map((n) => n.block ?? 0));

  return (
    <>
      <PageHeader title="Infrastructure" subtitle="État du réseau Besu, d'IPFS et de l'API, et coût de la traçabilité pour le run affiché." />

      <div className="grid gap-4 lg:grid-cols-3">
        <Card title={<span className="inline-flex items-center gap-1.5"><Server size={15} />Validateurs Besu (QBFT)</span>} className="lg:col-span-2">
          <table className="w-full text-sm">
            <thead className="text-left text-xs uppercase tracking-wide text-slate-500">
              <tr><th className="pb-2">Nœud</th><th className="pb-2">État</th><th className="pb-2 text-right">Bloc</th>
                <th className="pb-2 text-right">Pairs</th><th className="pb-2 text-right">Latence RPC</th></tr>
            </thead>
            <tbody className="divide-y divide-slate-100 tabular-nums">
              {data.nodes.map((n, i) => (
                <tr key={n.url}>
                  <td className="py-2"><span className="font-medium text-ink">node{i + 1}</span> <span className="mono text-xs text-slate-500">{n.url}</span></td>
                  <td><span className="inline-flex items-center gap-1"><Up ok={n.ok} />{n.ok ? "en ligne" : `hors ligne (${n.error})`}</span></td>
                  <td className="text-right">{n.block ?? "—"}{n.ok && n.block! < maxBlock - 2 && <span className="ml-1 text-xs text-amber-700">en retard</span>}</td>
                  <td className="text-right">{n.peers ?? "—"}</td>
                  <td className="text-right">{n.latency_ms != null ? `${n.latency_ms} ms` : "—"}</td>
                </tr>
              ))}
            </tbody>
          </table>
          <p className="mt-3 text-xs text-slate-500">
            QBFT tolère une panne sur 4 validateurs : il faut au moins 3 nœuds en ligne pour produire des blocs.
            {" "}{data.nodes.filter((n) => n.ok).length} / {data.nodes.length} en ligne.
          </p>
        </Card>
        <div className="space-y-4">
          <Card title={<span className="inline-flex items-center gap-1.5"><Database size={15} />IPFS (Kubo)</span>}>
            <div className="flex items-center gap-1.5 text-sm"><Up ok={data.ipfs.ok} />{data.ipfs.ok ? "en ligne" : `hors ligne (${data.ipfs.error})`}</div>
            {data.ipfs.ok && <div className="mt-2 space-y-0.5 text-xs text-slate-500">
              <div>{data.ipfs.objects} objets · {((data.ipfs.size_bytes ?? 0) / 1e6).toFixed(1)} Mo</div>
              <div className="mono truncate" title={data.ipfs.peer_id}>{data.ipfs.peer_id}</div>
            </div>}
          </Card>
          <Card title="API du portail">
            <div className="flex items-center gap-1.5 text-sm"><Up ok={data.api.ok} />en ligne</div>
          </Card>
        </div>
      </div>

      {!o.available ? (
        <Card className="mt-6" title="Coût de la traçabilité"><Empty>Ce run n'a pas été enregistré sur la blockchain.</Empty></Card>
      ) : (
        <>
          <div className="mt-6 grid grid-cols-2 gap-4 lg:grid-cols-4">
            <Stat label="Gas par round" value={o.gas_per_round ? Math.round(o.gas_per_round).toLocaleString("fr-FR") : "—"}
              hint={`mode ${o.mode} · ${o.txs_per_round?.toFixed(0)} tx/round`} />
            <Stat label="Temps blockchain / round" value={o.chain_s_per_round != null ? `${(o.chain_s_per_round * 1000).toFixed(0)} ms` : "—"}
              hint={`${pct(o.chain_share)} du temps de round`} />
            <Stat label="Temps IPFS / round" value={o.ipfs_s_per_round != null ? `${(o.ipfs_s_per_round * 1000).toFixed(0)} ms` : "—"}
              hint={o.ipfs_share != null ? `${pct(o.ipfs_share)} du temps de round` : "IPFS désactivé"} />
            <Stat label="Temps FL / round" value={o.fl_s_per_round != null ? `${(o.fl_s_per_round * 1000).toFixed(0)} ms` : "—"}
              hint={`Déploiement du contrat : ${o.deploy_gas?.toLocaleString("fr-FR")} gas`} />
          </div>
          <Card className="mt-6" title="Répartition du temps par round (hors round 1 : démarrage de Ray)">
            <ResponsiveContainer width="100%" height={280}>
              <ComposedChart data={rounds} margin={{ top: 8, right: 16, bottom: 0, left: -4 }}>
                <CartesianGrid stroke="#f1f5f9" />
                <XAxis dataKey="round" tick={AXIS} tickLine={false} />
                <YAxis yAxisId="s" tick={AXIS} tickLine={false} axisLine={false} tickFormatter={(v) => `${v.toFixed(1)} s`} />
                <YAxis yAxisId="gas" orientation="right" tick={AXIS} tickLine={false} axisLine={false} tickFormatter={(v) => `${Math.round(v / 1000)}k`} />
                <Tooltip formatter={(v, n) => (n === "Gas" ? Number(v).toLocaleString("fr-FR") : `${Number(v).toFixed(3)} s`)} labelFormatter={(l) => `Round ${l}`} />
                <Legend wrapperStyle={{ fontSize: 12 }} />
                <Bar yAxisId="s" dataKey="fl" stackId="t" name="Apprentissage fédéré" fill="#94a3b8" isAnimationActive={false} />
                <Bar yAxisId="s" dataKey="chain" stackId="t" name="Blockchain" fill="#0e8573" isAnimationActive={false} />
                <Bar yAxisId="s" dataKey="ipfs" stackId="t" name="IPFS" fill="#6366f1" isAnimationActive={false} />
                <Line yAxisId="gas" dataKey="gas" name="Gas" stroke="#d97706" dot={false} strokeWidth={2} isAnimationActive={false} />
              </ComposedChart>
            </ResponsiveContainer>
          </Card>
        </>
      )}
    </>
  );
}
