"use client";

import clsx from "clsx";
import Link from "next/link";
import { useState } from "react";
import { Badge, ConfidenceBadge, Empty, ErrorBox, PageHeader, Panel, PlayerLink, Skeleton, SurfaceDot, Tabs } from "@/components/ui";
import { fmtDate, fmtTime, pct, useApi } from "@/lib/api";

/* eslint-disable @typescript-eslint/no-explicit-any */

type Sel = { kind: "live" | "history"; tour: string; id: string; name: string } | null;

const ROUNDS = ["R128", "R64", "R32", "R16", "RR", "QF", "SF", "BR", "F"];

export default function Tournaments() {
  const [tour, setTour] = useState<"all" | "atp" | "wta">("all");
  const [sel, setSel] = useState<Sel>(null);
  const { data, error, loading } = useApi<any>(`/tournaments${tour === "all" ? "" : `?tour=${tour}`}`);

  return (
    <div>
      <PageHeader
        kicker="Tournament Center"
        title="Draws, forecasts & results"
        desc="Live events come from the fixture feed and carry pre-match forecasts. Completed events show how the walk-forward ensemble (trained only on prior seasons) rated each match against the closing market."
        right={<Tabs value={tour} onChange={(v) => { setTour(v); setSel(null); }} items={[{ value: "all", label: "All" }, { value: "atp", label: "ATP" }, { value: "wta", label: "WTA" }]} />}
      />
      {error && <ErrorBox error={error} />}
      {loading && !data && <Skeleton h={400} />}
      {data && (
        <div className="grid gap-5 xl:grid-cols-[340px_1fr]">
          <div className="space-y-5">
            <Panel title="Current & upcoming" subtitle="From the fixture feed">
              {data.live.length === 0 ? (
                <p className="text-[12.5px] text-ink-400">No events in the fixture window (off-season, or discovery has not run yet).</p>
              ) : (
                <ul className="space-y-1">
                  {data.live.map((t: any) => (
                    <TItem
                      key={`${t.tour}-${t.tournament_external_id}`}
                      active={sel?.kind === "live" && sel.id === t.tournament_external_id}
                      onClick={() => setSel({ kind: "live", tour: t.tour, id: t.tournament_external_id, name: t.tournament })}
                      name={t.tournament}
                      tour={t.tour}
                      surface={t.surface}
                      meta={`${fmtDate(t.start)} · ${t.finished}/${t.matches} done`}
                    />
                  ))}
                </ul>
              )}
            </Panel>
            <Panel title="Recently completed" subtitle="Tour-level events, last 120 days of data">
              <ul className="max-h-[60vh] space-y-1 overflow-y-auto pr-1">
                {data.recent.map((t: any) => (
                  <TItem
                    key={`${t.tour}-${t.tourney_id}`}
                    active={sel?.kind === "history" && sel.id === t.tourney_id}
                    onClick={() => setSel({ kind: "history", tour: t.tour, id: t.tourney_id, name: t.tourney_name })}
                    name={t.tourney_name}
                    tour={t.tour}
                    surface={t.surface}
                    meta={`${fmtDate(t.start)} – ${fmtDate(t.last)} · ${t.level_group}`}
                  />
                ))}
              </ul>
            </Panel>
          </div>
          <div>
            {!sel && <Empty title="Select a tournament">Choose an event on the left to see its draw with model probabilities.</Empty>}
            {sel?.kind === "live" && <LiveDraw sel={sel} />}
            {sel?.kind === "history" && <HistoryDraw sel={sel} />}
          </div>
        </div>
      )}
    </div>
  );
}

function TItem({ name, tour, surface, meta, active, onClick }: { name: string; tour: string; surface?: string; meta: string; active: boolean; onClick: () => void }) {
  return (
    <li>
      <button onClick={onClick} className={clsx("w-full rounded-lg px-3 py-2 text-left transition", active ? "bg-ball/10 ring-1 ring-ball/40" : "hover:bg-ink-800")}>
        <div className="flex items-center justify-between gap-2">
          <span className="truncate text-[13px] font-medium text-white">{name}</span>
          <span className="text-[10px] uppercase text-ink-500">{tour}</span>
        </div>
        <div className="mt-0.5 flex items-center gap-2 text-[11px] text-ink-400">
          <SurfaceDot s={surface} />
          <span>{meta}</span>
        </div>
      </button>
    </li>
  );
}

function byRound<T extends { round: string }>(rows: T[]) {
  const g: Record<string, T[]> = {};
  for (const r of rows) (g[r.round] ??= []).push(r);
  return Object.entries(g).sort((a, b) => ROUNDS.indexOf(a[0]) - ROUNDS.indexOf(b[0]));
}

