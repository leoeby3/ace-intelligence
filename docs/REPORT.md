# ACE Intelligence — build report

Built autonomously on 2026-12-15 (UTC). Every number below was produced by the code in this
repository on the data described in [DATA_SOURCES.md](DATA_SOURCES.md); nothing is estimated or
illustrative. Reproduce with the commands in the README.

## Phase 1–2 · Research & data infrastructure

**Built**
- PostgreSQL schema (15 tables) with provenance: every ingest run, source file (sha256) and player alias (method + confidence) is recorded.
- Providers: Sackmann archive (HF mirror), 2025–26 continuation with closing odds, ESPN fixtures. Polite HTTP (≥1 s between requests, retries, identifying user agent), raw-file caching and change detection.
- Canonical build: score parser, level/surface/indoor mapping, round-based date estimation, validation (self-matches, impossible stats, duplicates, unparsed scores), cross-source merge, three-stage entity resolution, invariant fixes (Slam formats, round-monotonic dates).

**Actual results**
- **806,787 canonical matches** (ATP 326,714 from 1985; WTA 480,073 from 2005, tour-level from 2010) and **137,679 players**. Data runs to 2026-12-13 (ATP) and 2026-11-22 (WTA).
- Tour-level main-draw matches used for modelling: **ATP 123,393**, **WTA 41,208**.
- Validation report (stored in `data_quality_reports`): 806,814 rows in; 7 self-matches, 298/324 impossible stat rows, 278 unparsed scores and 40 possible duplicates flagged (20 dropped); 806,787 rows out.
- Continuation source: 11,470 rows. 7,939 were merged into existing Sackmann matches, 2,749 appended as new and 782 unmatched in the overlap period (kept out, reported).
- Closing odds on **10,649 matches** (ATP 5,553, WTA 5,096), 2024-12-27 onward.
- Entity resolution: 1,316 cross-source aliases (595 by co-occurrence, 525 by name + country + age, 196 new players). Each alias stores its method and confidence.
- Limitation in the source data: after mid-June 2026, only ~21% of tour-level matches carry rankings. Ratings (Elo, Glicko) do not depend on this.

**Defects found and fixed during the build** (all covered by tests or recorded in DECISIONS.md)
- Quarter-finals were classified as qualifying rounds (`QF` starts with "Q"), removing ~15,000 QFs from tour-level data. Found by visual review of a player profile; fixed before the final backtest.
- 6 ATP Slam retirement/walkover rows recorded as best-of-3; 88 matches dated before an earlier round of the same event (exact dates from the odds source). Corrected in the canonical build.
- A placeholder data-quality report from an early test load was replaced by the real one (rebuild verified identical: 806,787 rows).

## Phase 3 · Feature engine & ratings
**Built**
- Point-in-time feature engine: one chronological pass that computes every feature strictly from matches before the one being predicted. The same `match_row` code serves both training and live forecasts.
- Ratings: Elo (FiveThirtyEight-style K), surface Elo, surface-blend Elo, weighted Elo (game share), Glicko-2 (with rating deviation).
- Statistics (time-decayed, opponent-adjusted): serve/return points vs expectation, overall and per surface, ace/DF rates, first/second serve, break points, tiebreaks and deciding sets (shrunk).
- Also: form, fatigue/schedule, head-to-head (raw, shrunk, vs rating expectation), physical and context (surface speed index, level, round, best-of).

**Actual results**
- **64 model features** per match; 1,605,832 rating-history rows; 7,810 players with current state.
- Leakage tests: features are unchanged when all later matches are deleted, and when the match's own statistics are blanked (`tests/test_no_leakage.py`). Every design-matrix column is verified symmetric or antisymmetric under swapping the players (`tests/test_symmetry.py`).
- Defects fixed: durations unknown before 2016 (WTA) had been treated as 0 minutes. They are now treated as missing (F9). Rarely-observed features are now neutralised in linear and neural models (M10).

