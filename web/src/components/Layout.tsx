import { NavLink, Outlet } from "react-router-dom";
import type { LucideIcon } from "lucide-react";
import {
  Activity, BadgeCheck, Bell, Bot, Boxes, ClipboardList, FileText, Gauge, GitBranch,
  HeartPulse, LayoutDashboard, LogOut, Network, Plug, Scale, Search, Server, Settings,
  ShieldCheck, Sliders, Stethoscope, Users,
} from "lucide-react";
import { ROLE_LABEL, useAuth } from "../lib/auth";
import { useApi, useRun } from "../lib/data";
import type { Alert, Role } from "../lib/types";
import { shortHash } from "../lib/format";
import { PrivacyNote } from "./ui";

export interface NavItem {
  to: string;
  label: string;
  icon: LucideIcon;
  phase?: number; // défini = pas encore disponible (phase de construction prévue)
}

export const NAV: Record<Role, NavItem[]> = {
  organisation: [
    { to: "/org", label: "Tableau de bord", icon: LayoutDashboard },
    { to: "/org/sante", label: "Santé du modèle", icon: HeartPulse },
    { to: "/org/alertes", label: "Alertes", icon: Bell },
    { to: "/org/participation", label: "Ma participation", icon: ClipboardList },
    { to: "/org/modeles", label: "Registre des modèles", icon: Boxes },
    { to: "/org/connecteur", label: "Connecteur", icon: Plug, phase: 5 },
    { to: "/org/automatisation", label: "Automatisation", icon: Bot, phase: 5 },
    { to: "/org/prediction", label: "Prédiction", icon: Stethoscope, phase: 6 },
    { to: "/org/parametres", label: "Paramètres", icon: Settings, phase: 5 },
  ],
  coordinator: [
    { to: "/coord", label: "Vue d'ensemble", icon: LayoutDashboard },
    { to: "/coord/rounds", label: "Rounds", icon: Activity },
    { to: "/coord/decisions", label: "Décisions", icon: Scale },
    { to: "/coord/politique", label: "Politique de réaction", icon: Sliders },
    { to: "/coord/versions", label: "Versions et publication", icon: GitBranch },
    { to: "/coord/organisations", label: "Organisations", icon: Users },
    { to: "/coord/infrastructure", label: "Infrastructure", icon: Server },
    { to: "/coord/simulation", label: "Centre de simulation", icon: Gauge },
  ],
  auditor: [
    { to: "/audit", label: "Vue d'ensemble", icon: LayoutDashboard },
    { to: "/audit/registre", label: "Registre", icon: Network },
    { to: "/audit/tracabilite", label: "Traçabilité", icon: Search },
    { to: "/audit/verification", label: "Vérification", icon: BadgeCheck },
    { to: "/audit/rapports", label: "Rapports", icon: FileText },
  ],
};

function RunPicker() {
  const { runs, run, setRun, current } = useRun();
  return (
    <div className="flex items-center gap-3">
      {current?.live && (
        <span className="inline-flex items-center gap-1.5 rounded-full bg-emerald-50 px-2.5 py-1 text-xs font-medium text-emerald-700 ring-1 ring-emerald-200">
          <span className="relative flex h-2 w-2">
            <span className="absolute inline-flex h-full w-full animate-ping rounded-full bg-emerald-400 opacity-75" />
            <span className="relative inline-flex h-2 w-2 rounded-full bg-emerald-500" />
          </span>
          En direct
        </span>
      )}
      <label className="text-xs text-slate-500" htmlFor="run">Run</label>
      <select
        id="run"
        className="rounded-lg border border-slate-200 bg-white px-2.5 py-1.5 text-sm shadow-sm focus:border-brand-500 focus:outline-none"
        value={run ?? ""}
        onChange={(e) => setRun(e.target.value || null)}
      >
        <option value="">Le plus récent{runs[0] ? ` (${runs[0].name})` : ""}</option>
        {runs.map((r) => (
          <option key={r.name} value={r.name}>{r.name}</option>
        ))}
      </select>
    </div>
  );
}

// Nombre d'alertes actives de l'organisation, affiché dans le menu.
function OrgAlertCount() {
  const { data } = useApi<{ alerts: Alert[] }>("/org/alerts");
  const n = data?.alerts.filter((a) => a.status !== "resolue").length ?? 0;
  if (!n) return null;
  return <span className="rounded-full bg-amber-100 px-1.5 text-[11px] font-semibold text-amber-800">{n}</span>;
}

export default function Layout() {
  const { session, logout } = useAuth();
  if (!session) return null;
  const items = NAV[session.role];
  const who = session.role === "organisation" ? `Organisation ${session.org}` : ROLE_LABEL[session.role];

  return (
    <div className="flex h-full">
      <aside className="flex w-64 shrink-0 flex-col border-r border-slate-200 bg-white print:hidden">
        <div className="flex items-center gap-2 px-5 py-5">
          <div className="flex h-8 w-8 items-center justify-center rounded-lg bg-brand-600 text-white">
            <ShieldCheck size={18} />
          </div>
          <div>
            <div className="text-sm font-semibold text-ink">DriftLedger</div>
            <div className="text-xs text-slate-500">Portail {ROLE_LABEL[session.role].toLowerCase()}</div>
          </div>
        </div>
        <nav className="flex-1 space-y-0.5 px-3">
          {items.map((it) => (
            <NavLink
              key={it.to}
              to={it.to}
              end={it.to !== "/org/alertes"}
              className={({ isActive }) =>
                `flex items-center gap-2.5 rounded-lg px-3 py-2 text-sm transition-colors ${
                  isActive ? "bg-brand-50 font-medium text-brand-700"
                    : it.phase ? "text-slate-400 hover:bg-slate-50"
                    : "text-slate-600 hover:bg-slate-50 hover:text-ink"}`
              }
            >
              <it.icon size={16} />
              <span className="flex-1">{it.label}</span>
              {it.to === "/org/alertes" && <OrgAlertCount />}
              {it.phase && <span className="text-[10px] uppercase tracking-wide">bientôt</span>}
            </NavLink>
          ))}
        </nav>
        <div className="border-t border-slate-100 p-4">
          <PrivacyNote />
        </div>
      </aside>

      <div className="flex min-w-0 flex-1 flex-col">
        <header className="flex items-center justify-between border-b border-slate-200 bg-white px-8 py-3 print:hidden">
          <RunPicker />
          <div className="flex items-center gap-3">
            <div className="text-right">
              <div className="text-sm font-medium text-ink">{who}</div>
              <div className="mono text-xs text-slate-500" title={session.address}>
                {shortHash(session.address, 4)}
              </div>
            </div>
            <button
              onClick={logout}
              className="inline-flex items-center gap-1.5 rounded-lg border border-slate-200 px-3 py-1.5 text-sm text-slate-600 hover:bg-slate-50"
            >
              <LogOut size={14} /> Déconnexion
            </button>
          </div>
        </header>
        <main className="flex-1 overflow-y-auto px-8 py-8 print:overflow-visible print:p-0">
          <div className="mx-auto max-w-6xl">
            <Outlet />
          </div>
        </main>
      </div>
    </div>
  );
}
