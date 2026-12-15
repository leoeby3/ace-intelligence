"use client";

import Link from "next/link";
import { ArrowLeft } from "lucide-react";
import { MatchAnalysis } from "@/components/analysis";
import { Badge, Empty, ErrorBox, Panel, PlayerLink, Skeleton } from "@/components/ui";
import { fmtTime, pct, useApi } from "@/lib/api";

/* eslint-disable @typescript-eslint/no-explicit-any */

export function MatchDetail({ id }: { id: string }) {
  const { data, error, loading } = useApi<any>(`/matches/${id}`);
  if (error) return <ErrorBox error={error} />;
  if (loading || !data) return <Skeleton h={500} />;
  const f = data.fixture;
  const pr = data.prediction;
  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-center gap-3">
        <Link href="/matches" className="flex items-center gap-1 text-[12px] text-ink-400 hover:text-ball">
          <ArrowLeft size={13} /> All matches
        </Link>
        <span className="text-ink-600">/</span>
        <span className="text-[13px] text-ink-200">{f.tournament}</span>
        <Badge>{f.tour}</Badge>
        <span className="num text-[12px] text-ink-400">{fmtTime(f.start_time_utc)}</span>
        {f.status === "STATUS_FINAL" && (
          <Badge tone="cyan">
            Final: {f.winner_side === 1 ? f.p1_name : f.p2_name} {f.score}
          </Badge>
        )}
      </div>
      <div className="flex gap-6 text-[13px]">
        <PlayerLink id={f.p1_id} name={f.p1_name} />
        <span className="text-ink-600">vs</span>
        <PlayerLink id={f.p2_id} name={f.p2_name} />
      </div>
      {!pr ? (
        <Empty title="No forecast for this fixture">A player could not be matched to the database, so no forecast was produced (we never guess an identity).</Empty>
      ) : (
        <MatchAnalysis
          a={pr.analysis}
          p1={f.p1_name}
          p2={f.p2_name}
          components={pr.components}
          meta={`Forecast #${pr.id} · model v${pr.model_version_id} · generated ${fmtTime(pr.created_at)} · data through ${pr.data_as_of?.data_cutoff} · fixture source ${pr.data_as_of?.fixture_source}`}
        />
      )}
      {data.history?.length > 1 && (
        <Panel title="Forecast history" subtitle="Every stored forecast for this match (immutable ledger)">
          <table className="data">
            <thead>
              <tr>
                <th>Generated</th>
                <th>Model</th>
                <th className="text-right">P({f.p1_name})</th>
                <th>Confidence</th>
              </tr>
            </thead>
            <tbody>
              {data.history.map((h: any) => (
                <tr key={h.id}>
                  <td className="num">{fmtTime(h.created_at)}</td>
                  <td>v{h.model_version_id}</td>
                  <td className="num text-right">{pct(h.prob_p1)}</td>
                  <td>{h.confidence}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </Panel>
      )}
      {pr?.features && (
        <Panel title="Exact inputs used" subtitle="Snapshot stored with the forecast (subset of ~130 engine features)">
          <div className="grid grid-cols-2 gap-x-6 gap-y-0.5 md:grid-cols-3 xl:grid-cols-4">
            {Object.entries(pr.features).map(([k, v]) => (
              <div key={k} className="flex justify-between border-b border-ink-800 py-1 text-[11.5px]">
                <span className="text-ink-500">{k}</span>
                <span className="num text-ink-200">{typeof v === "number" ? (Math.abs(v) > 10 ? v.toFixed(0) : v.toFixed(3)) : String(v)}</span>
              </div>
            ))}
          </div>
        </Panel>
      )}
    </div>
  );
}
