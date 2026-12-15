"use client";

import {
  Area,
  AreaChart,
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  ComposedChart,
  Legend,
  Line,
  LineChart,
  ReferenceLine,
  ResponsiveContainer,
  Scatter,
  Tooltip,
  XAxis,
  YAxis,
  ErrorBar,
} from "recharts";
import { MODEL_LABEL } from "@/lib/api";

const AXIS = { stroke: "#3a475b", fontSize: 11, tickLine: false, axisLine: false } as const;
const GRID = { stroke: "#1a222e", strokeDasharray: "3 3" } as const;
const TT = {
  contentStyle: { background: "#0e1219", border: "1px solid #263142", borderRadius: 10, fontSize: 12, color: "#e3e8ef" },
  labelStyle: { color: "#8b98ab", marginBottom: 4 },
  itemStyle: { padding: 0 },
  cursor: { stroke: "#3a475b" },
} as const;

export const SERIES = ["#d4f24a", "#4cc9f0", "#a78bfa", "#3ddc97", "#ffb547", "#ff6b6b", "#8b98ab", "#f0885a"];

export function RatingChart({ data }: { data: { match_date: string; elo: number; surface_elo: number; surface: string }[] }) {
  const rows = data.map((d) => ({
    date: d.match_date,
    Elo: Math.round(d.elo),
    Hard: d.surface === "Hard" ? Math.round(d.surface_elo) : null,
    Clay: d.surface === "Clay" ? Math.round(d.surface_elo) : null,
    Grass: d.surface === "Grass" ? Math.round(d.surface_elo) : null,
  }));
  return (
    <ResponsiveContainer width="100%" height={300}>
      <LineChart data={rows} margin={{ top: 8, right: 12, left: -8, bottom: 0 }}>
        <CartesianGrid {...GRID} vertical={false} />
        <XAxis dataKey="date" {...AXIS} tickFormatter={(d: string) => d?.slice(0, 4)} minTickGap={40} />
        <YAxis {...AXIS} domain={["dataMin - 40", "dataMax + 40"]} />
        <Tooltip {...TT} />
        <Legend wrapperStyle={{ fontSize: 11, color: "#8b98ab" }} />
        <Line type="monotone" dataKey="Elo" stroke="#e3e8ef" dot={false} strokeWidth={2} />
        <Line type="monotone" dataKey="Hard" stroke="#4cc9f0" dot={{ r: 1.4 }} strokeWidth={0} connectNulls={false} isAnimationActive={false} />
        <Line type="monotone" dataKey="Clay" stroke="#f0885a" dot={{ r: 1.4 }} strokeWidth={0} isAnimationActive={false} />
        <Line type="monotone" dataKey="Grass" stroke="#3ddc97" dot={{ r: 1.4 }} strokeWidth={0} isAnimationActive={false} />
      </LineChart>
    </ResponsiveContainer>
  );
}

export function CalibrationChart({ bins, height = 300 }: { bins: { predicted: number; observed: number; n: number; ci_lo?: number; ci_hi?: number }[]; height?: number }) {
  const rows = bins.map((b) => ({
    x: +(b.predicted * 100).toFixed(1),
    y: +(b.observed * 100).toFixed(1),
    n: b.n,
    err: b.ci_lo !== undefined && b.ci_hi !== undefined ? [+(b.observed * 100 - b.ci_lo * 100).toFixed(1), +(b.ci_hi * 100 - b.observed * 100).toFixed(1)] : undefined,
  }));
  return (
    <ResponsiveContainer width="100%" height={height}>
      <ComposedChart data={rows} margin={{ top: 8, right: 12, left: -8, bottom: 4 }}>
        <CartesianGrid {...GRID} />
        <XAxis dataKey="x" type="number" domain={[0, 100]} {...AXIS} unit="%" />
        <YAxis type="number" domain={[0, 100]} {...AXIS} unit="%" />
        <Tooltip {...TT} formatter={(v: unknown, k: unknown) => [`${v}%`, k === "y" ? "observed" : String(k)]} labelFormatter={(l: unknown) => `predicted ${l}%`} />
        <ReferenceLine segment={[{ x: 0, y: 0 }, { x: 100, y: 100 }]} stroke="#3a475b" strokeDasharray="4 4" />
        <Scatter dataKey="y" fill="#d4f24a" shape="circle">
          <ErrorBar dataKey="err" width={0} stroke="#9fb82f" direction="y" />
        </Scatter>
        <Line dataKey="y" stroke="#d4f24a" dot={false} strokeWidth={1.5} isAnimationActive={false} />
      </ComposedChart>
    </ResponsiveContainer>
  );
}

export function LeaderboardBars({ rows, metric = "log_loss" }: { rows: { model: string; log_loss: number; accuracy: number; brier: number }[]; metric?: "log_loss" | "accuracy" | "brier" }) {
  const data = rows
    .filter((r) => r.model !== "random")
    .map((r) => ({ model: MODEL_LABEL[r.model] ?? r.model, key: r.model, v: r[metric] }))
    .sort((a, b) => (metric === "accuracy" ? b.v - a.v : a.v - b.v));
  const vals = data.map((d) => d.v);
  const lo = Math.min(...vals);
  const hi = Math.max(...vals);
  const pad = (hi - lo) * 0.15 || 0.01;
  return (
    <ResponsiveContainer width="100%" height={Math.max(220, data.length * 26)}>
      <BarChart data={data} layout="vertical" margin={{ top: 0, right: 40, left: 40, bottom: 0 }}>
        <CartesianGrid {...GRID} horizontal={false} />
        <XAxis type="number" domain={[Math.max(0, lo - pad), hi + pad]} {...AXIS} tickFormatter={(v: number) => (metric === "accuracy" ? `${(v * 100).toFixed(1)}%` : v.toFixed(3))} />
        <YAxis type="category" dataKey="model" {...AXIS} interval={0} width={130} tick={{ fill: "#b9c3d1", fontSize: 11.5 }} />
        <Tooltip {...TT} formatter={(v: unknown) => [metric === "accuracy" ? `${(Number(v) * 100).toFixed(2)}%` : Number(v).toFixed(4), metric]} />
        <Bar dataKey="v" radius={[0, 4, 4, 0]} barSize={14}>
          {data.map((d) => (
            <Cell key={d.key} fill={d.key === "ensemble" ? "#d4f24a" : d.key === "market" ? "#ffb547" : ["rank", "elo", "random"].includes(d.key) ? "#3a475b" : "#4cc9f0"} />
          ))}
        </Bar>
      </BarChart>
    </ResponsiveContainer>
  );
}

