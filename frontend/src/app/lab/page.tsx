"use client";

import clsx from "clsx";
import { useMemo, useState } from "react";
import { CalibrationChart, HBar, LeaderboardBars, SERIES, TrendChart, YearlyChart } from "@/components/charts";
import { Badge, Empty, ErrorBox, PageHeader, Panel, Select, Skeleton, Stat, Tabs } from "@/components/ui";
import { MODEL_LABEL, fmtTime, fx, pct, useApi } from "@/lib/api";

/* eslint-disable @typescript-eslint/no-explicit-any */

const label = (m: string) => MODEL_LABEL[m] ?? m;
const SLICE_KEYS = [
  { value: "surface", label: "Surface" },
  { value: "level", label: "Level" },
  { value: "best_of", label: "Best of" },
  { value: "rank_gap", label: "Rank gap" },
  { value: "confidence", label: "Confidence" },
  { value: "season", label: "Season" },
];

export default function Lab() {
  const { data, error, loading } = useApi<any>("/model-lab");
  const [tour, setTour] = useState<"atp" | "wta">("atp");
  const [metric, setMetric] = useState<"log_loss" | "accuracy" | "brier">("log_loss");
  const [sliceModel, setSliceModel] = useState("ensemble");
  const [sliceKey, setSliceKey] = useState("surface");
  const [impModel, setImpModel] = useState("lightgbm");

  const s = data?.summary?.[tour];
  const yearlyModels = useMemo(() => {
    if (!s) return [];
    const want = ["ensemble", "lightgbm", "logreg", "elo_blend", "markov", "elo", "rank"];
    return want.filter((m) => s.yearly_log_loss.some((r: any) => r[m] != null));
  }, [s]);

  if (error) return <ErrorBox error={error} />;
  if (loading || !data) return <Skeleton h={600} />;

  const best = s?.leaderboard?.[0];
  const ens = s?.leaderboard?.find((r: any) => r.model === "ensemble");
  const mkt = s?.market_comparison?.find((r: any) => r.model === "market");
  const ensMkt = s?.market_comparison?.find((r: any) => r.model === "ensemble");
  const sl = s?.slices?.[sliceModel];
  const champion = (data.versions as any[]).find((v) => v.tour === tour && v.status === "champion");

  return (
    <div className="space-y-5">
      <PageHeader
        kicker="Model Lab"
        title="Walk-forward evaluation"
        desc="Every number here is out-of-sample: each season is predicted by models fitted only on earlier seasons (expanding window, yearly refit). The stacking ensemble is itself trained only on prior seasons' out-of-sample predictions, so it is evaluated from the third test season onward."
        right={<Tabs value={tour} onChange={setTour} items={[{ value: "atp", label: "ATP" }, { value: "wta", label: "WTA" }]} />}
      />
      {!s ? (
        <Empty title="No backtest available">Run <code className="num">ace backtest</code> to populate the lab.</Empty>
      ) : (
        <>
          <div className="grid grid-cols-2 gap-4 md:grid-cols-3 xl:grid-cols-6">
            <Stat label="Evaluated matches" value={s.n_matches.toLocaleString()} sub={`${s.eval_years[0]}–${s.eval_years[s.eval_years.length - 1]}`} />
            <Stat label="Best model" value={label(best.model)} tone="ball" sub={`log loss ${fx(best.log_loss, 4)}`} />
            <Stat label="Ensemble accuracy" value={pct(ens?.accuracy)} sub={`AUC ${fx(ens?.auc, 3)}`} />
            <Stat label="Ensemble log loss" value={fx(ens?.log_loss, 4)} sub={`Brier ${fx(ens?.brier, 4)} · ECE ${fx(ens?.ece, 3)}`} />
            <Stat label="vs closing market" value={mkt && ensMkt ? `${ensMkt.log_loss - mkt.log_loss >= 0 ? "+" : ""}${(ensMkt.log_loss - mkt.log_loss).toFixed(4)}` : "—"} tone={mkt && ensMkt && ensMkt.log_loss <= mkt.log_loss ? "up" : "down"} sub={mkt ? `log-loss gap on ${s.market_n.toLocaleString()} priced matches` : "no odds overlap"} />
            <Stat label="Champion" value={champion ? champion.name : "—"} tone="cyan" sub={champion ? `registered ${fmtTime(champion.created_at)}` : "not trained yet"} />
          </div>

          <div className="grid gap-5 xl:grid-cols-[1.3fr_1fr]">
            <Panel
              title="Leaderboard"
              subtitle={`All models on the same ${s.n_matches.toLocaleString()} matches. Lower log loss / Brier is better.`}
              right={<Tabs value={metric} onChange={setMetric} items={[{ value: "log_loss", label: "Log loss" }, { value: "brier", label: "Brier" }, { value: "accuracy", label: "Accuracy" }]} />}
            >
              <LeaderboardBars rows={s.leaderboard} metric={metric} />
              <table className="data mt-3">
                <thead>
                  <tr>
                    <th>Model</th>
                    <th>Type</th>
                    <th className="text-right">Log loss</th>
                    <th className="text-right">Brier</th>
                    <th className="text-right">Accuracy</th>
                    <th className="text-right">AUC</th>
                    <th className="text-right">ECE</th>
                  </tr>
                </thead>
                <tbody>
                  {s.leaderboard.map((r: any, i: number) => (
                    <tr key={r.model} title={r.description}>
                      <td className={clsx("font-medium", i === 0 ? "text-ball" : "text-white")}>{label(r.model)}</td>
                      <td className="text-[11px] text-ink-400">{r.kind}</td>
                      <td className="num text-right">{fx(r.log_loss, 4)}</td>
                      <td className="num text-right text-ink-300">{fx(r.brier, 4)}</td>
                      <td className="num text-right text-ink-300">{pct(r.accuracy)}</td>
                      <td className="num text-right text-ink-300">{fx(r.auc, 3)}</td>
                      <td className="num text-right text-ink-400">{fx(r.ece, 3)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </Panel>
            <div className="space-y-5">
              <Panel title="Against the betting market" subtitle={`Matches with de-vigged closing odds (n=${s.market_n.toLocaleString()}). The market is a benchmark only.`}>
                {s.market_comparison.length ? (
                  <table className="data">
                    <thead>
                      <tr>
                        <th>Model</th>
                        <th className="text-right">Log loss</th>
                        <th className="text-right">Accuracy</th>
                        <th className="text-right">ECE</th>
                      </tr>
                    </thead>
                    <tbody>
                      {s.market_comparison.filter((r: any) => r.model !== "random").map((r: any) => (
                        <tr key={r.model}>
                          <td className={clsx(r.model === "market" ? "text-cyan" : r.model === "ensemble" ? "text-ball" : "text-ink-200")}>{label(r.model)}</td>
                          <td className="num text-right">{fx(r.log_loss, 4)}</td>
                          <td className="num text-right text-ink-300">{pct(r.accuracy)}</td>
                          <td className="num text-right text-ink-400">{fx(r.ece, 3)}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                ) : (
                  <p className="text-ink-400">Not enough priced matches in the evaluation window.</p>
                )}
              </Panel>
              <Panel title="Ensemble calibration" subtitle="Predicted vs observed win rate, 95% CI per bin">
                {s.slices?.ensemble ? <CalibrationChart bins={s.slices.ensemble.calibration} height={260} /> : <p className="text-ink-400">—</p>}
              </Panel>
            </div>
          </div>

          <Panel title="Log loss by season" subtitle="Out-of-sample, per test season. Stability across years matters as much as the average.">
            <YearlyChart rows={s.yearly_log_loss} models={yearlyModels} />
          </Panel>

          <div className="grid gap-5 xl:grid-cols-2">
            <Panel
              title="Where models win and lose"
              subtitle="Out-of-sample metrics by context"
              right={
                <div className="flex gap-2">
                  <Select value={sliceModel} onChange={setSliceModel} options={Object.keys(s.slices).map((m) => ({ value: m, label: label(m) }))} />
                  <Select value={sliceKey} onChange={setSliceKey} options={SLICE_KEYS} />
                </div>
              }
            >
              {sl ? (
                <>
                  <table className="data">
                    <thead>
                      <tr>
                        <th>{SLICE_KEYS.find((k) => k.value === sliceKey)?.label}</th>
                        <th className="text-right">n</th>
                        <th className="text-right">Accuracy</th>
                        <th className="text-right">Log loss</th>
                        <th className="text-right">Brier</th>
                        <th className="text-right">ECE</th>
                      </tr>
                    </thead>
                    <tbody>
                      {sl[sliceKey].map((r: any) => (
                        <tr key={r.key}>
                          <td className="text-ink-200">{r.key}</td>
                          <td className="num text-right text-ink-400">{r.n.toLocaleString()}</td>
                          <td className="num text-right">{pct(r.accuracy)}</td>
                          <td className="num text-right text-ink-300">{fx(r.log_loss, 4)}</td>
                          <td className="num text-right text-ink-300">{fx(r.brier, 4)}</td>
                          <td className="num text-right text-ink-400">{fx(r.ece, 3)}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                  <div className="mt-4 grid grid-cols-3 gap-3 text-[12px]">
                    <div className="rounded-lg bg-ink-900 p-3">
                      <div className="label">Picked ranking favourite</div>
                      <div className="num mt-1 text-white">{pct(sl.picks.favourite_picks.accuracy)} <span className="text-ink-500">of {sl.picks.favourite_picks.n.toLocaleString()}</span></div>
                    </div>
                    <div className="rounded-lg bg-ink-900 p-3">
                      <div className="label">Picked ranking underdog</div>
                      <div className="num mt-1 text-white">{pct(sl.picks.underdog_picks.accuracy)} <span className="text-ink-500">of {sl.picks.underdog_picks.n.toLocaleString()}</span></div>
                    </div>
                    <div className="rounded-lg bg-ink-900 p-3">
                      <div className="label">Ranking upsets</div>
                      <div className="num mt-1 text-white">{pct(sl.upsets.mean_prob_on_winner)} <span className="text-ink-500">avg prob on winner, n={sl.upsets.n.toLocaleString()}</span></div>
                    </div>
                  </div>
                </>
              ) : (
                <p className="text-ink-400">—</p>
              )}
            </Panel>
            <Panel
              title="What drives the models"
              subtitle="Final-season fit. Gradient boosting: gain share; linear: |standardised coefficient|."
              right={<Select value={impModel} onChange={setImpModel} options={Object.keys(s.importances).map((m) => ({ value: m, label: label(m) }))} />}
            >
              {s.importances[impModel] ? (
                <HBar
                  data={Object.entries(s.importances[impModel] as Record<string, number>)
                    .slice(0, 18)
                    .map(([name, value], i) => ({ name, value, color: i < 3 ? SERIES[0] : SERIES[1] }))}
                  valueFmt={(v) => v.toFixed(3)}
                />
              ) : (
                <p className="text-ink-400">This model does not expose importances.</p>
              )}
            </Panel>
          </div>

          <div className="grid gap-5 xl:grid-cols-2">
            <Panel title="Ensemble weights by context" subtitle="Effective meta-model coefficient on each base model's logit (latest fit). Weights shift by surface, format and data sufficiency.">
              <EnsembleWeights w={s.ensemble_weights} />
            </Panel>
            <Panel title="Calibration drift over seasons" subtitle="Ensemble ECE and accuracy per out-of-sample season">
              {data.season_metrics?.[tour]?.length ? (
                <TrendChart rows={data.season_metrics[tour]} keys={[{ key: "accuracy", label: "Accuracy" }, { key: "ece", label: "ECE" }]} />
              ) : (
                <p className="text-ink-400">—</p>
              )}
            </Panel>
          </div>
        </>
      )}

      <div className="grid gap-5 xl:grid-cols-2">
        <Panel title="Model versions" subtitle="Champion/challenger registry. Promotion requires the challenger to not be worse on held-out log loss; rollback restores the previous champion.">
          {data.versions.length ? (
            <table className="data">
              <thead>
                <tr>
                  <th>Version</th>
                  <th>Tour</th>
                  <th>Status</th>
                  <th>Created</th>
                  <th>Window</th>
                  <th className="text-right">Ens. log loss</th>
                </tr>
              </thead>
              <tbody>
                {data.versions.map((v: any) => (
                  <tr key={v.id} title={v.notes ?? ""}>
                    <td className="num text-white">{v.name}</td>
                    <td className="uppercase text-ink-400">{v.tour}</td>
                    <td>
                      <Badge tone={v.status === "champion" ? "ball" : v.status === "retired" ? "muted" : "cyan"}>{v.status}</Badge>
                    </td>
                    <td className="text-ink-400">{fmtTime(v.created_at)}</td>
                    <td className="num text-[11px] text-ink-400">{typeof v.train_window === "string" ? v.train_window : JSON.stringify(v.train_window)}</td>
                    <td className="num text-right">{fx(v.ensemble_metrics?.log_loss, 4)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          ) : (
            <p className="text-ink-400">No trained versions yet.</p>
          )}
        </Panel>
        <Panel title="Model catalogue" subtitle="What each model is">
          <ul className="space-y-2 text-[12.5px]">
            {Object.entries(data.model_info as Record<string, any>).map(([m, info]) => (
              <li key={m} className="flex gap-3">
                <span className="w-28 shrink-0 font-medium text-ink-100">{label(m)}</span>
                <span className="w-20 shrink-0 text-[11px] uppercase text-ink-500">{info.kind}</span>
                <span className="text-ink-400">{info.description}</span>
              </li>
            ))}
          </ul>
        </Panel>
      </div>
    </div>
  );
}

function EnsembleWeights({ w }: { w: Record<string, Record<string, number>> }) {
  const ctxs = Object.keys(w ?? {});
  if (!ctxs.length) return <p className="text-ink-400">—</p>;
  const models = Object.keys(w[ctxs[0]]);
  const max = Math.max(...ctxs.flatMap((c) => models.map((m) => Math.abs(w[c][m]))), 1e-6);
  return (
    <div className="overflow-x-auto">
      <table className="data">
        <thead>
          <tr>
            <th>Model</th>
            {ctxs.map((c) => (
              <th key={c} className="text-right">{c === "base" ? "default" : c.replace("_", " ")}</th>
            ))}
          </tr>
        </thead>
        <tbody>
          {models.map((m) => (
            <tr key={m}>
              <td className="text-ink-200">{label(m)}</td>
              {ctxs.map((c) => {
                const v = w[c][m];
                const a = Math.min(1, Math.abs(v) / max);
                return (
                  <td key={c} className="num text-right" style={{ background: v >= 0 ? `rgba(212,242,74,${a * 0.25})` : `rgba(255,107,107,${a * 0.25})` }}>
                    {v.toFixed(2)}
                  </td>
                );
              })}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