## Phase 4–5 · Models, ensemble & walk-forward evaluation
**Built**: 15 models plus a simple average and the stacking ensemble, all scored on identical matches — random and ranking baselines; Elo, surface Elo, surface-blend Elo, weighted Elo, Glicko-2; an exact hierarchical Markov model (point → game → set → match); logistic regression; Bayesian logistic regression (Laplace posterior); LightGBM, XGBoost, CatBoost, random forest, neural net (ML models symmetrised); a simple average; and a context-aware stacking ensemble (weights by surface, best-of-5, data sufficiency, Slam/Masters).

**Protocol**: expanding window, refit yearly. Each test season is predicted only by models fitted on earlier seasons. The ensemble is trained only on earlier seasons' out-of-sample predictions, so it is evaluated from the third test season. ATP trains from 1995 and tests 2012–2026; WTA trains from 2011 and tests 2014–2026.

**Actual results** (out-of-sample)

| | ATP (2014–2026, n=33,161) | WTA (2016–2026, n=26,184) |
|---|---|---|
| ACE ensemble — log loss / accuracy | **0.5893 / 67.7%** | **0.5995 / 67.2%** |
| Best single model (Bayesian logistic) | 0.5890 / 67.9% | 0.5987 / 67.3% |
| Simple average of models | 0.5911 / 67.6% | 0.6010 / 66.9% |
| Best rating model (surface-blend Elo) | 0.6033 / 66.8% | 0.6103 / 66.1% |
| Elo | 0.6089 / 66.3% | 0.6134 / 65.6% |
| Ranking baseline | 0.6257 / 64.2% | 0.6407 / 62.9% |
| Ensemble Brier / AUC / ECE | 0.2028 / 0.749 / 0.012 | 0.2070 / 0.737 / 0.007 |

- **Against the betting market** (de-vigged closing odds, 2025–26). ATP, n=5,221: market 0.6011 / 67.1% vs ensemble 0.6091 / 66.1%. WTA, n=5,002: market 0.5881 / 68.2% vs ensemble 0.5971 / 67.6%. **The market is better on both tours** (ensemble minus market log loss: ATP +0.0080, CI +0.0035 to +0.0124; WTA +0.0091, CI +0.0044 to +0.0141). The system does not beat closing prices, and the report does not claim it does.
- **Is the ensemble justified?** It beats the simple average on both tours (paired bootstrap, CI excludes 0). Against the best single model it is statistically indistinguishable: ATP −0.0003 (CI −0.0014 to +0.0007); WTA −0.0008 (CI −0.0016 to +0.0001). It is kept for robustness across contexts (DECISIONS M5), and the research agent re-tests this claim on every retrain.
- ML models beat the best rating model by ~0.014 log loss (ATP) and ~0.011 (WTA). The ML models clearly add value over ratings alone.

**Defects found and fixed during evaluation**
- WTA 2016 shift: minutes-played features exist in 0.1% of 2011–15 training rows but 65–76% of 2016 rows, and linear/neural models extrapolated (logistic regression lost 0.04 in 2016). The training-coverage guard (M10) fixed it. WTA was re-run inside the same backtest run: ensemble 0.6026 → **0.5995**. ATP is unaffected (the guard never triggers there).
- From the independent second-model review: the player-swap transform did not flip the Markov probability, and Bayesian predictions were not symmetrised. Both fixed, with a symmetry test added.

## Phase 6 · Upcoming matches & forecasts
**Built**: ESPN scoreboard discovery (ATP + WTA singles), name → player resolution (exact, alias, reversed name order, fuzzy with country), context resolution (surface, indoor, level, best-of from a catalogue and history). Each forecast stores the probability, every model's component, confidence and uncertainty, a factor attribution, set/score outlook, the exact inputs, model version and data-as-of timestamp.

