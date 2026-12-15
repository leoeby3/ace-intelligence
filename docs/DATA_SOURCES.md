# Data sources

All sources are public. Licences are respected; the system only reads data and never places bets.

| Source | What it provides | Coverage (as loaded on 2026-12-15) | Licence / terms | Access |
|--------|------------------|-------------------------------------|-----------------|--------|
| **Jeff Sackmann `tennis_atp` / `tennis_wta`**, via the Hugging Face mirror `Aneeshers/tennis-sackmann-archive` | Match results, scores, rounds, surfaces, match statistics (aces, serve points, break points…), player biographies, rankings | ATP tour level 1985 → 2026-06-07 (stats from 1991); ATP challengers/qualifying 2000+. WTA tour level 2010 → 2026-06-06; WTA ITF/qualifying 2005+ | **CC BY-NC-SA 4.0** (attribution, non-commercial, share-alike). Using this data makes the derived ratings non-commercial. | HTTPS download of CSVs; sha256 change detection; cached in `data/raw/sackmann/` |
| **`minmaxxxer/atp-wta-matches-with-odds`** (Hugging Face) | Tour-level results 2025 → present in Sackmann-like format, exact UTC start times, opening and closing odds from several bookmakers, de-vigged closing probabilities | 2025-01 → ATP 2026-12-13, WTA 2026-11-22; updated weekly | **CC BY 4.0** | HTTPS download; cached in `data/raw/odds/` |
| **ESPN public scoreboard JSON** (`site.api.espn.com/apis/site/v2/sports/tennis/{atp,wta}/scoreboard?dates=YYYYMMDD`) | Fixtures (players, round, scheduled start, venue, status) and live/final scores | Rolling window: yesterday … +10 days | Public, unauthenticated endpoint used by ESPN's own site. Used at low volume (one request per tour per day, ≥ 1 s apart, identifying user agent), and responses are cached. Used for scheduling and grading only; no data is redistributed. | `ace discover`; raw JSON cached in `data/raw/espn/<date>/` |
| **GeoNames `cities1000`** | City coordinates, elevation (DEM), time zone; used offline to place every tournament on a map | 1,370 venues resolved for 18,607 of 19,044 tournament editions (Slams/Masters 100%, tour 99.8%) | **CC BY 4.0** (attribution: GeoNames) | One bulk download, cached in `data/raw/geonames/` |
| **Meteostat bulk data** (`bulk.meteostat.net`) | Daily station weather: mean/max temperature, precipitation, wind, pressure | 1,971 stations within 60 km of 1,270 venues; only days with nearby matches are kept | **CC BY-NC 4.0** (attribution: Meteostat; non-commercial) | Polite fetcher (robots.txt, 1.5 s/request), resumable, `ace crawl --job weather` |
| **ESPN news JSON** (`site.api.espn.com` ATP/WTA news, `now.core.api.espn.com`) | Tennis headlines and summaries; scanned for injury / withdrawal / return phrases linked to named players | Only the latest ~50 items per feed are exposed, so history accumulates from 2026-12-15 onwards | Public endpoints used by ESPN's site; only headline, summary, link and date are stored; article text is scanned in memory and never stored or redistributed | `ace crawl --job news` every 30 min, 3 s between requests |
| **BBC Sport tennis RSS** | Tennis headlines and summaries (same scanning) | Rolling feed | Public RSS; headline, summary and link only | Every 30 min, 5 s between requests |
| **Derived from results (no new source)** | Retirements, walkovers, layoffs, returns from injury, travel distance and time-zone shift between consecutive events | 115,312 availability events since 1968 | Inherits the Sackmann licence | `ace crawl --job availability` |

## Sources evaluated and not used

| Source | Reason |
|--------|--------|
| github.com / raw.githubusercontent.com / jsDelivr (Sackmann upstream) | Not reachable from the build environment (403/404; jsDelivr caps packages at 50 MB). The HF mirror is used instead; switch back with `ACE_SACKMANN_MIRROR`. |
| tennis-data.co.uk (results + odds) | 403 to automated requests. |
| Tennis Abstract (Elo, charting project) | 403; the Match Charting Project would enable shot-level style features (see *missing data*). |
| atptour.com / wtatennis.com | 403 / bot protection; terms restrict scraping. |
| SofaScore / FlashScore | 403; terms restrict scraping. |
| Open-Meteo (archive, forecast, elevation) | Returns 429 "daily limit exceeded" from this environment's shared IP. Code uses it for match-day forecasts when it is reachable and falls back to station climatology. |
| Wikipedia API | 429 from the shared IP. |
| Guardian Open Platform | Needs an API key. |
| NOAA GHCN-Daily | Reachable; kept as a fallback for weather (not needed: Meteostat covers the venues). |
| Hugging Face datasets | No tennis injury dataset found. |

## Data that is **not** available (and how the system copes)

| Missing input | Effect | Handling |
|---------------|--------|----------|
| Medical detail of injuries; historical news | No historical injury reports before collection started | Injury history is reconstructed from results (retirements, walkovers, layoffs, returns) and used as model features. Current news reports are collected every 30 min and lower the forecast's confidence (not its probability) until enough history exists to validate them. |
| Ball type, court-speed measurements, indoor/outdoor flag | Weather does not apply to indoor events | Speed index from serve-points-won per venue; station weather and altitude per match day are stored and studied (see REPORT). |
| Point-by-point / shot-level data (Match Charting Project, Hawk-Eye) | No rally-length or shot-pattern features | Player "style" is derived from serve/return strength and ace rate percentiles, labelled as such. |
| Odds for 2024 and earlier | Market benchmark only from 2025 | The market comparison is restricted to matches with odds and its sample size is always shown. |
| Surface in the fixture feed | Surface must be inferred for upcoming matches | Resolved from the tournament catalogue; unresolved events are flagged `context_inferred` and confidence is lowered. |
| Official rankings after the Sackmann cut-off | Only ~21% of tour-level matches after mid-June 2026 carry a ranking | The engine carries each player's last known ranking forward; remaining gaps are median-imputed (linear models) or handled natively (tree models). Ranking is a weak feature next to the ratings (see the Model Lab importances). |

## Refresh cadence

* `ace retrain` (weekly): re-downloads the archives if they changed (sha256), rebuilds the canonical tables, recomputes all ratings and features, re-runs the walk-forward backtest, trains and (if it passes the promotion rule) promotes new models, re-runs the research programme.
* `ace daily` (every few hours): fetches fixtures and results from ESPN, grades finished forecasts and forecasts new matches.
