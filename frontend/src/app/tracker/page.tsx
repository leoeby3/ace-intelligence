"use client";

import clsx from "clsx";
import Link from "next/link";
import { useMemo, useState } from "react";
import { CalibrationChart } from "@/components/charts";
import { Badge, ConfidenceBadge, Empty, ErrorBox, PageHeader, Panel, Skeleton, Stat, SurfaceDot, Tabs } from "@/components/ui";
import { fmtDate, fmtTime, fx, pct, useApi } from "@/lib/api";

/* eslint-disable @typescript-eslint/no-explicit-any */

export default function Tracker() {
  const { data, error, loading } = useApi<any>("/tracker?limit=300");
  const [view, setView] = useState<"live" | "backtest">("live");
  const [filter, setFilter] = useState<"all" | "graded" | "pending" | "misses">("all");

  const ledger = useMemo(() => {
    const rows = (data?.live_ledger ?? []) as any[];
    return rows.filter((r) => {
      if (filter === "graded") return r.outcome != null;
      if (filter === "pending") return r.outcome == null;
      if (filter === "misses") return r.outcome != null && (r.prob_p1 > 0.5) !== (r.outcome === 1);
      return true;
    });
  }, [data, filter]);

  if (error) return <ErrorBox error={error} />;
  if (loading || !data) return <Skeleton h={600} />;
  const lr = data.live_report;
  const graded = lr?.n !== 0 && lr?.overall;

  return (
    <div className="space-y-5">
      <PageHeader
        kicker="Prediction Tracker"
        title="Every forecast, graded"
        desc="Live forecasts are frozen with a timestamp before the match starts and graded automatically once the result is in. The backtest view shows the same scoring on historical out-of-sample forecasts."
        right={<Tabs value={view} onChange={setView} items={[{ value: "live", label: "Live ledger" }, { value: "backtest", label: "Backtest" }]} />}
      />

      {view === "live" && (
        <>
          <div className="grid grid-cols-2 gap-4 md:grid-cols-4 xl:grid-cols-6">
            <Stat label="Forecasts logged" value={data.live_ledger.length} sub="latest pre-match per match" />
            <Stat label="Graded" value={graded ? lr.overall.n : 0} />
            <Stat label="Accuracy" value={graded ? pct(lr.overall.accuracy) : "—"} tone="ball" />
            <Stat label="Log loss" value={graded ? fx(lr.overall.log_loss, 4) : "—"} />
            <Stat label="Brier" value={graded ? fx(lr.overall.brier, 4) : "—"} />
            <Stat
              label="Drift check"
              value={graded ? Object.values(lr.drift as Record<string, any>).map((d) => d.status).join(" / ") || "—" : "—"}
              tone={graded && Object.values(lr.drift as Record<string, any>).some((d) => d.status === "drift") ? "down" : "up"}
              sub="live vs backtest log loss (t-test)"
            />
          </div>
          {!graded && (
            <div className="panel px-5 py-4 text-[13px] text-ink-300">
              {lr?.message ?? "No graded live predictions yet."} Live performance will populate as forecast matches finish; until then, judge the system by the out-of-sample backtest.
            </div>
          )}
          <div className={clsx("grid gap-5", graded && "xl:grid-cols-[1fr_360px]")}>
            <Panel
              title="Ledger"
              right={<Tabs value={filter} onChange={setFilter} items={[{ value: "all", label: "All" }, { value: "graded", label: "Graded" }, { value: "pending", label: "Pending" }, { value: "misses", label: "Misses" }]} />}
            >
              {ledger.length === 0 ? (
                <p className="text-[12.5px] text-ink-400">No forecasts in this view.</p>
              ) : (
                <table className="data">
                  <thead>
                    <tr>
                      <th>Forecast at</th>
                      <th>Match</th>
                      <th>Event</th>
                      <th className="text-right">P(pick)</th>
                      <th>Conf.</th>
                      <th>Result</th>
                    </tr>
                  </thead>
                  <tbody>
                    {ledger.map((r: any) => {
                      const pick1 = r.prob_p1 >= 0.5;
                      const pick = pick1 ? r.p1_name : r.p2_name;
                      const hit = r.outcome == null ? null : pick1 === (r.outcome === 1);
                      return (
                        <tr key={r.upcoming_id}>
                          <td className="num text-[11.5px] text-ink-400">{fmtTime(r.created_at)}</td>
                          <td>
                            <Link href={`/matches/${r.upcoming_id}`} className="hover:text-ball">
                              <span className={clsx(pick1 ? "text-white" : "text-ink-300")}>{r.p1_name}</span>
                              <span className="text-ink-500"> v </span>
                              <span className={clsx(!pick1 ? "text-white" : "text-ink-300")}>{r.p2_name}</span>
                            </Link>
                          </td>
                          <td className="text-[12px] text-ink-400">
                            <span className="mr-1.5 uppercase">{r.tour}</span>
                            {r.tournament} · {r.round} <SurfaceDot s={r.surface} />
                          </td>
                          <td className="num text-right">
                            <span className="text-ink-400">{pick} </span>
                            {pct(Math.max(r.prob_p1, 1 - r.prob_p1), 0)}
                          </td>
                          <td><ConfidenceBadge c={r.confidence} /></td>
                          <td>
                            {hit == null ? <Badge>pending</Badge> : <Badge tone={hit ? "up" : "down"}>{hit ? "hit" : "miss"}</Badge>}
                            {r.score && <span className="num ml-2 text-[11px] text-ink-500">{r.score}</span>}
                          </td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              )}
            </Panel>
            {graded && (
              <div className="space-y-5">
                <Panel title="Live calibration">
                  <CalibrationChart bins={lr.calibration} height={240} />
                </Panel>
                <Panel title="By confidence">
                  {Object.entries(lr.by_confidence as Record<string, any>).map(([k, m]) => (
                    <div key={k} className="flex justify-between border-b border-ink-800 py-1.5 text-[12.5px] last:border-0">
                      <ConfidenceBadge c={k} />
                      <span className="num text-ink-300">{pct(m.accuracy)} · n={m.n}</span>
                    </div>
                  ))}
                </Panel>
              </div>
            )}
          </div>
        </>
      )}

      {view === "backtest" && <BacktestView data={data} />}
    </div>
  );
}

function BacktestView({ data }: { data: any }) {
  const rows = data.backtest_recent as any[];
  if (!rows.length) return <Empty title="No backtest predictions">Run the walk-forward backtest first.</Empty>;
  const hits = rows.filter((r) => r.prob_winner > 0.5).length;
  const priced = rows.filter((r) => r.market_prob_winner != null);
  const mkHits = priced.filter((r) => r.market_prob_winner > 0.5).length;
  const ll = -rows.reduce((a, r) => a + Math.log(Math.min(Math.max(r.prob_winner, 1e-4), 1 - 1e-4)), 0) / rows.length;
  return (
    <>
      <div className="grid grid-cols-2 gap-4 md:grid-cols-4">
        <Stat label="Most recent forecasts" value={rows.length} sub={`${fmtDate(rows[rows.length - 1].match_date)} – ${fmtDate(rows[0].match_date)}`} />
        <Stat label="Accuracy" value={pct(hits / rows.length)} tone="ball" />
        <Stat label="Log loss" value={fx(ll, 4)} />
        <Stat label="Market accuracy (same rows)" value={priced.length ? pct(mkHits / priced.length) : "—"} tone="cyan" sub={`${priced.length} priced`} />
      </div>
      <Panel title="Latest out-of-sample forecasts" subtitle="Ensemble probability given to the eventual winner, made by a model trained only on earlier seasons.">
        <table className="data">
          <thead>
            <tr>
              <th>Date</th>
              <th>Event</th>
              <th>Winner</th>
              <th>Loser</th>
              <th className="text-right">Model P(winner)</th>
              <th className="text-right">Market</th>
            </tr>
          </thead>
          <tbody>
            {rows.map((r: any, i: number) => (
              <tr key={i}>
                <td className="num text-ink-400">{fmtDate(r.match_date)}</td>
                <td className="text-[12px] text-ink-400">
                  <span className="mr-1.5 uppercase">{r.tour}</span>
                  {r.tourney_name} · {r.round} <SurfaceDot s={r.surface} />
                </td>
                <td className="text-white">{r.winner}</td>
                <td className="text-ink-400">{r.loser}</td>
                <td className={clsx("num text-right", r.prob_winner > 0.5 ? "text-up" : "text-down")}>{pct(r.prob_winner, 0)}</td>
                <td className="num text-right text-ink-500">{r.market_prob_winner == null ? "—" : pct(r.market_prob_winner, 0)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </Panel>
      {Object.entries(data.backtest_summary as Record<string, any>).map(([t, s]) => (
        <Panel key={t} title={`${t.toUpperCase()} by confidence band`} subtitle={`Full out-of-sample window ${s.eval_years?.[0]}–${s.eval_years?.[s.eval_years.length - 1]}: are confident forecasts actually right more often?`}>
          <table className="data">
            <thead>
              <tr>
                <th>Model confidence</th>
                <th className="text-right">n</th>
                <th className="text-right">Accuracy</th>
                <th className="text-right">Log loss</th>
              </tr>
            </thead>
            <tbody>
              {(s.slices?.ensemble?.confidence ?? []).map((r: any) => (
                <tr key={r.key}>
                  <td>{r.key}</td>
                  <td className="num text-right text-ink-400">{r.n.toLocaleString()}</td>
                  <td className="num text-right">{pct(r.accuracy)}</td>
                  <td className="num text-right text-ink-300">{fx(r.log_loss, 4)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </Panel>
      ))}
    </>
  );
}
