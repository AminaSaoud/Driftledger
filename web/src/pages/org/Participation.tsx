import { Fragment, useState } from "react";
import { ChevronDown, ChevronRight, ExternalLink } from "lucide-react";
import { useApi } from "../../lib/data";
import type { Contribution, RunSummary } from "../../lib/types";
import { DECISION_LABEL, pct } from "../../lib/format";
import { explainDecision } from "../../lib/explain";
import { Badge, Card, Empty, ErrorBox, Hash, Loading, PageHeader, Stat } from "../../components/ui";

interface Data { run: RunSummary; org: number; rounds: Contribution[]; ipfs_gateway: string }

const DECISION_TONE = { kept: "emerald", downweighted: "sky", excluded: "rose" } as const;

function Sig({ v }: { v: number | null | undefined }) {
  if (v == null) return <span className="text-xs text-slate-400">—</span>;
  return v ? <Badge tone="emerald">valide</Badge> : <Badge tone="rose">invalide</Badge>;
}

export default function OrgParticipation() {
  const { data, error, loading } = useApi<Data>("/org/contributions");
  const [open, setOpen] = useState<number | null>(null);

  if (error) return <ErrorBox message={error} />;
  if (loading || !data) return <Loading />;
  const rows = [...data.rounds].reverse();
  if (!rows.length) return <Empty>Aucune participation pour l'instant.</Empty>;

  const count = (d: string) => data.rounds.filter((r) => (r.decision ?? "kept") === d).length;
  const avgInfluence = data.rounds.reduce((s, r) => s + (r.influence ?? 0), 0) / data.rounds.length;
  const signed = data.rounds.filter((r) => r.signature_valid != null);

  return (
    <>
      <PageHeader
        title="Ma participation"
        subtitle="Ce que le serveur a fait de chaque mise à jour de mon organisation, et où la retrouver sur la chaîne et sur IPFS."
      />
      <div className="grid grid-cols-2 gap-4 lg:grid-cols-4">
        <Stat label="Rounds" value={data.rounds.length}
          hint={`${count("kept")} gardé(s) · ${count("downweighted")} pondéré(s) · ${count("excluded")} écarté(s)`} />
        <Stat label="Influence moyenne" value={pct(avgInfluence)} hint={`Part égale : ${pct(1 / (data.run.n_clients ?? 1))}`} />
        <Stat label="Signatures valides" value={signed.length ? `${signed.filter((r) => r.signature_valid).length} / ${signed.length}` : "—"}
          hint={signed.length ? "Vérifiées par le serveur et le contrat" : "Signatures désactivées sur ce run"} />
        <Stat label="Enregistrée sur la chaîne" value={data.run.blockchain ? "Oui" : "Non"}
          hint={data.run.contract ? <span className="mono">{data.run.contract.slice(0, 12)}…</span> : "Run sans blockchain"} />
      </div>

      <Card title="Détail par round" className="mt-6">
        <div className="overflow-x-auto">
          <table className="w-full text-sm">
            <thead className="text-left text-xs uppercase tracking-wide text-slate-500">
              <tr>
                <th className="pb-2" /><th className="pb-2">Round</th><th className="pb-2">Décision</th>
                <th className="pb-2 text-right">Influence</th><th className="pb-2 text-right">Gravité</th>
                <th className="pb-2 pl-6">Hash du modèle</th><th className="pb-2">Signature</th>
                <th className="pb-2">Transaction</th><th className="pb-2">IPFS</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100 tabular-nums">
              {rows.map((r) => {
                const d = r.decision ?? "kept";
                const isOpen = open === r.round;
                return (
                  <Fragment key={r.round}>
                    <tr className="cursor-pointer hover:bg-slate-50" onClick={() => setOpen(isOpen ? null : r.round)}>
                      <td className="py-2 text-slate-400">{isOpen ? <ChevronDown size={14} /> : <ChevronRight size={14} />}</td>
                      <td className="font-medium text-ink">{r.round}</td>
                      <td><Badge tone={DECISION_TONE[d]}>{DECISION_LABEL[d]}</Badge></td>
                      <td className="text-right">{pct(r.influence)}</td>
                      <td className="text-right">{r.delta_e == null ? "—" : pct(r.delta_e)}</td>
                      <td className="pl-6"><Hash value={r.model_hash} n={4} /></td>
                      <td><Sig v={r.signature_valid} /></td>
                      <td>
                        {r.tx_hash ? (
                          <span className="text-xs text-slate-600">bloc {r.block} · <Hash value={r.tx_hash} n={4} /></span>
                        ) : <span className="text-xs text-slate-400">—</span>}
                      </td>
                      <td>
                        {r.ipfs_cid ? (
                          <a href={`${data.ipfs_gateway}/ipfs/${r.ipfs_cid}`} target="_blank" rel="noreferrer"
                            onClick={(e) => e.stopPropagation()}
                            className="inline-flex items-center gap-1 text-xs font-medium text-brand-700 hover:underline">
                            fichier <ExternalLink size={11} />
                          </a>
                        ) : <span className="text-xs text-slate-400">—</span>}
                      </td>
                    </tr>
                    {isOpen && (
                      <tr className="bg-slate-50/60">
                        <td />
                        <td colSpan={8} className="py-3 pr-4 text-sm leading-relaxed text-slate-600">
                          {explainDecision(r, data.run.tolerance)}
                          <div className="mt-2 grid grid-cols-2 gap-x-6 gap-y-1 text-xs text-slate-500 lg:grid-cols-4">
                            <span>Précision reçue : {pct(r.acc_before)}</span>
                            <span>Après entraînement : {pct(r.acc_after)}</span>
                            <span>Exemples utilisés : {r.n_examples ?? "—"}</span>
                            <span>Poids d'agrégation : {r.agg_weight ?? "—"}</span>
                            <span className="col-span-2 lg:col-span-4 mono break-all">hash : {r.model_hash ?? "—"}</span>
                            {r.tx_hash && <span className="col-span-2 lg:col-span-4 mono break-all">transaction : {r.tx_hash}</span>}
                            {r.ipfs_cid && <span className="col-span-2 lg:col-span-4 mono break-all">CID : {r.ipfs_cid}</span>}
                          </div>
                        </td>
                      </tr>
                    )}
                  </Fragment>
                );
              })}
            </tbody>
          </table>
        </div>
      </Card>
    </>
  );
}
