import { createContext, useCallback, useContext, useEffect, useRef, useState } from "react";
import type { ReactNode } from "react";
import { api, storedToken, withRun } from "./api";
import type { RunSummary } from "./types";

// ---------- run sélectionné + temps réel ----------

interface RunState {
  runs: RunSummary[];
  run: string | null; // null = le plus récent
  setRun: (name: string | null) => void;
  current: RunSummary | null;
  tick: number; // incrémenté à chaque round terminé (SSE) : les pages se rechargent
}

const RunContext = createContext<RunState | null>(null);

export function RunProvider({ children }: { children: ReactNode }) {
  const [runs, setRuns] = useState<RunSummary[]>([]);
  const [run, setRun] = useState<string | null>(localStorage.getItem("driftledger.run"));
  const [tick, setTick] = useState(0);

  // Liste des runs ; si l'API ne répond pas (redémarrage), on réessaie toutes
  // les 3 s au lieu de laisser la page vide.
  useEffect(() => {
    let cancelled = false;
    let timer: ReturnType<typeof setTimeout> | undefined;
    const load = () => {
      api<RunSummary[]>("/runs")
        .then((r) => !cancelled && setRuns(r))
        .catch(() => { if (!cancelled) timer = setTimeout(load, 3000); });
    };
    load();
    return () => { cancelled = true; clearTimeout(timer); };
  }, [tick]);

  const selected = run && runs.some((r) => r.name === run) ? run : null;
  const current = (selected ? runs.find((r) => r.name === selected) : runs[0]) ?? null;

  // Flux SSE : l'API signale chaque nouveau round du run affiché.
  const runName = current?.name ?? null;
  useEffect(() => {
    const token = storedToken();
    if (!runName || !token) return;
    const url = withRun(`/api/events?token=${encodeURIComponent(token)}`, runName);
    const es = new EventSource(url);
    let first = true;
    es.addEventListener("round", () => {
      if (first) {
        first = false; // premier message = état initial
        return;
      }
      setTick((t) => t + 1);
    });
    return () => es.close();
  }, [runName]);

  const choose = (name: string | null) => {
    if (name) localStorage.setItem("driftledger.run", name);
    else localStorage.removeItem("driftledger.run");
    setRun(name);
  };

  return (
    <RunContext.Provider value={{ runs, run: selected, setRun: choose, current, tick }}>
      {children}
    </RunContext.Provider>
  );
}

export function useRun(): RunState {
  const ctx = useContext(RunContext);
  if (!ctx) throw new Error("useRun hors de RunProvider");
  return ctx;
}

// ---------- chargement d'une route, rechargé à chaque round ----------

export function useApi<T>(path: string) {
  const { current, tick } = useRun();
  const [data, setData] = useState<T | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const [version, setVersion] = useState(0); // reload() après une action
  const runName = current?.name ?? null;
  const reqId = useRef(0);

  useEffect(() => {
    if (!runName) return;
    const id = ++reqId.current;
    setLoading(true);
    api<T>(withRun(path, runName))
      .then((d) => {
        if (id === reqId.current) {
          setData(d);
          setError(null);
        }
      })
      .catch((e: Error) => id === reqId.current && setError(e.message))
      .finally(() => id === reqId.current && setLoading(false));
  }, [path, runName, tick, version]);

  const reload = useCallback(() => setVersion((v) => v + 1), []);
  return { data, error, loading: loading && !data, reload };
}
