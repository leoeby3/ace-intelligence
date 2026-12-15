"use client";

import { Search } from "lucide-react";
import Link from "next/link";
import { useEffect, useState } from "react";
import { ErrorBox, PageHeader, Skeleton, Tabs } from "@/components/ui";
import { fmtDate, useApi } from "@/lib/api";

/* eslint-disable @typescript-eslint/no-explicit-any */

export default function Players() {
  const [tour, setTour] = useState<"atp" | "wta">("atp");
  const [q, setQ] = useState("");
  const [dq, setDq] = useState("");
  useEffect(() => {
    const t = setTimeout(() => setDq(q), 250);
    return () => clearTimeout(t);
  }, [q]);
  const { data, error, loading } = useApi<any[]>(`/players?tour=${tour}&limit=150${dq ? `&q=${encodeURIComponent(dq)}` : ""}`);
  return (
    <div>
      <PageHeader
        kicker="Player Intelligence"
        title={`${tour.toUpperCase()} power ratings`}
        desc="Ranked by the engine's current overall Elo among players with a tour-level match in the last 365 days (ratings do not decay; long absences are flagged). Surface ratings, Glicko uncertainty and official ranking are shown side by side — gaps between them are where rankings misjudge ability."
        right={<Tabs value={tour} onChange={setTour} items={[{ value: "atp", label: "ATP" }, { value: "wta", label: "WTA" }]} />}
      />
      <div className="mb-4 flex items-center gap-2 rounded-lg border border-ink-700 bg-ink-900 px-3 py-2 lg:w-96">
        <Search size={14} className="text-ink-500" />
        <input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Search any player (incl. inactive)" className="flex-1 bg-transparent text-[13px] outline-none placeholder:text-ink-500" />
      </div>
      {error && <ErrorBox error={error} />}
      {loading && !data && <Skeleton h={500} />}
      {data && (
        <div className="panel overflow-hidden">
          <table className="data">
            <thead>
              <tr>
                <th className="w-10">#</th>
                <th>Player</th>
                <th className="text-right">Elo</th>
                <th className="text-right">Hard</th>
                <th className="text-right">Clay</th>
                <th className="text-right">Grass</th>
                <th className="text-right">Glicko RD</th>
                <th className="text-right">Official rank</th>
                <th className="text-right">Tour matches</th>
                <th className="text-right">Last match</th>
              </tr>
            </thead>
            <tbody>
              {data.map((p) => {
                const best = Math.max(p.hard, p.clay, p.grass);
                const cell = (v: number) => <td className={`num text-right ${v === best ? "text-ball" : "text-ink-300"}`}>{Math.round(v)}</td>;
                return (
                  <tr key={p.id}>
                    <td className="num text-ink-500">{p.elo_rank}</td>
                    <td>
                      <Link href={`/players/${p.id}`} className="font-medium text-white hover:text-ball">
                        {p.full_name}
                      </Link>
                      <span className="ml-2 text-[11px] text-ink-500">{p.ioc} {p.hand === "L" ? "· lefty" : ""}</span>
                      {p.days_inactive > 60 && <span className="ml-2 rounded bg-warn/15 px-1.5 py-0.5 text-[10px] text-warn">inactive {p.days_inactive}d</span>}
                    </td>
                    <td className="num text-right font-semibold text-white">{Math.round(p.elo)}</td>
                    {cell(p.hard)}
                    {cell(p.clay)}
                    {cell(p.grass)}
                    <td className="num text-right text-ink-400">{p.glicko_rd ? Math.round(p.glicko_rd) : "—"}</td>
                    <td className="num text-right text-ink-300">{p.rank ? Math.round(p.rank) : "—"}</td>
                    <td className="num text-right text-ink-400">{p.tour_main_n}</td>
                    <td className="num text-right text-ink-400">{fmtDate(p.last_match)}</td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}