export function YearlyChart({ rows, models }: { rows: Record<string, number>[]; models: string[] }) {
  return (
    <ResponsiveContainer width="100%" height={280}>
      <LineChart data={rows} margin={{ top: 8, right: 12, left: -4, bottom: 0 }}>
        <CartesianGrid {...GRID} vertical={false} />
        <XAxis dataKey="year" {...AXIS} />
        <YAxis {...AXIS} domain={["dataMin - 0.01", "dataMax + 0.01"]} tickFormatter={(v: number) => v.toFixed(3)} />
        <Tooltip {...TT} formatter={(v: unknown, k: unknown) => [Number(v).toFixed(4), MODEL_LABEL[String(k)] ?? String(k)]} />
        <Legend formatter={(k: string) => MODEL_LABEL[k] ?? k} wrapperStyle={{ fontSize: 11 }} />
        {models.map((m, i) => (
          <Line key={m} type="monotone" dataKey={m} stroke={SERIES[i % SERIES.length]} strokeWidth={m === "ensemble" ? 2.4 : 1.4} dot={false} connectNulls />
        ))}
      </LineChart>
    </ResponsiveContainer>
  );
}

export function HBar({ data, valueFmt = (v: number) => v.toFixed(3), height }: { data: { name: string; value: number; color?: string }[]; valueFmt?: (v: number) => string; height?: number }) {
  return (
    <ResponsiveContainer width="100%" height={height ?? Math.max(160, data.length * 24)}>
      <BarChart data={data} layout="vertical" margin={{ top: 0, right: 30, left: 10, bottom: 0 }}>
        <CartesianGrid {...GRID} horizontal={false} />
        <XAxis type="number" {...AXIS} tickFormatter={valueFmt} />
        <YAxis type="category" dataKey="name" {...AXIS} interval={0} width={150} tick={{ fill: "#b9c3d1", fontSize: 11 }} />
        <Tooltip {...TT} formatter={(v: unknown) => valueFmt(Number(v))} />
        <ReferenceLine x={0} stroke="#3a475b" />
        <Bar dataKey="value" radius={3} barSize={12}>
          {data.map((d, i) => (
            <Cell key={i} fill={d.color ?? (d.value >= 0 ? "#d4f24a" : "#4cc9f0")} />
          ))}
        </Bar>
      </BarChart>
    </ResponsiveContainer>
  );
}

export function TrendChart({ rows, keys, pctAxis = true }: { rows: Record<string, number | null>[]; keys: { key: string; label: string }[]; pctAxis?: boolean }) {
  return (
    <ResponsiveContainer width="100%" height={240}>
      <AreaChart data={rows} margin={{ top: 8, right: 12, left: -6, bottom: 0 }}>
        <defs>
          {keys.map((k, i) => (
            <linearGradient key={k.key} id={`g-${k.key}`} x1="0" x2="0" y1="0" y2="1">
              <stop offset="0%" stopColor={SERIES[i]} stopOpacity={0.25} />
              <stop offset="100%" stopColor={SERIES[i]} stopOpacity={0} />
            </linearGradient>
          ))}
        </defs>
        <CartesianGrid {...GRID} vertical={false} />
        <XAxis dataKey="year" {...AXIS} />
        <YAxis {...AXIS} tickFormatter={(v: number) => (pctAxis ? `${Math.round(v * 100)}%` : String(v))} domain={["auto", "auto"]} />
        <Tooltip {...TT} formatter={(v: unknown, k: unknown) => [pctAxis ? `${(Number(v) * 100).toFixed(1)}%` : String(v), keys.find((x) => x.key === k)?.label ?? String(k)]} />
        <Legend formatter={(k: string) => keys.find((x) => x.key === k)?.label ?? k} wrapperStyle={{ fontSize: 11 }} />
        {keys.map((k, i) => (
          <Area key={k.key} type="monotone" dataKey={k.key} stroke={SERIES[i]} fill={`url(#g-${k.key})`} strokeWidth={1.8} connectNulls />
        ))}
      </AreaChart>
    </ResponsiveContainer>
  );
}

export function SetsChart({ dist }: { dist: Record<string, number> }) {
  const rows = Object.entries(dist).map(([k, v]) => ({ name: `${k} sets`, value: v }));
  return (
    <ResponsiveContainer width="100%" height={120}>
      <BarChart data={rows} margin={{ top: 4, right: 4, left: -24, bottom: 0 }}>
        <XAxis dataKey="name" {...AXIS} />
        <YAxis {...AXIS} tickFormatter={(v: number) => `${Math.round(v * 100)}%`} />
        <Tooltip {...TT} formatter={(v: unknown) => `${(Number(v) * 100).toFixed(1)}%`} />
        <Bar dataKey="value" fill="#a78bfa" radius={[4, 4, 0, 0]} barSize={36} />
      </BarChart>
    </ResponsiveContainer>
  );
}