function LiveDraw({ sel }: { sel: NonNullable<Sel> }) {
  const { data, error, loading } = useApi<any>(`/tournaments/live/${sel.tour}/${encodeURIComponent(sel.id)}`);
  if (error) return <ErrorBox error={error} />;
  if (loading || !data) return <Skeleton h={400} />;
  return (
    <Panel title={sel.name} subtitle="Fixture feed with latest pre-match forecast per match">
      {byRound(data.matches).map(([round, ms]) => (
        <div key={round} className="mb-5">
          <div className="label mb-2">{round}</div>
          <div className="grid gap-2 md:grid-cols-2">
            {ms.map((m: any) => {
              const p = m.prob_p1 as number | null;
              return (
                <Link key={m.match_id} href={m.prob_p1 != null ? `/matches/${m.match_id}` : "#"} className="rounded-lg border border-ink-800 bg-ink-900/60 p-3 hover:border-ink-600">
                  <div className="mb-1.5 flex items-center justify-between text-[11px] text-ink-500">
                    <span>{fmtTime(m.start_time_utc)}</span>
                    <span className="flex items-center gap-1.5">
                      {m.confidence && <ConfidenceBadge c={m.confidence} />}
                      {m.status === "STATUS_FINAL" && <Badge>final</Badge>}
                    </span>
                  </div>
                  {[1, 2].map((side) => {
                    const prob = p == null ? null : side === 1 ? p : 1 - p;
                    const won = m.winner_side === side;
                    return (
                      <div key={side} className="flex items-center justify-between py-0.5 text-[13px]">
                        <span className={clsx(won ? "font-semibold text-white" : "text-ink-300")}>{side === 1 ? m.p1_name : m.p2_name}</span>
                        <span className={clsx("num", prob != null && prob >= 0.5 ? "text-ball" : "text-ink-400")}>{prob == null ? "—" : pct(prob, 0)}</span>
                      </div>
                    );
                  })}
                  {m.score && <div className="num mt-1 text-[11px] text-ink-500">{m.score}</div>}
                </Link>
              );
            })}
          </div>
        </div>
      ))}
    </Panel>
  );
}

function HistoryDraw({ sel }: { sel: NonNullable<Sel> }) {
  const { data, error, loading } = useApi<any>(`/tournaments/history/${sel.tour}/${encodeURIComponent(sel.id)}`);
  if (error) return <ErrorBox error={error} />;
  if (loading || !data) return <Skeleton h={400} />;
  const ms = data.matches as any[];
  const graded = ms.filter((m) => m.model_prob_winner != null);
  const correct = graded.filter((m) => m.model_prob_winner > 0.5).length;
  const mk = ms.filter((m) => m.market_prob_winner != null);
  const mkCorrect = mk.filter((m) => m.market_prob_winner > 0.5).length;
  return (
    <Panel
      title={sel.name}
      subtitle="Winner listed first. Model = walk-forward ensemble probability for the eventual winner; market = de-vigged closing price."
      right={
        <div className="text-right text-[11.5px] text-ink-400">
          {graded.length > 0 && <div>model picked {correct}/{graded.length} ({pct(correct / graded.length, 0)})</div>}
          {mk.length > 0 && <div>market picked {mkCorrect}/{mk.length} ({pct(mkCorrect / mk.length, 0)})</div>}
        </div>
      }
    >
      {graded.length === 0 && <p className="mb-3 text-[12px] text-warn">No backtest forecasts for this event (outside the evaluated window or not yet backtested).</p>}
      {byRound(ms).map(([round, rs]) => (
        <div key={round} className="mb-5">
          <div className="label mb-2">{round}</div>
          <table className="data">
            <tbody>
              {rs.map((m: any) => (
                <tr key={m.id}>
                  <td className="w-[38%]">
                    <PlayerLink id={m.winner_id} name={m.winner} />
                    {m.winner_rank && <span className="num ml-1.5 text-[11px] text-ink-500">#{Math.round(m.winner_rank)}</span>}
                  </td>
                  <td className="w-[30%] text-ink-400">
                    d. <PlayerLink id={m.loser_id} name={m.loser} />
                    {m.loser_rank && <span className="num ml-1.5 text-[11px] text-ink-500">#{Math.round(m.loser_rank)}</span>}
                  </td>
                  <td className="num text-ink-400">{m.score}</td>
                  <td className={clsx("num text-right", m.model_prob_winner == null ? "text-ink-600" : m.model_prob_winner > 0.5 ? "text-up" : "text-down")}>
                    {m.model_prob_winner == null ? "—" : pct(m.model_prob_winner, 0)}
                  </td>
                  <td className="num text-right text-ink-500">{m.market_prob_winner == null ? "—" : pct(m.market_prob_winner, 0)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ))}
    </Panel>
  );
}
