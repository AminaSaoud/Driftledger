import { useState } from "react";
import { Ban, Hand, Play, PlayCircle, Zap } from "lucide-react";
import { post } from "../../lib/api";
import { useApi, useRun } from "../../lib/data";
import type { RoundStatus, RoundsData } from "../../lib/types";
import { DECISION_LABEL, dateTime, pct } from "../../lib/format";
import { PilotBanner, ROUND_STATE_LABEL, ReasonAction } from "../../components/pilot";
import { Badge, Card, Empty, ErrorBox, Loading, PageHeader, Stat } from "../../components/ui";

const FLOW: RoundStatus[] = ["planifie", "collecte", "agregation", "publication", "termine"];
const TONE = { termine: "emerald", annule: "rose", planifie: "amber", collecte: "sky", agregation: "sky", publication: "brand" } as const;

function Stepper({ state }: { state?: RoundStatus }) {
  const idx = state === "annule" ? -1 : FLOW.indexOf(state ?? "planifie");
  return (
    <ol className="flex flex-wrap items-center gap-1">
      {FLOW.map((s, i) => (
        <li key={s} className="flex items-center gap-1">
          <span className={`rounded-full px-3 py-1 text-xs font-medium ${
            i < idx ? "bg-emerald-50 text-emerald-700" : i === idx ? "bg-brand-600 text-white" : "bg-slate-100 text-slate-400"}`}>
            {ROUND_STATE_LABEL[s]}
          </span>
          {i < FLOW.length - 1 && <span className="text-slate-300">→</span>}
        </li>
      ))}
      {state === "annule" && <span className="ml-2 rounded-full bg-rose-600 px-3 py-1 text-xs font-medium text-white">Annulé</span>}
    </ol>
  );
}

