import { BrowserRouter, Navigate, Route, Routes } from "react-router-dom";
import type { ReactNode } from "react";
import { AuthProvider, ROLE_HOME, useAuth } from "./lib/auth";
import { RunProvider } from "./lib/data";
import type { Role } from "./lib/types";
import Layout, { NAV } from "./components/Layout";
import Login from "./pages/Login";
import Placeholder from "./pages/Placeholder";
import OrgDashboard from "./pages/org/Dashboard";
import OrgHealth from "./pages/org/Health";
import OrgAlerts from "./pages/org/Alerts";
import AlertDetail from "./pages/org/AlertDetail";
import OrgParticipation from "./pages/org/Participation";
import OrgRegistry from "./pages/org/Registry";
import CoordInfrastructure from "./pages/coord/Infrastructure";
import CoordRounds from "./pages/coord/Rounds";
import CoordDecisions from "./pages/coord/Decisions";
import CoordPolicy from "./pages/coord/Policy";
import CoordVersions from "./pages/coord/Versions";
import CoordOrganisations from "./pages/coord/Organisations";
import CoordSimulation from "./pages/coord/Simulation";
import AuditLedger from "./pages/audit/Ledger";
import AuditTrace from "./pages/audit/Trace";
import AuditVerification from "./pages/audit/Verification";
import AuditReports from "./pages/audit/Reports";
import CoordOverview from "./pages/coord/Overview";
import AuditOverview from "./pages/audit/Overview";

const PAGES: Record<string, ReactNode> = {
  "/org": <OrgDashboard />,
  "/org/sante": <OrgHealth />,
  "/org/alertes": <OrgAlerts />,
  "/org/participation": <OrgParticipation />,
  "/org/modeles": <OrgRegistry />,
  "/coord/infrastructure": <CoordInfrastructure />,
  "/coord/rounds": <CoordRounds />,
  "/coord/decisions": <CoordDecisions />,
  "/coord/politique": <CoordPolicy />,
  "/coord/versions": <CoordVersions />,
  "/coord/organisations": <CoordOrganisations />,
  "/coord/simulation": <CoordSimulation />,
  "/audit/registre": <AuditLedger />,
  "/audit/tracabilite": <AuditTrace />,
  "/audit/verification": <AuditVerification />,
  "/audit/rapports": <AuditReports />,
  "/coord": <CoordOverview />,
  "/audit": <AuditOverview />,
};

// Garde de rôle côté interface (l'API refait toujours le contrôle).
function Portal({ role }: { role: Role }) {
  const { session } = useAuth();
  if (!session) return <Navigate to="/login" replace />;
  if (session.role !== role) return <Navigate to={ROLE_HOME[session.role]} replace />;
  return (
    <RunProvider>
      <Layout />
    </RunProvider>
  );
}

function Home() {
  const { session } = useAuth();
  return <Navigate to={session ? ROLE_HOME[session.role] : "/login"} replace />;
}

export default function App() {
  return (
    <AuthProvider>
      <BrowserRouter>
        <Routes>
          <Route path="/login" element={<Login />} />
          {(Object.keys(NAV) as Role[]).map((role) => (
            <Route key={role} element={<Portal role={role} />}>
              {NAV[role].map((it) => (
                <Route
                  key={it.to}
                  path={it.to}
                  element={it.phase
                    ? <Placeholder title={it.label} path={it.to} phase={it.phase} />
                    : PAGES[it.to]}
                />
              ))}
              {role === "organisation" && <Route path="/org/alertes/:id" element={<AlertDetail />} />}
            </Route>
          ))}
          <Route path="*" element={<Home />} />
        </Routes>
      </BrowserRouter>
    </AuthProvider>
  );
}
