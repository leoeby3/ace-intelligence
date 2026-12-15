"use client";

import { Search } from "lucide-react";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { Suspense, useEffect, useMemo, useState } from "react";
import { MatchAnalysis } from "@/components/analysis";
import { Badge, ConfidenceBadge, Empty, ErrorBox, PageHeader, Panel, ProbBar, Select, Skeleton, SurfaceDot, Tabs } from "@/components/ui";
import { api, fmtTime, pct, useApi } from "@/lib/api";

/* eslint-disable @typescript-eslint/no-explicit-any */

export default function MatchesPage() {
  return (
    <Suspense fallback={<Skeleton h={400} />}>
      <Matches />
    </Suspense>
  );
}

function Matches() {
  const params = useSearchParams();
  const [tab, setTab] = useState<"forecasts" | "simulator">(params.get("tab") === "simulator" ? "simulator" : "forecasts");
  return (
    <div>
      <PageHeader
        kicker="Match Predictions"
        title={tab === "forecasts" ? "Every discovered match" : "Matchup simulator"}
        desc={
          tab === "forecasts"
            ? "Fixtures are discovered automatically; each forecast is stored immutably with the exact inputs and data cut-off used."
            : "Run the full production stack — all models, ensemble, Markov set model and explanations — for any two players on any surface. Simulations are not added to the prediction ledger."
        }
        right={
          <Tabs
            value={tab}
            onChange={setTab}
            items={[
              { value: "forecasts", label: "Forecasts" },
              { value: "simulator", label: "Matchup simulator" },
            ]}
          />
        }
      />
      {tab === "forecasts" ? <Forecasts /> : <Simulator />}
    </div>
  );
}