export default function CoordRounds() {
  const { current } = useRun();
  const { data, error, loading, reload } = useApi<RoundsData>("/coord/rounds");
  const [quorum, setQuorum] = useState<number | "">("");
  const [err, setErr] = useState<string | null>(null);
  if (error) return <ErrorBox message={error} />;
  if (loading || !data) return <Loading />;
  const { run, state, control } = data;
  const q = `?run=${encodeURIComponent(current?.name ?? "")}`;
  const act = async (path: string, body: unknown) => {
    setErr(null);
    try { await post(`/coord/rounds/${path}${q}`, body); reload(); } catch (e) { setErr((e as Error).message); }
  };
  const manual = control.mode === "manuel";
  const waiting = manual && state.state === "planifie";
  const cancelled = data.rounds.filter((r) => r.status === "annule").length;

  return (
    <>
      <PageHeader title="Rounds" subtitle={<>Cycle de vie des rounds du run <span className="mono">{run.name}</span></>} />
      <PilotBanner info={data} run={run} />
      {err && <div className="mb-4"><ErrorBox message={err} /></div>}

      <div className="grid gap-6 lg:grid-cols-3">
        <Card title={`Round en cours : ${state.round ?? run.rounds_done} / ${run.n_rounds ?? "?"}`} className="lg:col-span-2">
          <Stepper state={state.state} />
          {waiting && <p className="mt-3 text-sm text-amber-800">Le round {state.round} attend votre ouverture.</p>}
          {state.updated_at && <p className="mt-3 text-xs text-slate-500">Dernière transition : {dateTime(state.updated_at)}</p>}
          {data.controllable && (
            <div className="mt-5 flex flex-wrap items-center gap-2 border-t border-slate-100 pt-4">
              {manual ? (
                <>
                  <button onClick={() => act("open", { count: 1 })}
                    className="inline-flex items-center gap-1.5 rounded-lg bg-brand-600 px-3 py-1.5 text-sm font-medium text-white hover:bg-brand-700">
                    <Play size={14} /> Ouvrir le round suivant
                  </button>
                  <button onClick={() => act("open", { count: 5 })}
                    className="inline-flex items-center gap-1.5 rounded-lg border border-slate-200 px-3 py-1.5 text-sm text-slate-700 hover:bg-slate-50">
                    <PlayCircle size={14} /> Ouvrir 5 rounds
                  </button>
                  <button onClick={() => act("mode", { mode: "auto" })}
                    className="inline-flex items-center gap-1.5 rounded-lg border border-slate-200 px-3 py-1.5 text-sm text-slate-700 hover:bg-slate-50">
                    <Zap size={14} /> Passer en automatique
                  </button>
                </>
              ) : (
                <button onClick={() => act("mode", { mode: "manuel" })}
                  className="inline-flex items-center gap-1.5 rounded-lg border border-slate-200 px-3 py-1.5 text-sm text-slate-700 hover:bg-slate-50">
                  <Hand size={14} /> Passer en manuel
                </button>
              )}
              <span className="mx-1 h-6 w-px bg-slate-200" />
              <ReasonAction label="Arrêter le run" tone="rose" icon={<Ban size={14} />}
                confirmLabel="Arrêter" onConfirm={(reason) => act("stop", { reason })} />
            </div>
          )}
        </Card>

        <div className="space-y-4">
          <Stat label="Mode" value={manual ? "Manuel" : "Automatique"}
            hint={manual ? `Ouverts jusqu'au round ${control.open_until ?? "—"}` : "Les rounds s'enchaînent seuls"} />
          <Card title="Quorum">
            <p className="text-sm text-slate-600">
              Minimum de participants retenus : <span className="font-semibold text-ink">{control.quorum ?? 1}</span>.
              En dessous, le round est annulé et le modèle global ne change pas.
            </p>
            {data.controllable && (
              <div className="mt-3 flex gap-2">
                <input type="number" min={1} max={run.n_clients ?? 4} value={quorum}
                  onChange={(e) => setQuorum(e.target.value ? +e.target.value : "")}
                  placeholder={String(control.quorum ?? 1)}
                  className="w-20 rounded-lg border border-slate-200 px-2 py-1.5 text-sm" />
                <button disabled={quorum === ""} onClick={() => act("quorum", { quorum })}
                  className="rounded-lg border border-slate-200 px-3 py-1.5 text-sm text-slate-700 hover:bg-slate-50 disabled:opacity-40">
                  Appliquer
                </button>
              </div>
            )}
          </Card>
        </div>
      </div>

      <Card title="Historique des rounds" className="mt-6"
        action={<span className="text-xs text-slate-500">{data.rounds.length} round(s) · {cancelled} annulé(s)</span>}>
        {data.rounds.length === 0 ? <Empty>Aucun round terminé.</Empty> : (
          <div className="max-h-[520px] overflow-auto">
            <table className="w-full text-sm">
              <thead className="sticky top-0 bg-white text-left text-xs uppercase tracking-wide text-slate-500">
                <tr><th className="pb-2">Round</th><th className="pb-2">État</th><th className="pb-2">Réponses</th>
                  <th className="pb-2">Décisions</th><th className="pb-2 text-right">Précision</th>
                  <th className="pb-2 text-right">Durée</th><th className="pb-2 pl-4">Motif</th></tr>
              </thead>
              <tbody className="divide-y divide-slate-100 tabular-nums">
                {[...data.rounds].reverse().map((r) => {
                  const t = r.transitions;
                  const dur = t.length > 1 ? t.at(-1)!.ts - t[0].ts : null;
                  return (
                    <tr key={r.round}>
                      <td className="py-2 font-medium text-ink">{r.round}</td>
                      <td><Badge tone={TONE[r.status] ?? "slate"}>{ROUND_STATE_LABEL[r.status] ?? r.status}</Badge></td>
                      <td>{r.responses ? `${r.responses.length} / ${run.n_clients}` : "—"}</td>
                      <td className="text-xs text-slate-600">
                        {Object.entries(r.decisions).map(([d, n]) => `${DECISION_LABEL[d] ?? d} ${n}`).join(" · ") || "—"}
                      </td>
                      <td className="text-right">{pct(r.accuracy)}</td>
                      <td className="text-right">{dur != null ? `${dur.toFixed(1)} s` : "—"}</td>
                      <td className="pl-4 text-xs text-slate-500">{r.reason || "—"}</td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}
        <p className="mt-3 text-xs text-slate-400">
          En simulation, toutes les organisations répondent en moins d'une seconde : pas de date limite à
          gérer. La clôture anticipée et l'échéance deviendront utiles avec les agents distants (phase 5).
        </p>
      </Card>
    </>
  );
}
