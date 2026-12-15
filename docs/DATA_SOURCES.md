# Data sources

All sources are public. Licences are respected; the system only reads data and never places bets.

| Source | What it provides | Coverage (as loaded on 2026-12-15) | Licence / terms | Access |
|--------|------------------|-------------------------------------|-----------------|--------|
| **Jeff Sackmann `tennis_atp` / `tennis_wta`**, via the Hugging Face mirror `Aneeshers/tennis-sackmann-archive` | Match results, scores, rounds, surfaces, match statistics (aces, serve points, break points…), player biographies, rankings | ATP tour level 1985 → 2026-06-07 (stats from 1991); ATP challengers/qualifying 2000+. WTA tour level 2010 → 2026-06-06; WTA ITF/qualifying 2005+ | **CC BY-NC-SA 4.0** (attribution, non-commercial, share-alike). Using this data makes the derived ratings non-commercial. | HTTPS download of CSVs; sha256 change detection; cached in `data/raw/sackmann/` |
| **`minmaxxxer/atp-wta-matches-with-odds`** (Hugging Face) | Tour-level results 2025 → present in Sackmann-like format, exact UTC start times, opening and closing odds from several bookmakers, de-vigged closing probabilities | 2025-01 → ATP 2026-12-13, WTA 2026-11-22; updated weekly | **CC BY 4.0** | HTTPS download; cached in `data/raw/odds/` |
| **ESPN public scoreboard JSON** (`site.api.espn.com/apis/site/v2/sports/tennis/{atp,wta}/scoreboard?dates=YYYYMMDD`) | Fixtures (players, round, scheduled start, venue, status) and live/final scores | Rolling window: yesterday … +10 days | Public, unauthenticated endpoint used by ESPN's own site. Used at low volume (one request per tour per day, ≥ 1 s apart, identifying user agent), and responses are cached. Used for scheduling and grading only; no data is redistributed. | `ace discover`; raw JSON cached in `data/raw/espn/<date>/` |

## Sources evaluated and not used

| Source | Reason |
|--------|--------|
| github.com / raw.githubusercontent.com / jsDelivr (Sackmann upstream) | Not reachable from the build environment (403/404; jsDelivr caps packages at 50 MB). The HF mirror is used instead; switch back with `ACE_SACKMANN_MIRROR`. |
| tennis-data.co.uk (results + odds) | 403 to automated requests. |
| Tennis Abstract (Elo, charting project) | 403; the Match Charting Project would enable shot-level style features (see *missing data*). |
| atptour.com / wtatennis.com | 403 / bot protection; terms restrict scraping. |
| SofaScore / FlashScore | 403; terms restrict scraping. |

## Data that is **not** available (and how the system copes)

| Missing input | Effect | Handling |
|---------------|--------|----------|
| Injuries, withdrawals, medical timeouts | Cannot adjust for a known injury | Retirements and walkovers in a player's recent history are features (`ret_recent`); long inactivity raises the Glicko rating deviation, which lowers confidence. |
| Weather, altitude, ball type, court-speed measurements | Conditions inferred only from results | Tournament speed index estimated from serve-points-won at each venue (3-year half-life). |
| Travel and time zones | Not modelled | — |
| Point-by-point / shot-level data (Match Charting Project, Hawk-Eye) | No rally-length or shot-pattern features | Player "style" is derived from serve/return strength and ace rate percentiles, labelled as such. |
| Odds for 2024 and earlier | Market benchmark only from 2025 | The market comparison is restricted to matches with odds and its sample size is always shown. |
| Surface in the fixture feed | Surface must be inferred for upcoming matches | Resolved from the tournament catalogue; unresolved events are flagged `context_inferred` and confidence is lowered. |
| Official rankings after the Sackmann cut-off | Only ~21% of tour-level matches after mid-June 2026 carry a ranking | The engine carries each player's last known ranking forward; remaining gaps are median-imputed (linear models) or handled natively (tree models). Ranking is a weak feature next to the ratings (see the Model Lab importances). |

## Refresh cadence

* `ace retrain` (weekly): re-downloads the archives if they changed (sha256), rebuilds the canonical tables, recomputes all ratings and features, re-runs the walk-forward backtest, trains and (if it passes the promotion rule) promotes new models, re-runs the research programme.
* `ace daily` (every few hours): fetches fixtures and results from ESPN, grades finished forecasts and forecasts new matches.
