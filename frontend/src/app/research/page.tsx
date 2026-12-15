"use client";

import clsx from "clsx";
import { ChevronDown, Send } from "lucide-react";
import { useMemo, useState } from "react";
import { TrendChart } from "@/components/charts";
import { Badge, Empty, ErrorBox, PageHeader, Panel, Skeleton, Tabs } from "@/components/ui";
import { api, fmtTime, pct, useApi } from "@/lib/api";

/* eslint-disable @typescript-eslint/no-explicit-any */

const EXAMPLES = [
  "Does head-to-head add value beyond ratings?",
  "Do left-handers have an edge?",
  "Does fatigue from long matches matter?",
  "Which matches are the models most uncertain about?",
  "Where are the models weakest?",
];

export default function Research() {
  const [tab, setTab] = useState<"findings" | "data">("findings");
  return (
    <div className="space-y-5">
      <PageHeader
        kicker="Research Center"
        title="Autonomous research programme"
        desc="Each study states a hypothesis, tests it on out-of-sample data with an explicit method and significance test, and records a conclusion, a recommendation and its limitations — including null results. Multiple-comparison control (Benjamini–Hochberg) is applied where many slices are scanned."
        right={<Tabs value={tab} onChange={setTab} items={[{ value: "findings", label: "Findings" }, { value: "data", label: "Data quality" }]} />}
      />
      {tab === "findings" ? <Findings /> : <DataQuality />}
    </div>
  );
}

function Findings() {
  const { data, error, loading } = useApi<any>("/research");
  const [q, setQ] = useState("");
  const [busy, setBusy] = useState(false);
  const [answer, setAnswer] = useState<any>(null);
  const [askErr, setAskErr] = useState<string | null>(null);

  const ask = async (question: string) => {
    if (!question.trim()) return;
    setQ(question);
    setBusy(true);
    setAskErr(null);
    setAnswer(null);
    try {
      setAnswer(await api("/research/ask", { method: "POST", body: JSON.stringify({ question }) }));
    } catch (e) {
      setAskErr((e as Error).message);
    } finally {
      setBusy(false);
    }
  };

  return (
    <>
      <Panel title="Ask the research agent" subtitle="Questions are routed to registered studies, which are re-run live on current data. Questions no study covers get an honest “not covered” answer.">
        <form
          onSubmit={(e) => {
            e.preventDefault();
            ask(q);
          }}
          className="flex gap-2"
        >
          <input value={q} onChange={(e) => setQ(e.target.value)} placeholder="e.g. Is recent form predictive beyond Elo?" className="flex-1 rounded-lg border border-ink-700 bg-ink-900 px-3 py-2 text-[13px] outline-none focus:border-ball/50" />
          <button disabled={busy} className="flex items-center gap-1.5 rounded-lg bg-ball px-4 py-2 text-[13px] font-semibold text-ink-950 disabled:opacity-50">
            <Send size={14} /> {busy ? "Running…" : "Ask"}
          </button>
        </form>
        <div className="mt-2 flex flex-wrap gap-1.5">
          {EXAMPLES.map((e) => (
            <button key={e} onClick={() => ask(e)} disabled={busy} className="rounded-md border border-ink-700 px-2 py-1 text-[11.5px] text-ink-300 hover:border-ink-500 hover:text-white">
              {e}
            </button>
          ))}
        </div>
        {askErr && <div className="mt-3"><ErrorBox error={askErr} /></div>}
        {busy && <Skeleton h={120} className="mt-4" />}
        {answer && (
          <div className="mt-4 space-y-3">
            {!answer.answered ? (
              <p className="rounded-lg bg-ink-900 p-3 text-[13px] text-ink-300">{answer.message}</p>
            ) : (
              answer.findings.map((f: any, i: number) => <FindingCard key={i} f={f} open />)
            )}
          </div>
        )}
      </Panel>

      {error && <ErrorBox error={error} />}
      {loading && !data && <Skeleton h={400} />}
      {data && (data.findings.length === 0 ? (
        <Empty title="No findings yet">Run <code className="num">ace research</code> to execute the study programme.</Empty>
      ) : (
        <div className="grid gap-4 xl:grid-cols-2">
          {data.findings.map((f: any) => (
            <FindingCard key={f.id} f={{ ...f, tour: f.result?.tour }} />
          ))}
        </div>
      ))}
    </>
  );
}

