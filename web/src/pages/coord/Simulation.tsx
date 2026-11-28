import { useCallback, useEffect, useState } from "react";
import { useNavigate } from "react-router-dom";
import { ArrowRight, Rocket, Square } from "lucide-react";
import { api, post } from "../../lib/api";
import { useRun } from "../../lib/data";
import type { SimulationStatus } from "../../lib/types";
import { dateTime } from "../../lib/format";
import { Badge, Card, ErrorBox, Loading, PageHeader } from "../../components/ui";

const input = "mt-1 w-full rounded-lg border border-slate-200 px-2.5 py-1.5 text-sm";

export default function CoordSimulation() {
  const { setRun } = useRun();
  const navigate = useNavigate();
  const [sim, setSim] = useState<SimulationStatus | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [form, setForm] = useState({
    scenario: "E", seed: 0, n_rounds: 15, mode: "auto", quorum: 1,
    blockchain: false, blockchain_mode: "batch", ipfs: false,
  });

  const refresh = useCallback(() => {
    api<SimulationStatus>("/coord/simulation").then(setSim).catch((e) => setErr(e.message));
  }, []);
  useEffect(() => {
    refresh();
    const t = setInterval(refresh, 2000);          // suivi du processus et du journal
    return () => clearInterval(t);
  }, [refresh]);

  if (!sim) return err ? <ErrorBox message={err} /> : <Loading />;
  const s = sim.status;
  const call = async (fn: () => Promise<unknown>) => {
    setBusy(true); setErr(null);
    try { await fn(); refresh(); } catch (e) { setErr((e as Error).message); } finally { setBusy(false); }
  };
  const follow = () => { if (s.run) { setRun(s.run); navigate("/coord/rounds"); } };

  return (
    <>
      <PageHeader title="Centre de simulation" subtitle="Lancer un scénario d'expérience et le piloter en direct depuis le portail." />
      {err && <div className="mb-4"><ErrorBox message={err} /></div>}
      <div className="grid gap-6 lg:grid-cols-3">
        <Card title="Nouveau run" className="lg:col-span-2">
          <div className="grid gap-2 sm:grid-cols-5">
            {sim.scenarios.map((sc) => (
              <button key={sc.id} onClick={() => setForm({ ...form, scenario: sc.id })}
                className={`rounded-xl border p-3 text-left ${form.scenario === sc.id ? "border-brand-500 bg-brand-50 ring-1 ring-brand-500" : "border-slate-200 hover:bg-slate-50"}`}>
                <div className="text-lg font-semibold text-ink">{sc.id}</div>
                <div className="text-xs text-slate-500">{sc.label}</div>
              </button>
            ))}
          </div>
          <div className="mt-4 grid gap-3 sm:grid-cols-4">
            <label className="text-xs text-slate-500">Seed<input type="number" min={0} value={form.seed} onChange={(e) => setForm({ ...form, seed: +e.target.value })} className={input} /></label>
            <label className="text-xs text-slate-500">Rounds<input type="number" min={1} max={200} value={form.n_rounds} onChange={(e) => setForm({ ...form, n_rounds: +e.target.value })} className={input} /></label>
            <label className="text-xs text-slate-500">Mode
              <select value={form.mode} onChange={(e) => setForm({ ...form, mode: e.target.value })} className={input}>
                <option value="auto">Automatique</option><option value="manuel">Manuel (round par round)</option>
              </select></label>
            <label className="text-xs text-slate-500">Quorum<input type="number" min={1} max={4} value={form.quorum} onChange={(e) => setForm({ ...form, quorum: +e.target.value })} className={input} /></label>
          </div>
          <div className="mt-4 flex flex-wrap items-center gap-5 text-sm">
            <label className="flex items-center gap-2"><input type="checkbox" checked={form.blockchain} onChange={(e) => setForm({ ...form, blockchain: e.target.checked })} /> Blockchain (Besu)</label>
            {form.blockchain && (
              <select value={form.blockchain_mode} onChange={(e) => setForm({ ...form, blockchain_mode: e.target.value })} className="rounded-lg border border-slate-200 px-2 py-1 text-sm">
                <option value="batch">1 transaction par round</option><option value="per_client">1 transaction par organisation</option>
              </select>
            )}
            <label className="flex items-center gap-2"><input type="checkbox" checked={form.ipfs} onChange={(e) => setForm({ ...form, ipfs: e.target.checked })} /> IPFS</label>
          </div>
          <button disabled={busy || s.running} onClick={() => call(() => post("/coord/simulation/start", form))}
            className="mt-5 inline-flex items-center gap-2 rounded-lg bg-brand-600 px-4 py-2 text-sm font-medium text-white hover:bg-brand-700 disabled:opacity-40">
            <Rocket size={15} /> Lancer le scénario {form.scenario}
          </button>
          {s.running && <span className="ml-3 text-xs text-slate-500">Un run est déjà en cours.</span>}
          <p className="mt-3 text-xs text-slate-500">
            Les suspensions et révocations d'organisations en vigueur s'appliquent dès le premier round. Le démarrage
            (Ray) prend environ 30 secondes.
          </p>
        </Card>

        <Card title="Run lancé depuis le portail">
          {!s.name ? <p className="text-sm text-slate-500">Aucun run lancé depuis le démarrage de l'API.</p> : (
            <>
              <div className="flex items-center gap-2">
                <span className="mono text-sm text-ink">{s.name}</span>
                {s.running ? <Badge tone="emerald">en cours</Badge>
                  : <Badge tone={s.exit_code === 0 ? "slate" : "rose"}>terminé ({s.exit_code})</Badge>}
              </div>
              <div className="mt-1 text-xs text-slate-500">Scénario {s.scenario} · lancé le {dateTime(s.started_at)}</div>
              <div className="mt-4 flex flex-wrap gap-2">
                <button disabled={!s.run} onClick={follow}
                  className="inline-flex items-center gap-1.5 rounded-lg bg-slate-800 px-3 py-1.5 text-sm font-medium text-white hover:bg-slate-900 disabled:opacity-40">
                  Suivre et piloter <ArrowRight size={14} />
                </button>
                {s.running && (
                  <button disabled={busy} onClick={() => call(() => post("/coord/simulation/stop"))}
                    className="inline-flex items-center gap-1.5 rounded-lg border border-rose-200 px-3 py-1.5 text-sm text-rose-700 hover:bg-rose-50">
                    <Square size={13} /> Arrêter
                  </button>
                )}
              </div>
              {!s.run && s.running && <p className="mt-2 text-xs text-slate-500">En attente du premier round…</p>}
              {s.log_tail && s.log_tail.length > 0 && (
                <pre className="mono mt-4 max-h-72 overflow-auto rounded-lg bg-slate-900 p-3 text-[11px] leading-relaxed text-slate-100">
                  {s.log_tail.join("\n")}
                </pre>
              )}
            </>
          )}
        </Card>
      </div>
    </>
  );
}
