"use client";

import Link from "next/link";
import { ArrowUpRight } from "lucide-react";
import { Badge, ConfidenceBadge, Empty, ErrorBox, PageHeader, Panel, ProbBar, Skeleton, Stat, SurfaceDot } from "@/components/ui";
import { fmtDate, fmtTime, fx, pct, useApi } from "@/lib/api";

/* eslint-disable @typescript-eslint/no-explicit-any */

export default function CommandCenter() {
  const { data, error, loading } = useApi<any>("/overview");
  if (error) return <ErrorBox error={error} />;
  if (loading || !data)
    return (
      <div className="space-y-4">
        <Skeleton h={60} />
        <div className="grid grid-cols-4 gap-4">{[0, 1, 2, 3].map((i) => <Skeleton key={i} h={92} />)}</div>
        <Skeleton h={320} />
      </div>
    );
  const atp = data.backtest?.atp;
  const wta = data.backtest?.wta;
  const live = data.live;
  return (
    <div>
      <PageHeader
        kicker="Command Center"
        title="Today on tour"
        desc="Every discovered ATP/WTA singles fixture is forecast by 14 independently validated models and a context-aware ensemble. Figures below are real walk-forward results — no sample data."
      />
      <div className="grid grid-cols-2 gap-4 lg:grid-cols-4">
        <Stat label="Upcoming forecasts" value={data.upcoming_count} sub={`${data.today.length} in the next 30 h`} tone="ball" />
        <Stat
          label="ATP ensemble accuracy"
          value={atp?.ensemble ? pct(atp.ensemble.accuracy) : "—"}
          sub={atp?.ensemble ? `log loss ${fx(atp.ensemble.log_loss, 4)} · ${atp.ensemble.n.toLocaleString()} matches ${atp.eval_years[0]}–${atp.eval_years.at(-1)}` : "backtest pending"}
        />
        <Stat
          label="WTA ensemble accuracy"
          value={wta?.ensemble ? pct(wta.ensemble.accuracy) : "—"}
          sub={wta?.ensemble ? `log loss ${fx(wta.ensemble.log_loss, 4)} · ${wta.ensemble.n.toLocaleString()} matches ${wta.eval_years[0]}–${wta.eval_years.at(-1)}` : "backtest pending"}
        />
        <Stat
          label="Live graded forecasts"
          value={live?.overall?.n ?? 0}
          sub={live?.overall?.n ? `accuracy ${pct(live.overall.accuracy)} · log loss ${fx(live.overall.log_loss, 3)}` : "grows as discovered matches finish"}
          tone="cyan"
        />
      </div>

      <div className="mt-5 grid gap-5 xl:grid-cols-[1.55fr_1fr]">
        <Panel
          title="Next 30 hours"
          subtitle="Latest forecast for each scheduled match"
          right={
            <Link href="/matches" className="flex items-center gap-1 text-[12px] text-ink-400 hover:text-ball">
              All matches <ArrowUpRight size={13} />
            </Link>
          }
        >
          {data.today.length === 0 ? (
            <Empty title="No scheduled singles matches in the next 30 hours">
              The discovery job polls ESPN&apos;s scoreboard for the next 10 days. In the off-season (late November – late December) there are no tour matches; forecasts appear automatically when draws are published.
              You can still run any head-to-head in the <Link className="text-ball underline" href="/matches?tab=simulator">matchup simulator</Link>.
            </Empty>
          ) : (
            <div className="divide-y divide-ink-800">
              {data.today.map((m: any) => (
                <MatchRow key={m.match_id} m={m} />
              ))}
            </div>
          )}
        </Panel>
        <div className="space-y-5">
          <Panel title="Highest-confidence forecasts">
            {data.top_confidence.length === 0 ? (
              <p className="text-[12.5px] text-ink-400">No high-confidence forecasts in the current window.</p>
            ) : (
              <div className="divide-y divide-ink-800">
                {data.top_confidence.map((m: any) => (
                  <MatchRow key={m.match_id} m={m} compact />
                ))}
              </div>
            )}
          </Panel>
          <Panel title="Most competitive matchups" subtitle="Closest to 50/50">
            {data.closest.length === 0 ? (
              <p className="text-[12.5px] text-ink-400">None scheduled.</p>
            ) : (
              <div className="divide-y divide-ink-800">
                {data.closest.map((m: any) => (
                  <MatchRow key={m.match_id} m={m} compact />
                ))}
              </div>
            )}
          </Panel>
        </div>
      </div>

      <div className="mt-5 grid gap-5 lg:grid-cols-3">
        <Panel title="Live tournament overview" subtitle="From the discovery feed (last 7 days onward)" className="lg:col-span-2">
          {data.tournaments.length === 0 ? (
            <p className="text-[12.5px] text-ink-400">No active tournaments in the discovery window.</p>
          ) : (
            <table className="data">
              <thead>
                <tr>
                  <th>Tournament</th>
                  <th>Tour</th>
                  <th>Surface</th>
                  <th>Dates</th>
                  <th className="text-right">Matches</th>
                  <th className="text-right">Finished</th>
                </tr>
              </thead>
              <tbody>
                {data.tournaments.map((t: any) => (
                  <tr key={t.tour + t.tournament}>
                    <td className="text-white">{t.tournament}</td>
                    <td className="uppercase text-ink-400">{t.tour}</td>
                    <td><SurfaceDot s={t.surface} /></td>
                    <td className="num text-ink-300">{fmtDate(t.start)} – {fmtDate(t.last)}</td>
                    <td className="num text-right">{t.matches}</td>
                    <td className="num text-right">{t.finished}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
        </Panel>
        <Panel title="Recent model performance" subtitle="Walk-forward, out-of-sample">
          {(["atp", "wta"] as const).map((t) => {
            const b = data.backtest?.[t];
            if (!b) return null;
            return (
              <div key={t} className="mb-4 last:mb-0">
                <div className="label mb-1.5">{t.toUpperCase()} log loss by season</div>
                {b.recent_years.map((y: any) => (
                  <div key={y.year} className="num flex justify-between border-b border-ink-800 py-1 text-[12.5px]">
                    <span className="text-ink-400">{y.year}</span>
                    <span>
                      <span className="text-ball">{fx(y.ensemble, 4)}</span>
                      <span className="text-ink-500"> vs Elo {fx(y.elo, 4)} · rank {fx(y.rank, 4)}</span>
                    </span>
                  </div>
                ))}
              </div>
            );
          })}
          <Link href="/lab" className="mt-2 inline-flex items-center gap-1 text-[12px] text-ink-400 hover:text-ball">
            Open Model Lab <ArrowUpRight size={13} />
          </Link>
        </Panel>
      </div>
    </div>
  );
}

export function MatchRow({ m, compact }: { m: any; compact?: boolean }) {
  return (
    <Link href={`/matches/${m.match_id}`} className="group block py-3 first:pt-0 last:pb-0">
      <div className="mb-1.5 flex flex-wrap items-center gap-2 text-[11.5px] text-ink-400">
        <Badge>{m.tour}</Badge>
        <span className="truncate">{m.tournament}</span>
        {!compact && <span>· {m.round}</span>}
        <SurfaceDot s={m.surface} />
        <span className="num ml-auto">{fmtTime(m.start_time_utc)}</span>
        <ConfidenceBadge c={m.confidence} />
      </div>
      <div className="transition-transform group-hover:translate-x-0.5">
        <ProbBar p={m.prob_p1} left={m.p1_name} right={m.p2_name} height={6} />
      </div>
    </Link>
  );
}