function FindingCard({ f, open: initial = false }: { f: any; open?: boolean }) {
  const [open, setOpen] = useState(initial);
  const result = { ...(f.result ?? {}) };
  delete result.tags;
  delete result.tour;
  const failed = "error" in result;
  return (
    <div className="panel p-4">
      <div className="flex items-start justify-between gap-3">
        <div>
          <div className="flex items-center gap-2">
            <span className="label">{String(f.study).split(":")[0].replaceAll("_", " ")}</span>
            {f.tour && <span className="text-[10px] uppercase text-ink-500">{f.tour}</span>}
            {f.created_at && <span className="text-[10.5px] text-ink-600">{fmtTime(f.created_at)}</span>}
          </div>
          <h3 className="mt-1 text-[14px] font-medium text-white">{f.question}</h3>
        </div>
        {failed ? <Badge tone="down">failed</Badge> : f.significant === true ? <Badge tone="up">significant</Badge> : f.significant === false ? <Badge>not significant</Badge> : <Badge tone="cyan">descriptive</Badge>}
      </div>
      <p className="mt-2 text-[13px] leading-relaxed text-ink-200">{f.conclusion}</p>
      {f.recommendation && (
        <p className="mt-2 text-[12.5px] text-ink-300">
          <span className="text-ball">Recommendation · </span>
          {f.recommendation}
        </p>
      )}
      <button onClick={() => setOpen(!open)} className="mt-3 flex items-center gap-1 text-[11.5px] text-ink-400 hover:text-white">
        <ChevronDown size={13} className={clsx("transition", open && "rotate-180")} /> method, evidence & limitations
      </button>
      {open && (
        <div className="mt-2 space-y-2 text-[12px]">
          {f.hypothesis && <p className="text-ink-300"><span className="text-ink-500">Hypothesis · </span>{f.hypothesis}</p>}
          {f.method && <p className="text-ink-300"><span className="text-ink-500">Method · </span>{f.method}</p>}
          {f.limitations && <p className="text-ink-300"><span className="text-ink-500">Limitations · </span>{f.limitations}</p>}
          <ResultView r={result} />
        </div>
      )}
    </div>
  );
}

function fmtVal(v: any): string {
  if (v == null) return "—";
  if (typeof v === "number") return Math.abs(v) < 1 && v !== 0 ? v.toFixed(4) : Number.isInteger(v) ? v.toLocaleString() : v.toFixed(3);
  if (typeof v === "boolean") return v ? "yes" : "no";
  if (typeof v === "string") return v;
  return JSON.stringify(v);
}

function ResultView({ r }: { r: Record<string, any> }) {
  const scalars = Object.entries(r).filter(([, v]) => v == null || typeof v !== "object");
  const tables = Object.entries(r).filter(([, v]) => Array.isArray(v) && v.length && typeof v[0] === "object");
  const objs = Object.entries(r).filter(([, v]) => v && typeof v === "object" && !Array.isArray(v));
  return (
    <div className="rounded-lg bg-ink-900 p-3">
      {scalars.length > 0 && (
        <div className="grid grid-cols-2 gap-x-6 gap-y-1">
          {scalars.map(([k, v]) => (
            <div key={k} className="flex justify-between gap-2">
              <span className="text-ink-500">{k.replaceAll("_", " ")}</span>
              <span className="num text-ink-200">{fmtVal(v)}</span>
            </div>
          ))}
        </div>
      )}
      {objs.map(([k, v]) => (
        <div key={k} className="mt-2">
          <div className="label mb-1">{k.replaceAll("_", " ")}</div>
          <div className="grid grid-cols-2 gap-x-6 gap-y-0.5">
            {Object.entries(v as Record<string, any>).map(([kk, vv]) => (
              <div key={kk} className="flex justify-between gap-2">
                <span className="text-ink-500">{kk.replaceAll("_", " ")}</span>
                <span className="num text-ink-200">{fmtVal(vv)}</span>
              </div>
            ))}
          </div>
        </div>
      ))}
      {tables.map(([k, rows]) => {
        const cols = Object.keys(rows[0]);
        return (
          <div key={k} className="mt-3 max-h-72 overflow-auto">
            <div className="label mb-1">{k.replaceAll("_", " ")}</div>
            <table className="data">
              <thead>
                <tr>{cols.map((c) => <th key={c}>{c.replaceAll("_", " ")}</th>)}</tr>
              </thead>
              <tbody>
                {(rows as any[]).slice(0, 40).map((row, i) => (
                  <tr key={i}>{cols.map((c) => <td key={c} className="num text-[11.5px]">{fmtVal(row[c])}</td>)}</tr>
                ))}
              </tbody>
            </table>
          </div>
        );
      })}
    </div>
  );
}

