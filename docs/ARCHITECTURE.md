# Architecture

```
            ┌──────────────── providers (ingest/) ────────────────┐
            │ SackmannProvider   ContinuationProvider   ESPN feed │
            └───────┬────────────────────┬─────────────────┬──────┘
         raw CSV (sha256, cached)   raw CSV + odds     raw JSON (cached)
                    ▼                    ▼                 │
        processing/: score parser · entity resolution ·    │
        validation · date estimation · canonical merge     │
                    ▼                                      ▼
   PostgreSQL: players · player_aliases · matches     upcoming_matches
                    ▼                                      │
   features/engine.py: ONE point-in-time engine ◄──────────┤ (live rows built by
   (Elo, surface Elo, WElo, Glicko, serve/return,          │  the same match_row())
    speed index, form, fatigue, H2H, style)                │
        │ features_{tour}.parquet, engine_{tour}.pkl       │
        │ rating_history, player_state                     │
        ▼                                                  ▼
   models/library.py (15 models) ─► backtest/walkforward.py ─► learning/registry.py
   models/ensemble.py (stacking)     (OOF, leaderboard,        (bundles, champion/
   models/markov.py (exact)           slices, market)           challenger, rollback)
                                            │                         │
                                            ▼                         ▼
                                   backtest_runs/_predictions   predict/service.py
                                                                 (score, explain,
                                                                  confidence, freeze)
                                                                      ▼
   research/ (studies, agent) ◄── learning/evaluate.py (grade, ledger, drift) ◄── predictions
                    ▼
               api/app.py (FastAPI) ──► frontend/ (Next.js, 7 sections)
```

## Backend package `ace`

| Module | Responsibility |
|--------|----------------|
| `config.py` | Settings from environment variables; logger |
| `db/schema.py`, `db/session.py` | SQLAlchemy Core schema (15 tables); fast COPY loader with schema-driven type coercion; JSON-safe serialisation |
| `ingest/base.py` | Polite HTTP session (rate limit, retries, user agent), sha256 change detection, provider interface |
| `ingest/sackmann.py`, `ingest/continuation.py` | Historical providers (see DATA_SOURCES.md) |
| `ingest/espn.py` | Fixture/result discovery, upsert into `upcoming_matches` |
| `ingest/pipeline.py` | fetch → canonical build → load; records `ingest_runs`, `source_files`, `data_quality_reports` |
| `processing/score.py` | Score parser (sets, tiebreaks, retirements, walkovers, validity) |
| `processing/entity.py` | Name normalisation and cross-source player resolution |
| `processing/canonical.py` | Levels, surfaces, indoor flag, date estimation, validation, merge of the two historical sources |
| `features/engine.py` | Point-in-time state machine over all matches; `match_row()` produces the pre-match snapshot used for both training and live forecasting |
| `features/dataset.py` | Runs the engine per tour; persists features, engine state, `rating_history`, `player_state` |
| `models/markov.py` | Exact vectorised point→game→tiebreak→set→match model; Monte Carlo validator |
| `models/features.py` | Symmetric design matrix (differences, log-differences, Markov logit, H2H, interactions, context) |
| `models/library.py` | Baselines (random, rank), rating models (Elo, surface Elo, blend, WElo, Glicko), Markov, logistic, Bayesian logistic, LightGBM, XGBoost, CatBoost, random forest, neural net (MLP). All ML models are symmetrised. |
| `models/ensemble.py` | Context-aware stacking meta-model; model agreement |
| `backtest/metrics.py` | Accuracy, log loss, Brier, AUC, ECE, calibration with CIs, slices |
| `backtest/walkforward.py` | Yearly expanding-window backtest, ensemble trained walk-forward, leaderboard, market comparison |
| `learning/registry.py` | Production bundles, promotion gate, rollback, champion loading |
| `learning/evaluate.py` | Grading, ledger, live report, drift test, per-season calibration |
| `predict/context.py`, `predict/players.py` | Tournament context and player resolution for fixtures |
| `predict/explain.py` | SHAP grouping, style profile, confidence label and reasons |
| `predict/service.py` | Forecast upcoming matches (frozen, idempotent), full match analysis, arbitrary matchup simulation |
| `research/studies.py`, `research/agent.py` | Registered studies; question routing |
| `external/http.py` | `PoliteFetcher`: robots.txt, per-host intervals, 429 back-off, every request logged to `crawl_log` |
| `external/venues.py`, `external/conditions.py` | Tournament → city geocoding (GeoNames + override table); weather-station assignment, Meteostat download, per-match conditions |
| `external/features.py` | Availability (retirements, walkovers, layoffs, injury returns) and travel/jet-lag features; one `derive()` for training and serving |
| `external/news.py`, `external/live.py` | News collection and injury/withdrawal tagging; live context (forecast/climatology, reports, travel) for a fixture |
| `external/crawler.py` | Job scheduler behind `ace crawl` |
| `research/external_studies.py` | Availability, travel, conditions and news studies |
| `api/app.py` | REST API consumed by the dashboard |
| `cli.py` | `ace` command |

## Database tables

`ingest_runs`, `source_files` (provenance) · `players`, `player_aliases` (identity, with method and
confidence) · `matches` (canonical results + statistics + odds + quality flags) · `rating_history`,
`player_state` (ratings over time, current state) · `upcoming_matches` (fixtures, raw feed JSON kept) ·
`predictions` (probability, confidence, uncertainty, model components, analysis, exact feature
inputs, `data_as_of`, model version, timestamp, outcome, graded_at) · `model_versions` (registry) ·
`backtest_runs`, `backtest_predictions` · `research_findings` · `data_quality_reports` · `update_log` ·
external data: `venues`, `tourney_venues`, `weather_stations`, `venue_stations`, `weather_daily`,
`match_conditions`, `player_events` (retirements, walkovers, layoff returns, news reports; source and
confidence per row), `news_articles` (headline/summary/link only), `crawl_log` (every external request).

## Guarantees and how they are enforced

| Guarantee | Mechanism |
|-----------|-----------|
| No look-ahead in features | Engine emits the snapshot before applying each result; `tests/test_no_leakage.py` checks it on real data |
| Training/serving parity | Live rows come from the same `FeatureEngine.match_row()` as training rows |
| Out-of-sample evaluation | Yearly walk-forward; the ensemble is trained only on earlier seasons' out-of-fold predictions |
| Symmetry P(A>B) = 1 − P(B>A) | Symmetrised training and prediction for every ML model and for the ensemble (tested) |
| Honest track record | Forecasts frozen with timestamp, model version and data cut-off; grading uses the last forecast before start |
| Safe model updates | Promotion gate on matches the champion never saw; every version kept; one-command rollback |
| Provenance | Every row traces to an ingest run and source file hash; aliases record how a player was matched |

## Frontend

Next.js (App Router) + Tailwind + Recharts. All pages are client components fetching `/api/*`, which
Next proxies to the FastAPI service (`ACE_API_URL`). Shared building blocks live in
`src/components/ui.tsx` (panels, stats, badges, tables), `charts.tsx` and `analysis.tsx` (match
analysis view). Every view renders only API data, with explicit loading, error and empty states.
