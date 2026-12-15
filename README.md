# ACE Intelligence

A tennis prediction and research platform. It ingests the open historical match record, rebuilds
point-in-time player ratings and features, runs a model zoo (Elo variants, Glicko, a hierarchical
Markov model, Bayesian and ML classifiers, and a context-aware stacking ensemble), evaluates
everything with walk-forward backtests against baselines and the closing betting market, forecasts
upcoming ATP/WTA matches with explanations and calibrated uncertainty, grades its own track record,
and runs a reproducible research programme.

> Research and analysis only. There is no betting execution anywhere in the system. Historical data
> is CC BY-NC-SA 4.0 (non-commercial); see [docs/DATA_SOURCES.md](docs/DATA_SOURCES.md).

**Results:** the latest measured performance is in [docs/REPORT.md](docs/REPORT.md), and the full
numbers are in the Model Lab.

## Layout

```
backend/            Python package `ace` (data, features, models, backtest, API, CLI) + tests
frontend/           Next.js dashboard (7 sections) over the API
docs/               brief, architecture, decisions, data sources, report
scripts/            database setup, cron schedule
data/  artifacts/   (git-ignored) raw downloads; features, models, backtest outputs
```

## Quick start

Requirements: Python ≥ 3.11, PostgreSQL ≥ 14, Node ≥ 20.

```bash
# 1. database (either)
docker compose up -d                       # or: sudo -u postgres scripts/setup_db.sh

# 2. backend
cd backend
pip install -e ".[dev]"
ace init-db
ace ingest            # download archives (~200 MB), validate, resolve entities, load Postgres  (~3 min)
ace features          # point-in-time ratings + features for both tours                          (~3 min)
ace backtest          # walk-forward backtest of every model + ensemble                           (~45 min)
ace train             # fit production bundles, register champions
ace research          # run the research programme
ace daily             # discover fixtures (ESPN), grade, forecast
ace crawl             # persistent external-data collector (news, weather, venues, injury history); --once / --job news
ace serve             # API on :8000

# 3. dashboard (new terminal)
cd frontend
npm install
npm run build && npm start      # http://localhost:3000  (ACE_API_URL defaults to http://127.0.0.1:8000)
```

`pytest` (from `backend/`) runs the test suite: score parsing, exact Markov model vs Monte Carlo,
entity keys, metrics, ensemble symmetry, a **no-leakage test on real data**, and API smoke tests.
Database-backed tests skip themselves if Postgres is not loaded.

## Keeping it running

| Command | When | What it does |
|---------|------|--------------|
| `ace daily` | every ~3 hours | fetch fixtures/results → grade finished forecasts → forecast new matches (idempotent; forecasts are frozen once made) |
| `ace crawl` | continuously (or `--once` from cron every 10 min) | polite collectors: injury/withdrawal news every 30 min, weather stations hourly, venues and availability history daily; every request logged in `crawl_log`. Needs a machine that stays on: this build container is reclaimed when idle. |
| `ace retrain` | weekly | re-download archives if changed → rebuild canonical data → recompute ratings/features → walk-forward backtest → train → promote only if the new model is no worse on matches the champion never saw → research programme → daily |
| `ace rollback --tour atp` | if needed | retire the current champion and restore its predecessor |

`scripts/crontab.example` has a ready schedule. All settings are environment variables
(`ACE_DATABASE_URL`, `ACE_DATA_DIR`, `ACE_ARTIFACT_DIR`, mirror URLs, `ACE_HTTP_MIN_INTERVAL`; see
`backend/ace/config.py`).

### Always-on bot (GitHub Actions)

`.github/workflows/ace-bot.yml` runs the whole loop with no server: collectors and forecasts every 30 minutes,
a full retrain every Monday (backtest → backtest gate → research), and the live gate that lets a shadow model
version replace the champion only after it clearly wins on graded live matches. Progress is published to
[`docs/STATUS.md`](docs/STATUS.md) hourly (when something changed). Run it by hand from the Actions tab ("Run workflow",
mode `tick`, `retrain` or `bootstrap`). The same steps run on any Linux server with `scripts/bot.sh`.

## Dashboard sections

| Section | Contents |
|---------|----------|
| **Command Center** | Next-30-hour forecasts, highest-confidence and closest-to-50/50 matchups, live tournament overview, walk-forward performance headline, live track record, data freshness |
| **Match Predictions** | Every discovered match with probability, confidence and filters; per-match analysis (factor attribution, model components, serve/return matchup, style, H2H, set-score distribution, exact inputs and timestamp); matchup simulator for any two players and context |
| **Player Intelligence** | Power ratings (overall/surface Elo, Glicko RD, official rank), profiles with rating history, form, serve/return profile, surface record, season trends, recent results |
| **Tournament Center** | Live draws with forecasts; completed events with each match's out-of-sample forecast next to the closing market |
| **Model Lab** | Walk-forward leaderboard, market comparison, calibration, season-by-season log loss, slice analysis, feature importances, ensemble weights by context, version registry |
| **Prediction Tracker** | Frozen live forecast ledger with automatic grading, live calibration and drift test; latest backtest forecasts |
| **Research Center** | Study findings (hypothesis, method, result, significance, recommendation, limitations); ask-the-agent; data quality, coverage, entity resolution, ingest runs, system log |

## Documentation

* [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md): components, data flow, schema, models
* [docs/DECISIONS.md](docs/DECISIONS.md): design decisions and their reasons
* [docs/DATA_SOURCES.md](docs/DATA_SOURCES.md): sources, licences, coverage, missing data
* [docs/REPORT.md](docs/REPORT.md): per-phase build report with measured results
* [docs/PROJECT_BRIEF.md](docs/PROJECT_BRIEF.md): the original brief
