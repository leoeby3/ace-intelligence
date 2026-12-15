"use client";

import { useCallback, useEffect, useState } from "react";

export async function api<T = unknown>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(`/api${path}`, {
    ...init,
    headers: { "Content-Type": "application/json", ...(init?.headers ?? {}) },
    cache: "no-store",
  });
  if (!res.ok) {
    let msg = `${res.status} ${res.statusText}`;
    try {
      const j = await res.json();
      if (j?.detail) msg = typeof j.detail === "string" ? j.detail : JSON.stringify(j.detail);
    } catch {}
    throw new Error(msg);
  }
  return res.json() as Promise<T>;
}

export function useApi<T = unknown>(path: string | null) {
  // The stored result remembers which request (path + reload nonce) produced it, so
  // "loading" is derived rather than set synchronously inside the effect.
  const [nonce, setNonce] = useState(0);
  const key = path ? `${path}#${nonce}` : null;
  const [res, setRes] = useState<{ key: string | null; data: T | null; error: string | null }>({ key: null, data: null, error: null });

  useEffect(() => {
    if (!path || !key) return;
    let alive = true;
    api<T>(path)
      .then((d) => alive && setRes({ key, data: d, error: null }))
      .catch((e: Error) => alive && setRes((r) => ({ key, data: r.data, error: e.message })));
    return () => {
      alive = false;
    };
  }, [path, key]);

  const reload = useCallback(() => setNonce((n) => n + 1), []);
  const loading = !!key && res.key !== key;
  return { data: res.data, error: loading ? null : res.error, loading, reload };
}

export const pct = (x: number | null | undefined, d = 1) =>
  x === null || x === undefined || Number.isNaN(x) ? "—" : `${(x * 100).toFixed(d)}%`;
export const fx = (x: number | null | undefined, d = 3) =>
  x === null || x === undefined || Number.isNaN(x) ? "—" : x.toFixed(d);
export const signed = (x: number | null | undefined, d = 1) =>
  x === null || x === undefined || Number.isNaN(x) ? "—" : `${x >= 0 ? "+" : ""}${x.toFixed(d)}`;

export function fmtTime(iso?: string | null) {
  if (!iso) return "—";
  const d = new Date(iso);
  return d.toLocaleString(undefined, { month: "short", day: "numeric", hour: "2-digit", minute: "2-digit" });
}
export function fmtDate(iso?: string | null) {
  if (!iso) return "—";
  const d = new Date(iso);
  return d.toLocaleDateString(undefined, { year: "numeric", month: "short", day: "numeric" });
}

export const SURFACE_COLOR: Record<string, string> = {
  Hard: "#4cc9f0",
  Clay: "#f0885a",
  Grass: "#3ddc97",
};

export const MODEL_LABEL: Record<string, string> = {
  ensemble: "ACE Ensemble",
  simple_average: "Simple average",
  logreg: "Logistic regression",
  bayes_lr: "Bayesian logistic",
  lightgbm: "LightGBM",
  xgboost: "XGBoost",
  catboost: "CatBoost",
  random_forest: "Random forest",
  neural_net: "Neural net",
  markov: "Markov point model",
  elo_blend: "Surface-blend Elo",
  elo: "Elo",
  surface_elo: "Surface Elo",
  welo: "Weighted Elo",
  glicko: "Glicko",
  rank: "Ranking baseline",
  random: "Random",
  market: "Bookmaker close",
};
