"use client";

import clsx from "clsx";
import { AlertTriangle, Info } from "lucide-react";
import { HBar, SetsChart } from "@/components/charts";
import { Badge, ConfidenceBadge, KV, Panel, ProbBar, SurfaceDot } from "@/components/ui";
import { MODEL_LABEL, fx, pct, signed } from "@/lib/api";

/* eslint-disable @typescript-eslint/no-explicit-any */
export type Analysis = any;

export function MatchAnalysis({ a, p1, p2, components, meta }: { a: Analysis; p1: string; p2: string; components?: Record<string, number>; meta?: React.ReactNode }) {
  const p = a.probability as number;
  const comps = Object.entries(components ?? a.components ?? {})
    .filter(([k]) => k !== "random")
    .map(([k, v]) => ({ k, v: v as number }))
    .sort((x, y) => (x.k === "ensemble" ? -1 : y.k === "ensemble" ? 1 : y.v - x.v));
  const groups = (a.factor_groups ?? []).filter((g: any) => Math.abs(g.log_odds) > 0.005).slice(0, 10);
  const winner = p >= 0.5 ? p1 : p2;
  return (
    <div className="space-y-5">
      <div className="panel overflow-hidden fade-in">
        <div className="grid gap-6 p-6 lg:grid-cols-[1.5fr_1fr]">
          <div>
            <div className="flex flex-wrap items-center gap-2">
              <ConfidenceBadge c={a.confidence} />
              <SurfaceDot s={a.context?.surface} />
              <Badge>{a.context?.best_of === 5 ? "Best of 5" : "Best of 3"}</Badge>
              {a.context?.level && <Badge>{a.context.level}</Badge>}
              {a.context?.round && <Badge>{a.context.round}</Badge>}
              {a.context?.indoor && <Badge tone="violet">Indoor</Badge>}
              {a.context?.inferred && <Badge tone="warn">surface inferred</Badge>}
            </div>
            <div className="mt-5 grid grid-cols-[1fr_auto_1fr] items-end gap-4">
              <div>
                <div className={clsx("text-[22px] font-semibold leading-tight", p >= 0.5 ? "text-white" : "text-ink-300")}>{p1}</div>
                <div className={clsx("num mt-1 text-[44px] font-semibold leading-none", p >= 0.5 ? "text-ball" : "text-ink-400")}>{pct(p)}</div>
              </div>
              <div className="pb-3 text-[12px] text-ink-500">vs</div>
              <div className="text-right">
                <div className={clsx("text-[22px] font-semibold leading-tight", p < 0.5 ? "text-white" : "text-ink-300")}>{p2}</div>
                <div className={clsx("num mt-1 text-[44px] font-semibold leading-none", p < 0.5 ? "text-ball" : "text-ink-400")}>{pct(1 - p)}</div>
              </div>
            </div>
            <div className="mt-4">
              <ProbBar p={p} height={10} showPct={false} />
            </div>
            <p className="mt-4 text-[13.5px] leading-relaxed text-ink-300">
              Predicted winner: <span className="font-semibold text-white">{winner}</span>. {a.advantages?.[0] ? `${a.advantages[0].text}.` : ""}{" "}
              Model agreement {pct(a.model_agreement, 0)}; upset probability (the lower-ranked player wins) {pct(a.upset_probability)}.
            </p>
            {meta && <div className="mt-3 text-[11.5px] text-ink-500">{meta}</div>}
          </div>
          <div className="grid grid-cols-2 gap-3 self-start">
            <MiniStat label="Model agreement" value={pct(a.model_agreement, 0)} />
            <MiniStat label="Upset prob. (lower-ranked wins)" value={pct(a.upset_probability)} tone={a.upset_probability > 0.35 ? "warn" : undefined} />
            <MiniStat label="Expected sets" value={fx(a.sets?.expected_sets, 2)} />
            <MiniStat label="Deciding set" value={pct(a.sets?.p_decider)} />
            <MiniStat label="Expected games" value={fx(a.sets?.expected_games, 1)} />
            <MiniStat label="Competitiveness" value={pct(a.competitiveness, 0)} />
          </div>
        </div>
        {a.confidence_reasons?.length > 0 && (
          <div className="flex flex-wrap gap-x-5 gap-y-1 border-t border-ink-800 bg-ink-900/50 px-6 py-3 text-[12px] text-warn">
            <AlertTriangle size={14} className="mt-0.5" />
            {a.confidence_reasons.map((r: string) => (
              <span key={r}>{r}</span>
            ))}
          </div>
        )}
      </div>

      <div className="grid gap-5 lg:grid-cols-2">
        <Panel title="Why — factor attribution" subtitle={`Log-odds contribution toward ${p1} (positive) or ${p2} (negative), LightGBM SHAP values grouped by theme`}>
          {groups.length ? (
            <HBar data={groups.map((g: any) => ({ name: g.group, value: g.log_odds }))} valueFmt={(v) => v.toFixed(2)} />
          ) : (
            <div className="text-[12.5px] text-ink-400">No material factor contributions.</div>
          )}
          <ul className="mt-3 space-y-1.5">
            {(a.advantages ?? []).map((ad: any) => (
              <li key={ad.factor} className="flex gap-2 text-[12.5px] text-ink-300">
                <span className={clsx("mt-1.5 h-1.5 w-1.5 shrink-0 rounded-full", ad.favours === "p1" ? "bg-ball" : "bg-cyan")} />
                {ad.text}
              </li>
            ))}
          </ul>
        </Panel>
        <Panel title="Independent models" subtitle="Each model's probability for the first-named player; the ensemble weighs them by context">
          <div className="space-y-2">
            {comps.map(({ k, v }) => (
              <div key={k} className="grid grid-cols-[150px_1fr_56px] items-center gap-3">
                <span className={clsx("truncate text-[12.5px]", k === "ensemble" ? "font-semibold text-ball" : "text-ink-300")}>{MODEL_LABEL[k] ?? k}</span>
                <div className="relative h-2 rounded-full bg-ink-800">
                  <div className="absolute inset-y-0 left-1/2 w-px bg-ink-600" />
                  <div className={clsx("absolute top-1/2 h-3 w-3 -translate-x-1/2 -translate-y-1/2 rounded-full border-2 border-ink-950", k === "ensemble" ? "bg-ball" : "bg-cyan")} style={{ left: `${v * 100}%` }} />
                </div>
                <span className="num text-right text-[12px] text-ink-200">{pct(v)}</span>
              </div>
            ))}
          </div>
          <div className="mt-4 grid grid-cols-2 gap-2 text-[12px]">
            <KV k="Model spread (logit s.d.)" v={fx(a.model_spread_logit, 2)} />
            <KV k="Bayesian posterior s.d." v={fx(a.bayes_logit_sd, 2)} />
            <KV k="Elo difference" v={signed(a.summary?.elo_diff, 0)} />
            <KV k="Surface-adj. Elo diff." v={signed(a.summary?.surface_adjusted_elo_diff, 0)} />
          </div>
        </Panel>
      </div>

      <div className="grid gap-5 lg:grid-cols-[1.4fr_1fr]">
        <Panel title="Statistical comparison" subtitle="Point-in-time, time-decayed (1-year half-life), opponent-adjusted where noted">
          <table className="data">
            <thead>
              <tr>
                <th>Metric</th>
                <th className="text-right">{p1}</th>
                <th className="text-right">{p2}</th>
              </tr>
            </thead>
            <tbody>
              {(a.stats ?? []).map((s: any) => (
                <tr key={s.stat}>
                  <td className="text-ink-300">{s.stat}</td>
                  <td className={clsx("num text-right", s.edge === "p1" ? "text-ball" : "text-ink-200")}>{s.p1}</td>
                  <td className={clsx("num text-right", s.edge === "p2" ? "text-ball" : "text-ink-200")}>{s.p2}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </Panel>
        <div className="space-y-5">
          <Panel title="Matchup & style" subtitle="Serve / return percentiles among active tour players">
            {(["p1", "p2"] as const).map((side) => {
              const s = a.styles?.[side];
              return (
                <div key={side} className="mb-3 last:mb-0">
                  <div className="flex items-baseline justify-between">
                    <span className="text-[13px] font-medium text-white">{side === "p1" ? p1 : p2}</span>
                    <Badge tone={s?.reliable ? "violet" : "muted"}>{s?.label ?? "—"}</Badge>
                  </div>
                  <div className="mt-2 grid grid-cols-3 gap-2">
                    {[
                      ["Serve", s?.serve_pct],
                      ["Return", s?.return_pct],
                      ["Aces", s?.ace_pct],
                    ].map(([l, v]) => (
                      <div key={l as string}>
                        <div className="text-[10.5px] text-ink-500">{l}</div>
                        <div className="mt-1 h-1.5 rounded-full bg-ink-800">
                          <div className="h-full rounded-full bg-violet" style={{ width: `${((v as number) ?? 0) * 100}%` }} />
                        </div>
                        <div className="num mt-0.5 text-[11px] text-ink-300">{v == null ? "—" : `${Math.round((v as number) * 100)}th`}</div>
                      </div>
                    ))}
                  </div>
                </div>
              );
            })}
            <div className="mt-3 border-t border-ink-800 pt-3 text-[12px] text-ink-300">
              Serve-point win probability (Markov inputs): {p1} <span className="num text-white">{pct(a.summary?.p1_serve_point_prob)}</span> · {p2}{" "}
              <span className="num text-white">{pct(a.summary?.p2_serve_point_prob)}</span>. Hold rates {pct(a.sets?.p1_hold)} / {pct(a.sets?.p2_hold)}.
            </div>
          </Panel>
          <Panel title="Head-to-head">
            <div className="flex items-baseline justify-between">
              <span className="num text-[28px] font-semibold text-white">
                {a.h2h?.p1_wins}–{a.h2h?.p2_wins}
              </span>
              <span className="text-[12px] text-ink-400">
                {a.h2h?.meetings} meetings · on {a.context?.surface}: {a.h2h?.p1_surface_wins}–{(a.h2h?.surface_meetings ?? 0) - (a.h2h?.p1_surface_wins ?? 0)}
              </span>
            </div>
            <div className="mt-2 text-[12px] text-ink-400">
              Wins vs rating expectation: <span className="num text-ink-200">{signed(a.h2h?.vs_expectation, 2)}</span> (for {p1})
            </div>
            <p className="mt-2 flex gap-1.5 text-[11.5px] leading-relaxed text-ink-500">
              <Info size={13} className="mt-0.5 shrink-0" /> {a.h2h?.note}
            </p>
          </Panel>
        </div>
      </div>

      <div className="grid gap-5 lg:grid-cols-2">
        <Panel title="Set & format outlook" subtitle="Exact hierarchical Markov model (point → game → set → match)">
          {a.sets?.sets_dist && <SetsChart dist={a.sets.sets_dist} />}
          <div className="mt-2 grid grid-cols-2 gap-x-6 text-[12px]">
            <KV k="Straight sets" v={pct(a.sets?.p_straight_sets)} />
            <KV k="Tiebreak in a set" v={pct(a.sets?.p_tiebreak_in_set)} />
            <KV k={`${p1} wins a set`} v={pct(a.sets?.p1_set)} />
            <KV k="Expected total games" v={fx(a.sets?.expected_games, 1)} />
          </div>
        </Panel>
        <Panel title="External & situational factors" subtitle="Only facts derived from data we hold — nothing inferred without evidence">
          <ul className="space-y-2">
            {(a.external_factors ?? []).map((f: string) => (
              <li key={f} className="flex gap-2 text-[12.5px] leading-relaxed text-ink-300">
                <span className="mt-1.5 h-1.5 w-1.5 shrink-0 rounded-full bg-ink-500" />
                {f}
              </li>
            ))}
          </ul>
        </Panel>
      </div>
    </div>
  );
}

function MiniStat({ label, value, tone }: { label: string; value: React.ReactNode; tone?: "warn" }) {
  return (
    <div className="rounded-xl border border-ink-800 bg-ink-900/60 px-3 py-2.5">
      <div className="text-[10.5px] uppercase tracking-wider text-ink-500">{label}</div>
      <div className={clsx("num mt-1 text-[18px] font-semibold", tone === "warn" ? "text-warn" : "text-white")}>{value}</div>
    </div>
  );
}
