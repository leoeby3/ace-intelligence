# PROJECT: ACE INTELLIGENCE — ADVANCED TENNIS PREDICTION & RESEARCH ENGINE
(Saved verbatim-in-substance from the user's request on 2026-12-14. Scheduled start: 12:50 AM EST, 2026-12-15.)

Role: elite interdisciplinary team (tennis data scientist, quant sports modeler, ML engineer, tennis analyst, data infra architect, forecasting specialist, senior full-stack engineer). Independently research, architect, develop and BUILD an advanced tennis intelligence and match prediction platform — not a basic prediction site. For research, analysis, forecasting and tracking only. NO automated wagering/betting execution, but architect for future integrations.

## PHASE 1 — EXTENSIVE TENNIS RESEARCH (ATP + WTA)
1. Player performance: overall win %, surface win %, recent form/trajectory, career, vs playing styles, 1st serve %, 1st/2nd serve points won, return points won, BP conversion, BP saved, ace & DF rates, service games held, return games won, tiebreaks, pressure, match length/endurance, consistency/volatility.
2. Surfaces: hard, clay, grass, indoor hard, outdoor hard — effect on serve, rally length, movement, matchups.
3. Head-to-head: overall, by surface, recent, tendencies — and whether H2H is actually predictive or a misleading small sample.
4. Tournament context: Slams, Masters 1000, ATP 500/250, WTA 1000/500/250, Challengers where data is reliable, qualifying, progression & fatigue.
5. External: verified injuries/fitness, rest days, travel, time zones, weather, temperature, humidity, wind, altitude, court speed, indoor/outdoor, scheduling, previous match duration.
6. Psychological/situational: pressure, deciding sets, vs higher-ranked, as favorite vs underdog, comebacks, measurable confidence indicators.
Do not assume every variable helps — research which have genuine predictive value.

## PHASE 2 — DATA INFRASTRUCTURE
Research: Jeff Sackmann datasets (tennis_atp, tennis_wta, match charting), official ATP/WTA stats where accessible, Tennis Abstract, tennis APIs, draw/schedule sources, results, rankings & histories, match stats, surfaces, conditions, verified injury/withdrawal info.
Modular ingestion: max-history database, separate ATP/WTA, player entity resolution, tournament IDs, match stats, player histories, automated validation, duplicate detection, missing-data handling, timestamped snapshots, source attribution, DB versioning & update logs. PostgreSQL or suitable DB. New providers pluggable without rebuild.
Respect API terms, licensing, robots, rate limits. Never fabricate data or pretend a source provides what it doesn't.

## PHASE 3 — PREDICTION ENGINE (most important)
Multiple independent models:
A. Elo: traditional, surface-specific, dynamic, opponent-adjusted, recent-form adjusted, rating uncertainty, separate ATP/WTA.
B. ML: XGBoost, LightGBM, CatBoost, Random Forest, Logistic Regression, Gradient Boosting, neural nets where justified, Bayesian models.
C. Probabilistic: Bayesian inference, Monte Carlo, point-level & set-level simulation, Markov models, conditional probability, uncertainty estimation.
D. Ensemble of the strongest independently validated models; dynamically decide which models matter per matchup/surface/tournament/format. No unjustified averaging.

## PHASE 4 — MATCHUP INTELLIGENCE
Aggressive vs defensive baseliners, big servers vs elite returners, lefty vs righty, strong 2nd serves, shot-pattern weaknesses, rally tolerance, FH/BH, return positioning, net play, movement/defense, surface advantages. Player style profiles where data is reliable. Explain WHY a player has an advantage.

## PHASE 5 — EVERY MATCH PREDICTION
Auto-discover upcoming matches. For each: predicted winner, win prob for both, model confidence, surface analysis, form comparison, H2H, statistical advantages, weaknesses, external factors, competitiveness, expected sets, upset probability. Also: surface-adjusted advantage, serve/return advantage, Elo diff, matchup compatibility, model agreement, uncertainty.
Every prediction timestamped with the exact information available at generation. Never manufacture confidence; surface missing/unreliable info.

## PHASE 6 — BACKTESTING & VALIDATION (NON-NEGOTIABLE)
Metrics: accuracy, log loss, Brier, ROC-AUC, calibration; by surface, tournament category, ranking diff, probability bucket, underdogs, favorites, season, ATP vs WTA.
Baselines: random, ranking-based, traditional Elo, surface Elo, market-implied where legitimately available.
Chronological splits + walk-forward. No leakage, survivor bias, overfitting. Historical predictions use only info available at the time. Track each model + ensemble; model leaderboard.

## PHASE 7 — CONTINUOUS LEARNING
After each match: fetch result, compare, update metrics, error analysis, recurring weaknesses, calibration drift, evaluate whether changes help. Controlled retraining, validation, model versioning, rollback, historical versions. Data-driven discoveries (e.g. "underestimates strong returners on clay", "WTA less calibrated than ATP", "less reliable with limited recent data") — never fabricated narratives.

## PHASE 8 — ADVANCED ANALYTICS
Momentum, Bayesian ratings, dynamic surface ratings, fatigue, serve/return point sims, opponent-adjusted stats, aging curves, consistency, volatility, tournament-specific performance, ranking-vs-ability gaps, improvement/decline detection. Novel approaches; rigorously test before production.

## PHASE 9 — UI
Premium quant research terminal: dark, sophisticated typography, beautiful viz, smooth animation, responsive, strong hierarchy, fast, professional. Usability first.
Sections: 1 Command Center (today/upcoming, live tournaments, highest-confidence forecasts, key matchups, recent performance); 2 Match Predictions (all matches, ATP/WTA/tournament/surface filters, player search, prob sorting, match detail); 3 Player Intelligence (profiles, stats, Elo progression, surfaces, form, serve/return, trends); 4 Tournament Center (brackets, schedules, progression, predictions); 5 Model Lab (comparisons, backtests, accuracy, calibration, feature importance, versions, experiments); 6 Prediction Tracker (history, results, accuracy, calibration, by category); 7 Research Center (patterns, experiments, matchup research, data quality, improvement suggestions).

## PHASE 10 — AUTONOMOUS RESEARCH AGENT
Investigates questions (grass predictors, clay stats, value of form, H2H predictiveness, players underrated by rankings, biggest 90-day improvers, highest-uncertainty matchups). Steps: hypothesis → datasets → analysis → significance tests → baselines → documentation → recommend whether to influence engine. Correlation ≠ causation; state limitations.

## PHASE 11 — ARCHITECTURE
Suggested: Python, FastAPI, PostgreSQL, Redis if useful, React/Next.js + TypeScript + Tailwind, Recharts, scikit-learn, XGBoost/LightGBM, PyTorch if justified. Modular separation: acquisition, processing, features, models, ensemble, backtesting, research agent, API, frontend. Logging, tests, docs, error handling, env config.

## PHASE 12 — EXECUTION
Actually build it. Research data sources first, then: 1 architecture, 2 database, 3 ingestion, 4 historical datasets, 5 Elo baseline, 6 ML models, 7 backtesting, 8 ensemble, 9 upcoming match discovery, 10 frontend, 11 integrate engine, 12 test, 13 docs.
Work autonomously. If an API key / paid source / authorization is required, identify it clearly and build around it — don't pretend it works. No fake buttons, placeholder charts, or hardcoded sample data; visibly label any demo data.

## FINAL OBJECTIVE
Analyze the entire pro schedule automatically. Prioritize predictive accuracy over flashy claims. Ambitious research, advanced modeling, genuinely useful intelligence. Don't prematurely simplify; break into stages and execute.
At the end of each major phase: what was built, what works, actual model performance, missing data/dependencies, what's next.
