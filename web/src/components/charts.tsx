import {
  Area, CartesianGrid, ComposedChart, Legend, Line, ReferenceLine, ResponsiveContainer,
  Scatter, Tooltip, XAxis, YAxis,
} from "recharts";
import type { GlobalRound, OrgRound } from "../lib/types";

const AXIS = { fontSize: 12, fill: "#64748b" };
const pctTick = (v: number) => `${Math.round(v * 100)} %`;
const pctFmt = (v: unknown) => (typeof v === "number" ? `${(v * 100).toFixed(1)} %` : String(v));

/** Référence « niveau normal » : e_ref figé pendant une alerte, sinon moyenne
 *  glissante des `window` dernières erreurs hors alerte (même règle que le serveur). */
export function withReference(rows: OrgRound[], window: number, tolerance: number) {
  const healthy: number[] = [];
  return rows.map((r) => {
    const error = 1 - r.acc_before;
    let ref: number | null = r.e_ref ?? null;
    if (ref == null && healthy.length) {
      const last = healthy.slice(-window);
      ref = last.reduce((a, b) => a + b, 0) / last.length;
    }
    if (!r.flagged) healthy.push(error);
    return {
      round: r.round,
      error,
      band: ref == null ? null : [ref, ref + tolerance],
      alert: r.drift_detected ? error : null,
    };
  });
}

export function ErrorChart({ rows, window = 3, tolerance = 0.02, height = 280 }: {
  rows: OrgRound[]; window?: number; tolerance?: number; height?: number;
}) {
  const data = withReference(rows, window, tolerance);
  return (
    <ResponsiveContainer width="100%" height={height}>
      <ComposedChart data={data} margin={{ top: 8, right: 16, bottom: 0, left: -8 }}>
        <CartesianGrid stroke="#f1f5f9" />
        <XAxis dataKey="round" tick={AXIS} tickLine={false} label={{ value: "round", position: "insideBottomRight", offset: -4, ...AXIS }} />
        <YAxis tick={AXIS} tickFormatter={pctTick} tickLine={false} axisLine={false} domain={[0, "auto"]} />
        <Tooltip formatter={(v) => (Array.isArray(v) ? `${pctFmt(v[0])} – ${pctFmt(v[1])}` : pctFmt(v))} labelFormatter={(l) => `Round ${l}`} />
        <Legend wrapperStyle={{ fontSize: 12 }} />
        <Area dataKey="band" name="Niveau normal (référence + tolérance)" stroke="none" fill="#14a38b" fillOpacity={0.12} isAnimationActive={false} connectNulls />
        <Line dataKey="error" name="Erreur du modèle global sur mes patients" stroke="#0f6a5d" strokeWidth={2} dot={false} isAnimationActive={false} />
        <Scatter dataKey="alert" name="Alerte de drift" fill="#d97706" shape="triangle" isAnimationActive={false} />
      </ComposedChart>
    </ResponsiveContainer>
  );
}

export function GlobalChart({ rows, markRound, height = 280 }: {
  rows: GlobalRound[]; markRound?: number | null; height?: number;
}) {
  const data = rows.filter((r) => r.round > 0);
  const hasNew = data.some((r) => r.acc_new != null);
  return (
    <ResponsiveContainer width="100%" height={height}>
      <ComposedChart data={data} margin={{ top: 8, right: 16, bottom: 0, left: -8 }}>
        <CartesianGrid stroke="#f1f5f9" />
        <XAxis dataKey="round" tick={AXIS} tickLine={false} />
        <YAxis tick={AXIS} tickFormatter={pctTick} tickLine={false} axisLine={false} domain={[0.4, 0.8]} />
        <Tooltip formatter={pctFmt} labelFormatter={(l) => `Round ${l}`} />
        <Legend wrapperStyle={{ fontSize: 12 }} />
        {markRound != null && <ReferenceLine x={markRound} stroke="#d97706" strokeDasharray="4 4" label={{ value: "drift injecté", fontSize: 11, fill: "#b45309", position: "insideTopRight" }} />}
        <Line dataKey="accuracy" name="Précision (ancien concept)" stroke="#0e8573" strokeWidth={2} dot={false} isAnimationActive={false} />
        <Line dataKey="f1" name="F1" stroke="#64748b" strokeWidth={1.5} dot={false} isAnimationActive={false} />
        {hasNew && <Line dataKey="acc_new" name="Précision (nouveau concept)" stroke="#d97706" strokeWidth={2} dot={false} connectNulls isAnimationActive={false} />}
      </ComposedChart>
    </ResponsiveContainer>
  );
}

export function BeforeAfterChart({ rows, height = 240 }: { rows: OrgRound[]; height?: number }) {
  return (
    <ResponsiveContainer width="100%" height={height}>
      <ComposedChart data={rows} margin={{ top: 8, right: 16, bottom: 0, left: -8 }}>
        <CartesianGrid stroke="#f1f5f9" />
        <XAxis dataKey="round" tick={AXIS} tickLine={false} />
        <YAxis tick={AXIS} tickFormatter={pctTick} tickLine={false} axisLine={false} domain={[0.4, 0.85]} />
        <Tooltip formatter={pctFmt} labelFormatter={(l) => `Round ${l}`} />
        <Legend wrapperStyle={{ fontSize: 12 }} />
        <Line dataKey="acc_before" name="Modèle global reçu" stroke="#0e8573" strokeWidth={2} dot={false} isAnimationActive={false} />
        <Line dataKey="acc_after" name="Après entraînement local" stroke="#6366f1" strokeWidth={2} dot={false} isAnimationActive={false} />
      </ComposedChart>
    </ResponsiveContainer>
  );
}
