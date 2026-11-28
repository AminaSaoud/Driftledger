import { createContext, useCallback, useContext, useEffect, useMemo, useState } from "react";
import type { ReactNode } from "react";
import { api, sessionStorageKey } from "./api";
import { onAccountsChanged, requestAccount, signMessage } from "./metamask";
import type { Role, Session } from "./types";

interface AuthState {
  session: Session | null;
  login: () => Promise<Session>;
  logout: () => void;
}

const AuthContext = createContext<AuthState | null>(null);

function load(): Session | null {
  const raw = localStorage.getItem(sessionStorageKey);
  if (!raw) return null;
  try {
    return JSON.parse(raw) as Session;
  } catch {
    return null;
  }
}

export function AuthProvider({ children }: { children: ReactNode }) {
  const [session, setSession] = useState<Session | null>(load);

  const logout = useCallback(() => {
    localStorage.removeItem(sessionStorageKey);
    setSession(null);
  }, []);

  // 1. compte MetaMask  2. défi de l'API  3. signature  4. vérification -> session
  const login = useCallback(async () => {
    const address = await requestAccount();
    const challenge = await api<{ message: string }>(
      `/auth/challenge?address=${encodeURIComponent(address)}`,
    );
    const signature = await signMessage(address, challenge.message);
    const s = await api<Session>("/auth/verify", {
      method: "POST",
      body: JSON.stringify({ address, signature }),
    });
    localStorage.setItem(sessionStorageKey, JSON.stringify(s));
    setSession(s);
    return s;
  }, []);

  // Session expirée côté API, ou changement de compte dans MetaMask : on déconnecte.
  useEffect(() => {
    const onUnauthorized = () => logout();
    window.addEventListener("driftledger:unauthorized", onUnauthorized);
    const off = onAccountsChanged((accounts) => {
      if (session && accounts[0]?.toLowerCase() !== session.address.toLowerCase()) logout();
    });
    return () => {
      window.removeEventListener("driftledger:unauthorized", onUnauthorized);
      off();
    };
  }, [logout, session]);

  const value = useMemo(() => ({ session, login, logout }), [session, login, logout]);
  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useAuth(): AuthState {
  const ctx = useContext(AuthContext);
  if (!ctx) throw new Error("useAuth hors de AuthProvider");
  return ctx;
}

export const ROLE_HOME: Record<Role, string> = {
  organisation: "/org",
  coordinator: "/coord",
  auditor: "/audit",
};

export const ROLE_LABEL: Record<Role, string> = {
  organisation: "Organisation",
  coordinator: "Coordinateur",
  auditor: "Auditeur",
};