function Forecasts() {
  const [tour, setTour] = useState("");
  const [surface, setSurface] = useState("");
  const [status, setStatus] = useState("upcoming");
  const [sort, setSort] = useState("time");
  const [q, setQ] = useState("");
  const [tournament, setTournament] = useState("");
  const qs = new URLSearchParams({ status, sort, ...(tour && { tour }), ...(surface && { surface }), ...(tournament && { tournament }) });
  const { data, error, loading } = useApi<any>(`/matches?${qs.toString()}`);
  const rows = useMemo(() => {
    const ms = data?.matches ?? [];
    if (!q) return ms;
    const l = q.toLowerCase();
    return ms.filter((m: any) => `${m.p1_name} ${m.p2_name} ${m.tournament}`.toLowerCase().includes(l));
  }, [data, q]);
  return (
    <div className="space-y-5">
      <div className="panel flex flex-wrap items-center gap-2.5 px-4 py-3">
        <div className="flex items-center gap-2 rounded-lg border border-ink-700 bg-ink-900 px-2.5 py-1.5">
          <Search size={14} className="text-ink-500" />
          <input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Player or tournament" className="w-48 bg-transparent text-[12.5px] outline-none placeholder:text-ink-500" />
        </div>
        <Select value={tour} onChange={setTour} options={[{ value: "", label: "ATP + WTA" }, { value: "atp", label: "ATP" }, { value: "wta", label: "WTA" }]} />
        <Select value={surface} onChange={setSurface} options={[{ value: "", label: "All surfaces" }, { value: "Hard", label: "Hard" }, { value: "Clay", label: "Clay" }, { value: "Grass", label: "Grass" }]} />
        <Select value={tournament} onChange={setTournament} options={[{ value: "", label: "All tournaments" }, ...(data?.tournaments ?? []).map((t: string) => ({ value: t, label: t }))]} />
        <Select value={status} onChange={setStatus} options={[{ value: "upcoming", label: "Upcoming" }, { value: "finished", label: "Finished" }, { value: "all", label: "All" }]} />
        <Select value={sort} onChange={setSort} options={[{ value: "time", label: "Sort: start time" }, { value: "probability", label: "Sort: strongest favourite" }, { value: "upset", label: "Sort: upset risk" }]} />
        <span className="num ml-auto text-[12px] text-ink-400">{rows.length} matches</span>
      </div>
      {error && <ErrorBox error={error} />}
      {loading && <Skeleton h={300} />}
      {!loading && !error && rows.length === 0 && (
        <Empty title="No forecasts match these filters">
          Fixtures appear once ESPN publishes draws/order of play (the discovery window is the next 10 days). During the off-season there are no tour matches — try the matchup simulator.
          {data?.unpredicted?.length ? ` ${data.unpredicted.length} discovered fixtures could not be forecast because a player could not be matched to our database (e.g. debutants without history).` : ""}
        </Empty>
      )}
      {rows.length > 0 && (
        <div className="panel overflow-hidden">
          <table className="data">
            <thead>
              <tr>
                <th>Start</th>
                <th>Event</th>
                <th className="w-[38%]">Forecast</th>
                <th className="text-right" title="Probability that the lower-ranked player (by Elo when unranked) wins">Upset</th>
                <th className="text-right">Agree</th>
                <th className="text-right">Sets</th>
                <th>Conf.</th>
                <th>Result</th>
              </tr>
            </thead>
            <tbody>
              {rows.map((m: any) => (
                <tr key={m.match_id}>
                  <td className="num whitespace-nowrap text-ink-400">{fmtTime(m.start_time_utc)}</td>
                  <td>
                    <div className="flex items-center gap-1.5">
                      <Badge>{m.tour}</Badge>
                      <span className="truncate text-ink-200">{m.tournament}</span>
                    </div>
                    <div className="mt-0.5 flex gap-2 text-[11px] text-ink-500">
                      {m.round} <SurfaceDot s={m.surface} />
                    </div>
                  </td>
                  <td>
                    <Link href={`/matches/${m.match_id}`} className="block hover:opacity-90">
                      <ProbBar p={m.prob_p1} left={m.p1_name} right={m.p2_name} height={5} showPct />
                    </Link>
                  </td>
                  <td className="num text-right text-ink-300">{pct(m.upset_probability, 0)}</td>
                  <td className="num text-right text-ink-300">{pct(m.model_agreement, 0)}</td>
                  <td className="num text-right text-ink-300">{m.expected_sets ? Number(m.expected_sets).toFixed(1) : "—"}</td>
                  <td><ConfidenceBadge c={m.confidence} /></td>
                  <td className="text-[12px]">
                    {m.outcome == null ? (
                      <span className="text-ink-500">pending</span>
                    ) : (m.outcome === 1) === m.prob_p1 >= 0.5 ? (
                      <Badge tone="up">hit</Badge>
                    ) : (
                      <Badge tone="down">miss</Badge>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}

function PlayerPicker({ tour, value, onChange, label }: { tour: string; value: any; onChange: (p: any) => void; label: string }) {
  const [q, setQ] = useState("");
  const [opts, setOpts] = useState<any[]>([]);
  useEffect(() => {
    const t = setTimeout(() => {
      api<any[]>(`/players?tour=${tour}&limit=12${q ? `&q=${encodeURIComponent(q)}` : ""}`).then(setOpts).catch(() => setOpts([]));
    }, 200);
    return () => clearTimeout(t);
  }, [q, tour]);
  return (
    <div>
      <div className="label mb-1.5">{label}</div>
      <input
        value={value ? value.full_name : q}
        onChange={(e) => {
          onChange(null);
          setQ(e.target.value);
        }}
        placeholder="Search active players…"
        className="w-full rounded-lg border border-ink-700 bg-ink-900 px-3 py-2 text-[13px] outline-none focus:border-ball/50"
      />
      {!value && (
        <div className="mt-1 max-h-56 overflow-auto rounded-lg border border-ink-800 bg-ink-900">
          {opts.map((o) => (
            <button key={o.id} onClick={() => onChange(o)} className="flex w-full items-center justify-between px-3 py-1.5 text-left text-[12.5px] hover:bg-ink-800">
              <span>
                {o.full_name} <span className="text-ink-500">{o.ioc}</span>
              </span>
              <span className="num text-ink-400">Elo {Math.round(o.elo)}</span>
            </button>
          ))}
        </div>
      )}
    </div>
  );
}

function Simulator() {
  const [tour, setTour] = useState("atp");
  const [p1, setP1] = useState<any>(null);
  const [p2, setP2] = useState<any>(null);
  const [surface, setSurface] = useState("Hard");
  const [bo, setBo] = useState("3");
  const [level, setLevel] = useState("tour");
  const [indoor, setIndoor] = useState("false");
  const [res, setRes] = useState<any>(null);
  const [err, setErr] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const run = () => {
    if (!p1 || !p2) return;
    setBusy(true);
    setErr(null);
    api<any>("/matchup", {
      method: "POST",
      body: JSON.stringify({ tour, p1_id: p1.id, p2_id: p2.id, surface, best_of: Number(bo), level, indoor: indoor === "true" }),
    })
      .then(setRes)
      .catch((e) => setErr(e.message))
      .finally(() => setBusy(false));
  };
  return (
    <div className="space-y-5">
      <Panel title="Configure matchup">
        <div className="grid gap-4 lg:grid-cols-[110px_1fr_1fr]">
          <div>
            <div className="label mb-1.5">Tour</div>
            <Select value={tour} onChange={(v) => { setTour(v); setP1(null); setP2(null); setRes(null); if (v === "wta") setBo("3"); }} options={[{ value: "atp", label: "ATP" }, { value: "wta", label: "WTA" }]} className="w-full" />
          </div>
          <PlayerPicker tour={tour} value={p1} onChange={setP1} label="Player A" />
          <PlayerPicker tour={tour} value={p2} onChange={setP2} label="Player B" />
        </div>
        <div className="mt-4 flex flex-wrap items-end gap-3">
          <div>
            <div className="label mb-1.5">Surface</div>
            <Select value={surface} onChange={setSurface} options={["Hard", "Clay", "Grass"].map((s) => ({ value: s, label: s }))} />
          </div>
          <div>
            <div className="label mb-1.5">Format</div>
            <Select value={bo} onChange={setBo} options={[{ value: "3", label: "Best of 3" }, ...(tour === "atp" ? [{ value: "5", label: "Best of 5" }] : [])]} />
          </div>
          <div>
            <div className="label mb-1.5">Level</div>
            <Select value={level} onChange={setLevel} options={[{ value: "tour", label: "Tour (250/500)" }, { value: "masters", label: "Masters / 1000" }, { value: "slam", label: "Grand Slam" }, { value: "finals", label: "Finals" }]} />
          </div>
          <div>
            <div className="label mb-1.5">Conditions</div>
            <Select value={indoor} onChange={setIndoor} options={[{ value: "false", label: "Outdoor" }, { value: "true", label: "Indoor" }]} />
          </div>
          <button
            onClick={run}
            disabled={!p1 || !p2 || busy}
            className="ml-auto rounded-lg bg-ball px-5 py-2 text-[13px] font-semibold text-ink-950 transition-opacity disabled:opacity-40"
          >
            {busy ? "Simulating…" : "Run forecast"}
          </button>
        </div>
      </Panel>
      {err && <ErrorBox error={err} />}
      {res && (
        <MatchAnalysis
          a={res}
          p1={res.p1.name}
          p2={res.p2.name}
          components={res.components}
          meta={`Model v${res.model_version_id} · data through ${res.data_as_of} · generated ${fmtTime(res.generated_at)} · simulation (not stored)`}
        />
      )}
    </div>
  );
}
