"use client";

import clsx from "clsx";
import Link from "next/link";
import { RatingChart, TrendChart } from "@/components/charts";
import { Badge, ErrorBox, KV, Panel, Skeleton, Stat, SurfaceDot } from "@/components/ui";
import { SURFACE_COLOR, fmtDate, pct, signed, useApi } from "@/lib/api";

const AVAIL_LABEL: Record<string, string> = {
  retired: "Retired in match",
  walkover: "Walkover given",
  layoff_return: "Return from layoff",
  news_injury: "Injury / illness",
  news_withdrawal: "Withdrawal",
  news_return: "Comeback",
};

/* eslint-disable @typescript-eslint/no-explicit-any */

export function PlayerView({ id }: { id: string }) {
  const { data, error, loading } = useApi<any>(`/players/${id}`);
  if (error) return <ErrorBox error={error} />;
  if (loading || !data) return <Skeleton h={600} />;
  const p = data.player;
  const s = data.state;
  const refDay = data.as_of ? new Date(data.as_of).getTime() : null;
  const age = p.dob && refDay ? ((refDay - new Date(p.dob).getTime()) / 3.15576e10).toFixed(1) : null;
  const hard = s?.by_surface?.Hard;
  const splits: Record<string, { w: number; l: number; tw: number; tl: number }> = {};
  for (const r of data.surface_splits) {
    splits[r.surface] ??= { w: 0, l: 0, tw: 0, tl: 0 };
    splits[r.surface].w += r.wins;
    splits[r.surface].l += r.losses;
    if (r.tour_level) {
      splits[r.surface].tw += r.wins;
      splits[r.surface].tl += r.losses;
    }
  }
  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <div className="label text-ball">Player Intelligence · {p.tour?.toUpperCase()}</div>
          <h1 className="mt-1 text-[30px] font-semibold tracking-tight text-white">{p.full_name}</h1>
          <div className="mt-1 flex flex-wrap items-center gap-2 text-[13px] text-ink-400">
            {p.ioc && <span>{p.ioc}</span>}
            {p.hand && <span>· {p.hand === "L" ? "Left-handed" : "Right-handed"}</span>}
            {age && <span>· age {age}</span>}
            {p.height_cm && <span>· {Math.round(p.height_cm)} cm</span>}
            {data.style && <Badge tone={data.style.reliable ? "violet" : "muted"}>{data.style.label}</Badge>}
          </div>
        </div>
        <div className="text-right text-[11.5px] text-ink-500">ratings as of {fmtDate(data.as_of)} · identity: {p.resolution}</div>
      </div>

      {s ? (
        <div className="grid grid-cols-2 gap-4 md:grid-cols-3 xl:grid-cols-6">
          <Stat label="Elo" value={Math.round(s.elo)} tone="ball" sub={`${s.elo_n} rated matches`} />
          {(["Hard", "Clay", "Grass"] as const).map((sf) => (
            <Stat key={sf} label={`${sf} Elo`} value={Math.round(s.surface_elo[sf])} sub={`${s.surface_n[sf]} matches`} />
          ))}
          <Stat label="Glicko" value={Math.round(s.glicko)} sub={`± ${Math.round(s.glicko_rd)} RD`} tone="cyan" />
          <Stat label="Official rank" value={s.rank ? Math.round(s.rank) : "—"} sub={s.rank_points ? `${Math.round(s.rank_points)} pts (last seen)` : "not available"} />
        </div>
      ) : (
        <div className="panel px-5 py-4 text-[13px] text-ink-400">No current rating snapshot (inactive for 3+ years).</div>
      )}

      <div className="grid gap-5 xl:grid-cols-[1.6fr_1fr]">
        <Panel title="Elo progression" subtitle="Overall Elo (line) with surface-specific ratings at each match (dots)">
          {data.rating_history.length ? <RatingChart data={data.rating_history} /> : <p className="text-ink-400">No history.</p>}
        </Panel>
        <Panel title="Current form & profile" subtitle="Time-decayed, opponent-adjusted (hard-court view)">
          {hard ? (
            <div>
              <KV k="Win rate, last 10" v={pct(hard.form10, 0)} />
              <KV k="Wins above Elo expectation (90d)" v={signed(hard.poe90, 2)} />
              <KV k="Elo change (90d)" v={signed(hard.elo_delta90, 0)} />
              <KV k="Serve pts vs expectation /100" v={signed(hard.sv_rel * 100, 1)} />
              <KV k="Return pts vs expectation /100" v={signed(hard.rt_rel * 100, 1)} />
              <KV k="Ace rate / DF rate" v={`${pct(hard.ace_rate)} / ${pct(hard.df_rate)}`} />
              <KV k="1st in / 1st won / 2nd won" v={`${pct(hard.first_in, 0)} / ${pct(hard.first_won, 0)} / ${pct(hard.second_won, 0)}`} />
              <KV k="BP saved / converted" v={`${pct(hard.bp_saved, 0)} / ${pct(hard.bp_conv, 0)}`} />
              <KV k="Tiebreaks / deciding sets (shrunk)" v={`${pct(hard.tb_rate, 0)} / ${pct(hard.dec_rate, 0)}`} />
              <KV k="Perf. as favourite / underdog" v={`${signed(hard.fav_poe, 3)} / ${signed(hard.dog_poe, 3)}`} />
              <KV k="Match-to-match volatility (TPW s.d.)" v={hard.tpw_vol ? pct(hard.tpw_vol, 1) : "—"} />
              <KV k="Days since last match" v={hard.days_since} />
            </div>
          ) : (
            <p className="text-ink-400">—</p>
          )}
          {data.style && (
            <p className="mt-3 text-[11.5px] text-ink-500">
              Style from serve {Math.round(data.style.serve_pct * 100)}th / return {Math.round(data.style.return_pct * 100)}th percentile among active tour players. No shot-level (charting) data is used.
            </p>
          )}
        </Panel>
      </div>

      <div className="grid gap-5 lg:grid-cols-[1fr_1.4fr]">
        <Panel title="Surface record" subtitle="All levels (tour-level in brackets)">
          <div className="space-y-3">
            {Object.entries(splits).map(([sf, v]) => {
              const wr = v.w / Math.max(1, v.w + v.l);
              return (
                <div key={sf}>
                  <div className="flex justify-between text-[12.5px]">
                    <SurfaceDot s={sf} />
                    <span className="num text-ink-300">
                      {v.w}–{v.l} <span className="text-ink-500">({v.tw}–{v.tl})</span> · <span className="text-white">{pct(wr, 0)}</span>
                    </span>
                  </div>
                  <div className="mt-1 h-1.5 rounded-full bg-ink-800">
                    <div className="h-full rounded-full" style={{ width: `${wr * 100}%`, background: SURFACE_COLOR[sf] }} />
                  </div>
                </div>
              );
            })}
          </div>
        </Panel>
        <Panel title="Serve & return by season" subtitle="Raw season aggregates from match statistics">
          {data.yearly.length ? (
            <TrendChart
              rows={data.yearly}
              keys={[
                { key: "serve_pts_won", label: "Serve pts won" },
                { key: "return_pts_won", label: "Return pts won" },
                { key: "win_rate", label: "Win rate" },
              ]}
            />
          ) : (
            <p className="text-ink-400">No match statistics available.</p>
          )}
        </Panel>
      </div>

      <Panel title="Availability & injury history" subtitle="Retirements, walkovers and layoffs from match records; injury/withdrawal reports from the news (last 60 events)">
        {data.availability_events?.length ? (
          <table className="data">
            <thead>
              <tr>
                <th>Date</th>
                <th>Event</th>
                <th>Detail</th>
                <th>Source</th>
              </tr>
            </thead>
            <tbody>
              {data.availability_events.map((e: any, i: number) => (
                <tr key={i}>
                  <td className="num whitespace-nowrap text-ink-400">{e.event_date}</td>
                  <td className="whitespace-nowrap">
                    <Badge tone={e.event_type === "news_return" ? "up" : e.event_type === "layoff_return" ? "muted" : "warn"}>
                      {AVAIL_LABEL[e.event_type] ?? e.event_type}
                      {e.body_part ? ` · ${e.body_part}` : ""}
                    </Badge>
                  </td>
                  <td className="text-[12px] text-ink-300">
                    {e.source_ref?.startsWith("http") ? (
                      <a href={e.source_ref} target="_blank" rel="noreferrer" className="hover:text-white">{e.detail}</a>
                    ) : (
                      e.detail
                    )}
                  </td>
                  <td className="text-ink-500">{e.source === "match_records" ? "match records" : e.source}</td>
                </tr>
              ))}
            </tbody>
          </table>
        ) : (
          <p className="text-ink-400">No retirements, walkovers, layoffs or injury reports on record.</p>
        )}
      </Panel>

      <Panel title="Recent matches">
        <table className="data">
          <thead>
            <tr>
              <th>Date</th>
              <th>Tournament</th>
              <th>Round</th>
              <th>Opponent</th>
              <th>Result</th>
              <th>Score</th>
            </tr>
          </thead>
          <tbody>
            {data.recent_matches.map((m: any) => (
              <tr key={m.id}>
                <td className="num text-ink-400">{fmtDate(m.match_date)}</td>
                <td className="text-ink-200">
                  {m.tourney_name} <span className="text-[11px] text-ink-500">{m.level_group}</span>
                </td>
                <td className="text-ink-400">{m.round}</td>
                <td>
                  <Link href={`/players/${m.opponent_id}`} className="hover:text-ball">
                    {m.opponent}
                  </Link>
                  {m.opponent_rank && <span className="num ml-1.5 text-[11px] text-ink-500">#{Math.round(m.opponent_rank)}</span>}
                </td>
                <td>
                  <span className={clsx("text-[12px] font-semibold", m.won ? "text-up" : "text-down")}>{m.won ? "W" : "L"}</span>
                </td>
                <td className="num text-ink-300">{m.score}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </Panel>
    </div>
  );
}