**Actual results (this run, 2026-12-15 08:12 UTC)**
- 50 fixtures discovered: WTA 125 Open BLS de Limoges and Next Gen ATP Finals (finished).
- **11 forecasts stored**, one for every scheduled match with two known players in the database.
- Not forecast, with the reason recorded: TBD draw slots, finished matches, and matches involving Aneta Kucmova (not in the historical data).
- All Limoges forecasts carry the reason "lower-tier event: the models are trained and validated on tour-level matches only".
- Grading runs automatically as results arrive (`ace grade`). No live forecast had finished at report time, so live accuracy is **not yet measurable**. The Prediction Tracker will fill in as matches complete.
- Matchup simulator (any two players, any surface/format) verified through the API and the UI.

## Phase 7 · Continuous learning
**Built**: model registry with versions, champion/challenger and rollback (`ace rollback`).
- Promotion gate: the challenger must not be worse than the champion on the **same matches played after the champion's data cut-off** (at least 300 matches). Otherwise it falls back to comparing walk-forward results, clearly labelled.
- `ace daily`: discover → grade → forecast. `ace retrain` (weekly): ingest → features → backtest → train → research.

**Actual results**
- Champions registered: ATP v1 (trained 1995 → 2026-12-13, 122,818 matches); WTA v2.
- Gate mechanics verified directly: with a copy of the bundle given a 2025-12-31 cut-off, the gate compared both models on the same 2,622 matches played after it.
- The first real promotion decision will happen at the next weekly retrain.

## Phase 8 · Research programme
**Built**: 13 registered, reproducible studies, each with question, hypothesis, method, result, significance, recommendation and limitations.
- Paired bootstrap for model comparisons; Benjamini–Hochberg FDR control where many slices are scanned.
- A question box routes questions to the matching study and re-runs it; unmatched questions get an explicit "not covered".

**Actual findings** (out-of-sample)
- **Fatigue matters** (material on both tours): adding fatigue/schedule features reduces log loss by 0.0015 (ATP) and 0.0010 (WTA). After a ≥3-hour match, ATP players won 5.5 points below their Elo expectation (n=939).
- **Form adds little beyond Elo** (detectable but tiny). **Head-to-head adds almost nothing** (ATP tiny, WTA not detectable); backing the H2H leader is right 61.8% of the time vs 67.2% for the Elo favourite.
- **Low-data players are poorly calibrated**: ECE 0.037 vs 0.011 (ATP), 0.100 vs 0.006 (WTA). Confidence labels reflect this.
- Rankings and Elo disagree in ~15% of matches; Elo's pick wins ~56.5% of those.
- No left-hander advantage beyond ratings (ATP p=0.50, WTA p=0.89).
- **Model weaknesses (ATP, FDR-controlled)**: it underestimates teenagers (47.3% won vs 43.9% predicted) and overestimates players returning from a 45+ day layoff (44.8% vs 48.3%). These are candidate features for the next version. No WTA segment survives FDR correction.

## Phase 9 · Dashboard
**Built**: Next.js dashboard with the 7 sections in the brief — Command Center, Match Predictions (list, detail, matchup simulator), Player Intelligence (ratings table, profiles), Tournament Center (live events, historical draws with model vs market), Model Lab, Prediction Tracker and Research Center (findings, question box, data quality).
- Every number shown comes from the API and the database. There is no sample data; empty states say what will fill them.

**Verified**: production build clean; TypeScript and ESLint clean; all pages screenshotted in headless Chromium with zero console errors and zero failed API calls.

## Phase 10–12 · Tests, documentation, architecture
- **30 tests passing**: score parsing (including the quarter-final regression), Markov model, entity resolution, metrics, ensemble, leakage, symmetry, context matching and the API.
- Documentation:
  - README (setup, commands)
  - ARCHITECTURE.md (15 tables, data flow, 15 models + ensemble)
  - DECISIONS.md (every judgement call: D1–D12, F1–F9, M1–M10, P1–P9, plus the independent review)
  - DATA_SOURCES.md (licences, coverage, rate limits)
  - this report
- Docker Compose, a database setup script and an example crontab are included.

## Phase 13 · External factors and self-correction (added 2026-12-15)

