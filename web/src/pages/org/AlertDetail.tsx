import { useEffect, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { ArrowLeft, Check, CheckCheck, Info, Tag } from "lucide-react";
import { api, post } from "../../lib/api";
import { useApi, useRun } from "../../lib/data";
import type { Alert, AlertDetail as Detail } from "../../lib/types";
import { AUDIT_ACTION_LABEL, DECISION_LABEL, SEVERITY_TONE, dateTime, pct, shortHash } from "../../lib/format";
import { ErrorChart } from "../../components/charts";
import { Badge, Card, ErrorBox, Loading, PageHeader, Stat } from "../../components/ui";
import { AlertStatusBadge } from "./Alerts";

interface Cause { value: string; label: string }

const btn = "inline-flex items-center justify-center gap-1.5 rounded-lg px-3 py-2 text-sm font-medium disabled:opacity-50";

export default function AlertDetail() {
  const { id = "" } = useParams();
  const { current } = useRun();
  const { data, error, loading, reload } = useApi<Detail>(`/org/alerts/${encodeURIComponent(id)}`);
  const [causes, setCauses] = useState<Cause[]>([]);
  const [cause, setCause] = useState("");
  const [note, setNote] = useState("");
  const [comment, setComment] = useState("");
  const [resolveNote, setResolveNote] = useState("");
  const [busy, setBusy] = useState(false);
  const [actionError, setActionError] = useState<string | null>(null);

  useEffect(() => {
    api<Cause[]>("/alerts/causes").then(setCauses).catch(() => setCauses([]));
  }, []);
  useEffect(() => {
    if (data?.alert) {
      setCause(data.alert.cause ?? "");
      setNote(data.alert.cause_note ?? "");
    }
  }, [data?.alert]);

  if (error) return <ErrorBox message={error} />;
  if (loading || !data) return <Loading />;
  const a = data.alert;
  const run = data.run;
  const resolved = a.status === "resolue";

  const act = async (path: string, body: unknown, after?: () => void) => {
    setBusy(true);
    setActionError(null);
    try {
      await post<Alert>(`/org/alerts/${encodeURIComponent(a.id)}/${path}?run=${encodeURIComponent(current?.name ?? "")}`, body);
      after?.();
      reload();
    } catch (e) {
      setActionError((e as Error).message);
    } finally {
      setBusy(false);
    }
  };

  // Fil chronologique : actions humaines (journal d'audit) + commentaires.
  const timeline = [
    ...data.history.map((h) => ({
      ts: h.ts, who: h.actor, kind: "action" as const,
      text: AUDIT_ACTION_LABEL[h.action] ?? h.action,
      extra: h.action === "alerte.qualification"
        ? causes.find((c) => c.value === (h.details as { cause?: string } | null)?.cause)?.label
        : undefined,
      reason: h.action === "alerte.commentaire" ? null : h.reason,
    })),
    ...data.comments.map((c) => ({ ts: c.ts, who: c.author, kind: "comment" as const, text: c.text, extra: undefined, reason: null })),
  ].sort((x, y) => y.ts - x.ts).filter((e) => !(e.kind === "action" && e.text === AUDIT_ACTION_LABEL["alerte.commentaire"]));

  return (
    <>
      <Link to="/org/alertes" className="mb-3 inline-flex items-center gap-1 text-xs font-medium text-slate-500 hover:text-ink">
        <ArrowLeft size={12} /> Toutes les alertes
      </Link>
      <PageHeader
        title={`Alerte du round ${a.start_round}`}
        subtitle={a.end_round != null
          ? `Du round ${a.start_round} au round ${a.end_round - (a.no_degradation ? 0 : 1)}`
          : `Ouverte depuis le round ${a.start_round} (${a.duration} round(s))`}
        right={<div className="flex items-center gap-2"><Badge tone={SEVERITY_TONE[a.severity]}>gravité {a.severity}</Badge><AlertStatusBadge a={a} /></div>}
      />

      {a.no_degradation && (
        <div className="mb-6 flex items-start gap-2 rounded-lg border border-sky-200 bg-sky-50 px-4 py-3 text-sm text-sky-900">
          <Info size={16} className="mt-0.5 shrink-0" />
          Le détecteur a signalé un changement, mais l'erreur est restée au niveau normal : aucune
          mesure n'a été prise et l'alerte a été résolue d'office.
        </div>
      )}

      <div className="grid grid-cols-2 gap-4 lg:grid-cols-4">
        <Stat label="Erreur de référence" value={pct(a.e_ref)} hint="Niveau normal avant l'alerte" />
        <Stat label="Erreur au début" value={pct(a.error_start)} tone="warn" />
        <Stat label="Erreur actuelle" value={pct(a.error_now)} hint={`Round ${a.last_round}`}
          tone={resolved ? "good" : "warn"} />
        <Stat label="Décision du serveur" value={a.decision_now ? DECISION_LABEL[a.decision_now] : "—"}
          hint={Object.entries(a.decisions).map(([d, n]) => `${DECISION_LABEL[d] ?? d} : ${n}`).join(" · ")} />
      </div>

      <div className="mt-6 grid gap-6 lg:grid-cols-3">
        <Card title="Erreur autour de l'alerte" className="lg:col-span-2">
          <ErrorChart rows={data.rounds} window={run.reference_window ?? 3} tolerance={run.tolerance ?? 0.02} height={260} />
        </Card>

        <div className="space-y-6">
          <Card title="Traitement">
            {actionError && <div className="mb-3"><ErrorBox message={actionError} /></div>}
            <div className="space-y-4">
              <div className="flex items-center justify-between">
                <span className="text-sm text-slate-600">Prise en compte</span>
                {a.acknowledged_at ? (
                  <span className="inline-flex items-center gap-1 text-xs text-emerald-700"><Check size={13} />{dateTime(a.acknowledged_at)}</span>
                ) : (
                  <button disabled={busy || resolved} onClick={() => act("acknowledge", {})}
                    className={`${btn} border border-slate-200 text-slate-700 hover:bg-slate-50`}>
                    Accuser réception
                  </button>
                )}
              </div>

              <div className="border-t border-slate-100 pt-4">
                <label className="flex items-center gap-1.5 text-sm text-slate-600" htmlFor="cause"><Tag size={13} />Cause</label>
                <select id="cause" value={cause} onChange={(e) => setCause(e.target.value)} disabled={busy}
                  className="mt-1.5 w-full rounded-lg border border-slate-200 bg-white px-2.5 py-2 text-sm focus:border-brand-500 focus:outline-none">
                  <option value="">Choisir une cause…</option>
                  {causes.map((c) => <option key={c.value} value={c.value}>{c.label}</option>)}
                </select>
                <textarea value={note} onChange={(e) => setNote(e.target.value)} disabled={busy}
                  placeholder="Précisions (facultatif)" rows={2}
                  className="mt-2 w-full rounded-lg border border-slate-200 px-2.5 py-2 text-sm focus:border-brand-500 focus:outline-none" />
                <button disabled={busy || !cause} onClick={() => act("qualify", { cause, note })}
                  className={`${btn} mt-2 w-full bg-brand-600 text-white hover:bg-brand-700`}>
                  {a.cause ? "Mettre à jour la cause" : "Qualifier la cause"}
                </button>
                <p className="mt-2 text-xs text-slate-400">
                  Information pour le coordinateur : la qualification ne change pas l'agrégation.
                </p>
              </div>

              <div className="border-t border-slate-100 pt-4">
                {resolved ? (
                  <p className="inline-flex items-center gap-1.5 text-sm text-emerald-700">
                    <CheckCheck size={15} />
                    Résolue {a.resolution === "automatique" ? "automatiquement (erreur revenue au niveau normal)" : `le ${dateTime(a.resolved_at)}`}
                  </p>
                ) : (
                  <>
                    <input value={resolveNote} onChange={(e) => setResolveNote(e.target.value)} disabled={busy}
                      placeholder="Motif de résolution (facultatif)"
                      className="w-full rounded-lg border border-slate-200 px-2.5 py-2 text-sm focus:border-brand-500 focus:outline-none" />
                    <button disabled={busy} onClick={() => act("resolve", { note: resolveNote }, () => setResolveNote(""))}
                      className={`${btn} mt-2 w-full border border-slate-200 text-slate-700 hover:bg-slate-50`}>
                      Marquer comme résolue
                    </button>
                  </>
                )}
              </div>
            </div>
          </Card>
        </div>
      </div>

      <Card title="Historique et commentaires" className="mt-6">
        <div className="flex gap-2">
          <input value={comment} onChange={(e) => setComment(e.target.value)} disabled={busy}
            onKeyDown={(e) => e.key === "Enter" && comment.trim() && act("comments", { text: comment }, () => setComment(""))}
            placeholder="Ajouter un commentaire…"
            className="flex-1 rounded-lg border border-slate-200 px-3 py-2 text-sm focus:border-brand-500 focus:outline-none" />
          <button disabled={busy || !comment.trim()} onClick={() => act("comments", { text: comment }, () => setComment(""))}
            className={`${btn} bg-slate-800 text-white hover:bg-slate-900`}>
            Publier
          </button>
        </div>
        <ol className="mt-5 space-y-3">
          {timeline.length === 0 && <li className="text-sm text-slate-400">Aucune action pour l'instant.</li>}
          {timeline.map((e, i) => (
            <li key={i} className="flex gap-3 text-sm">
              <span className={`mt-1.5 h-2 w-2 shrink-0 rounded-full ${e.kind === "comment" ? "bg-slate-400" : "bg-brand-500"}`} />
              <div>
                <div className="text-xs text-slate-500">
                  {dateTime(e.ts)} · <span className="mono" title={e.who}>{shortHash(e.who, 4)}</span>
                  {e.kind === "action" && <> {e.text}{e.extra ? ` : ${e.extra}` : ""}</>}
                </div>
                {e.kind === "comment" && <p className="mt-0.5 text-slate-700">{e.text}</p>}
                {e.reason && <p className="mt-0.5 text-slate-600">« {e.reason} »</p>}
              </div>
            </li>
          ))}
        </ol>
        <p className="mt-4 text-xs text-slate-400">
          Chaque action est enregistrée avec son auteur et sa date dans le journal d'audit du consortium.
        </p>
      </Card>
    </>
  );
}