function DataQuality() {
  const { data, error, loading } = useApi<any>("/data-quality");
  const [tour, setTour] = useState<"atp" | "wta">("atp");
  const cov = useMemo(() => (data?.coverage ?? []).filter((r: any) => r.tour === tour && r.year >= 1991), [data, tour]);
  if (error) return <ErrorBox error={error} />;
  if (loading || !data) return <Skeleton h={500} />;
  return (
    <div className="space-y-5">
      <Panel
        title="Coverage of tour-level matches by season"
        subtitle="Share of matches with serve/return statistics, match duration and closing odds. Features degrade gracefully where coverage is missing."
        right={<Tabs value={tour} onChange={setTour} items={[{ value: "atp", label: "ATP" }, { value: "wta", label: "WTA" }]} />}
      >
        <TrendChart rows={cov} keys={[{ key: "stats_coverage", label: "Match stats" }, { key: "minutes_coverage", label: "Duration" }, { key: "odds_coverage", label: "Closing odds" }]} />
      </Panel>
      <div className="grid gap-5 xl:grid-cols-2">
        <Panel title="Validation report" subtitle={data.report ? `Latest canonical build · ${fmtTime(data.report.created_at)}` : undefined}>
          {data.report ? <ResultView r={data.report.report} /> : <p className="text-ink-400">No report.</p>}
        </Panel>
        <div className="space-y-5">
          <Panel title="Entity resolution" subtitle="How external player identities were matched to canonical players">
            <table className="data">
              <thead>
                <tr>
                  <th>Provider</th>
                  <th>Method</th>
                  <th className="text-right">Players</th>
                  <th className="text-right">Avg confidence</th>
                </tr>
              </thead>
              <tbody>
                {data.entity_resolution.map((r: any, i: number) => (
                  <tr key={i}>
                    <td>{r.provider}</td>
                    <td className="text-ink-300">{r.method}</td>
                    <td className="num text-right">{r.n.toLocaleString()}</td>
                    <td className="num text-right text-ink-400">{r.conf == null ? "—" : pct(r.conf, 0)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </Panel>
          <Panel title="Sources">
            <table className="data">
              <thead>
                <tr>
                  <th>Provider</th>
                  <th className="text-right">Files</th>
                  <th className="text-right">Size</th>
                  <th className="text-right">Last fetch</th>
                </tr>
              </thead>
              <tbody>
                {data.files.map((r: any) => (
                  <tr key={r.provider}>
                    <td>{r.provider}</td>
                    <td className="num text-right">{r.files}</td>
                    <td className="num text-right text-ink-400">{(r.bytes / 1e6).toFixed(1)} MB</td>
                    <td className="num text-right text-ink-400">{fmtTime(r.last_fetch)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </Panel>
        </div>
      </div>
      <div className="grid gap-5 xl:grid-cols-2">
        <Panel title="Ingest runs">
          <table className="data">
            <thead>
              <tr>
                <th>#</th>
                <th>Provider</th>
                <th>Started</th>
                <th>Status</th>
                <th className="text-right">Rows</th>
              </tr>
            </thead>
            <tbody>
              {data.ingest_runs.map((r: any) => (
                <tr key={r.id} title={r.notes ?? ""}>
                  <td className="num text-ink-500">{r.id}</td>
                  <td>{r.provider}</td>
                  <td className="text-ink-400">{fmtTime(r.started_at)}</td>
                  <td><Badge tone={r.status === "ok" ? "up" : r.status === "failed" ? "down" : "muted"}>{r.status}</Badge></td>
                  <td className="num text-right text-ink-300">{r.rows_in?.toLocaleString() ?? "—"}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </Panel>
        <Panel title="System log" subtitle="Pipeline events (ingest, features, backtests, training, predictions, grading)">
          <ul className="space-y-1.5 text-[12px]">
            {data.update_log.map((r: any, i: number) => (
              <li key={i} className="flex gap-3">
                <span className="num w-28 shrink-0 text-ink-500">{fmtTime(r.at)}</span>
                <span className="w-20 shrink-0 text-cyan">{r.component}</span>
                <span className="text-ink-300">{r.event}</span>
              </li>
            ))}
          </ul>
        </Panel>
      </div>
    </div>
  );
}