**What was collected** (polite collectors, `ace crawl`, every request in `crawl_log`; see DATA_SOURCES.md):
- 1,370 venues geocoded for 18,607 of 19,044 tournament editions (Slams/Masters 100%).
- 1,971 weather stations; daily weather for 696,135 matches (max temperature) and 534,175 (wind).
- 115,312 availability events reconstructed from results since 1968: 23,748 retirements, 3,871 walkovers,
  87,693 returns from a layoff.
- ESPN and BBC news every 30 min, tagged for injury/withdrawal/return. This accumulates from 2026-12-15
  (no historical archive is reachable).

**What the data says** (walk-forward, paired bootstrap, out-of-sample):

| Factor | Effect on its own | Adds to the full model? | Action |
|---|---|---|---|
| Back from an injury layoff (first 3 match-days) | ATP players win 39.0% where v1 predicted 53.7% (n=264, p=2e-7); WTA 42.2% vs 49.8% | ATP yes | Features + ATP situation correction |
| Back from a 4+ month layoff | ATP 29.1% vs 37.4% predicted (n=571) | ATP yes | Same |
| Jet lag ≥6 h, first day at the event | −1.6 pp vs prediction (ATP, n=5,008, p=0.01) | Tiny | Feature kept (in v2) |
| Travel ≥5,000 km, first day | −1.6 pp (ATP) | Tiny | Feature kept |
| Heat ≥32 °C / altitude ≥1,000 m | Favourites −2.5 pp / −3.2 pp vs Elo (ATP) | No (CI ±0.00016) | Not added (E7) |
| News injury reports | Too recent to test | — | Lowers confidence only (E3) |

**Model v2** (backtest run 3, identical matches as v1, ensemble evaluation 2014+ ATP / 2016+ WTA):

| Tour | v1 log loss / acc. | v2 log loss / acc. | Paired difference (95% CI) |
|---|---|---|---|
| ATP (n=33,161) | 0.58934 / 67.72% | **0.58845 / 67.84%** | −0.00089 (availability/travel features −0.00054 [−0.00105, −0.00003], situation correction a further −0.00035 [−0.00062, −0.00008]) |
| WTA (n=26,184) | 0.59954 / 67.20% | 0.59946 / 67.19% | −0.00009 [−0.00050, +0.00032]: neutral; CatBoost alone −0.00097 [−0.00158, −0.00033] |

The ATP model's error on players returning from injury fell from −14.7 pp (v1) to −2.7 pp. The situation
correction was chosen on ATP and **not** confirmed on WTA (+0.00008, CI includes 0), so it is applied to
ATP only (E10). Gains are small in aggregate because these situations are rare, but large on the matches
where they occur (for example, a top player's first match back from surgery).

**Self-correction machinery:**
- The weakness scan now includes these situations, so a new systematic error shows up in research automatically.
- Shadow versions and the live gate (E8): every live match is also scored by the newest challenger and the
  previous champion. A version replaces the champion only on a significant live win over ≥300 shared matches.
- Always-on bot on GitHub Actions (E9): collectors every 30 min, retrain weekly, `docs/STATUS.md` hourly when something changed.

## Missing dependencies / known limitations
- **No medical injury data, historical news or shot-level data**: injury history is reconstructed from results; news is collected only from 2026-12-15. Open-Meteo forecasts are blocked from the build environment (station climatology is used instead).
- **Odds only from 2025**, so the market benchmark covers two seasons.
- **WTA history starts in 2010** in the available mirror (ATP 1985); WTA match durations start in 2016.
- **Fixture feed has no surface**: it is resolved from history, and unresolved events are flagged.
- **Ratings between retrains**: `ace daily` grades and forecasts but does not fold fixture-feed results into ratings; `ace retrain` (weekly) recomputes everything from the curated archives.
- **Scheduling**: the build container is ephemeral; the always-on loop runs on GitHub Actions (`.github/workflows/ace-bot.yml`). The Actions cache can be evicted, in which case the bot rebuilds from public sources and loses only collected news history.
- **Licence**: the Sackmann data is CC BY-NC-SA 4.0, so the system and its outputs are non-commercial.
