import type { ReactNode } from "react";
import { AlertTriangle, CircleCheck, CircleSlash, Clock, Scale } from "lucide-react";
import type { OrgStatusLabel } from "../lib/types";
import { shortHash } from "../lib/format";

export function Card({ title, action, children, className = "" }: {
  title?: ReactNode; action?: ReactNode; children: ReactNode; className?: string;
}) {
  return (
    <section className={`rounded-xl border border-slate-200 bg-white shadow-sm ${className}`}>
      {title && (
        <header className="flex items-center justify-between border-b border-slate-100 px-5 py-3">
          <h2 className="text-sm font-semibold text-slate-700">{title}</h2>
          {action}
        </header>
      )}
      <div className="p-5">{children}</div>
    </section>
  );
}

export function PageHeader({ title, subtitle, right }: {
  title: string; subtitle?: ReactNode; right?: ReactNode;
}) {
  return (
    <div className="mb-6 flex flex-wrap items-end justify-between gap-4">
      <div>
        <h1 className="text-2xl font-semibold tracking-tight text-ink">{title}</h1>
        {subtitle && <p className="mt-1 text-sm text-slate-500">{subtitle}</p>}
      </div>
      {right}
    </div>
  );
}

export function Stat({ label, value, hint, tone = "default" }: {
  label: string; value: ReactNode; hint?: ReactNode;
  tone?: "default" | "good" | "warn" | "bad";
}) {
  const color = { default: "text-ink", good: "text-emerald-700", warn: "text-amber-700",
    bad: "text-rose-700" }[tone];
  return (
    <div className="rounded-xl border border-slate-200 bg-white p-4 shadow-sm">
      <div className="text-xs font-medium uppercase tracking-wide text-slate-500">{label}</div>
      <div className={`mt-1 text-2xl font-semibold tabular-nums ${color}`}>{value}</div>
      {hint && <div className="mt-1 text-xs text-slate-500">{hint}</div>}
    </div>
  );
}

const STATUS_STYLE: Record<OrgStatusLabel, { cls: string; icon: ReactNode }> = {
  "Normal": { cls: "bg-emerald-50 text-emerald-700 ring-emerald-200", icon: <CircleCheck size={14} /> },
  "Alerte de drift": { cls: "bg-amber-50 text-amber-800 ring-amber-200", icon: <AlertTriangle size={14} /> },
  "Réduit": { cls: "bg-sky-50 text-sky-800 ring-sky-200", icon: <Scale size={14} /> },
  "Écarté": { cls: "bg-rose-50 text-rose-700 ring-rose-200", icon: <CircleSlash size={14} /> },
  "En attente": { cls: "bg-slate-100 text-slate-600 ring-slate-200", icon: <Clock size={14} /> },
};

export function StatusBadge({ status, large = false }: { status: OrgStatusLabel; large?: boolean }) {
  const s = STATUS_STYLE[status] ?? STATUS_STYLE["En attente"];
  return (
    <span className={`inline-flex items-center gap-1.5 rounded-full font-medium ring-1 ring-inset ${s.cls}
      ${large ? "px-3 py-1 text-sm" : "px-2 py-0.5 text-xs"}`}>
      {s.icon}
      {status}
    </span>
  );
}

export function Badge({ children, tone = "slate" }: {
  children: ReactNode; tone?: "slate" | "brand" | "amber" | "rose" | "sky" | "emerald";
}) {
  const cls = {
    slate: "bg-slate-100 text-slate-600", brand: "bg-brand-50 text-brand-700",
    amber: "bg-amber-50 text-amber-800", rose: "bg-rose-50 text-rose-700",
    sky: "bg-sky-50 text-sky-800", emerald: "bg-emerald-50 text-emerald-700",
  }[tone];
  return <span className={`rounded-md px-1.5 py-0.5 text-xs font-medium ${cls}`}>{children}</span>;
}

export function Hash({ value, n = 6 }: { value?: string | null; n?: number }) {
  return (
    <span className="mono text-xs text-slate-600" title={value ?? undefined}>
      {shortHash(value, n)}
    </span>
  );
}

export function Loading() {
  return <div className="py-16 text-center text-sm text-slate-400">Chargement…</div>;
}

export function ErrorBox({ message }: { message: string }) {
  return (
    <div className="rounded-lg border border-rose-200 bg-rose-50 px-4 py-3 text-sm text-rose-800">
      {message}
    </div>
  );
}

export function Empty({ children }: { children: ReactNode }) {
  return <div className="py-10 text-center text-sm text-slate-400">{children}</div>;
}

export function PrivacyNote() {
  return (
    <p className="text-xs leading-relaxed text-slate-500">
      Confidentialité : ce que le contrat enregistre (précisions, drapeau de drift,
      décision) est lisible par tous les membres de la chaîne. Les données
      patients, elles, ne quittent jamais l'organisation.
    </p>
  );
}
