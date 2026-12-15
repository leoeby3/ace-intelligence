"""Persistent collector: `ace crawl` runs forever, `ace crawl --once` runs whatever is due and exits.

Jobs and their intervals (state is kept in `update_log`, so a restart resumes where it left off):
  news         every 30 min   ESPN + BBC injury/withdrawal/return reports
  fixtures     every 2 h      ESPN scoreboard discovery (existing pipeline) and grading
  weather      every 1 h      download pending weather-station files (budgeted per run)
  venues       every 24 h     resolve new tournaments, assign stations, rebuild match conditions
  availability every 24 h     rebuild retirement/walkover/layoff events from match records

Each job runs in its own try/except: one failing source never stops the others. All HTTP goes
through ace.external.http.PoliteFetcher (robots.txt, per-host intervals, 429 back-off).
"""
from __future__ import annotations

import time
from datetime import datetime, timedelta, timezone

from ace.config import get_logger
from ace.db.session import init_db, log_event, read_sql

log = get_logger(__name__)


def _news():
    from ace.external.news import collect
    return collect()


def _fixtures():
    from ace.ingest.espn import discover
    from ace.learning.evaluate import grade
    from ace.learning.live_gate import run_gate
    from ace.predict.service import predict_upcoming
    out = {"fixtures": discover(), "graded": grade()}
    out["live_gate"] = run_gate()  # promote a version only if it clearly beat the champion on live matches
    out["new_predictions"] = predict_upcoming()
    return out


def _weather():
    from ace.external.conditions import fetch_weather
    return fetch_weather(budget=300)


def _venues():
    from ace.external.conditions import assign_stations, build_conditions, build_venues
    return {"venues": build_venues(), "stations": assign_stations(), "conditions": build_conditions()}


def _availability():
    from ace.external.features import store_player_events
    return {"events": store_player_events()}


JOBS = {
    "news": (_news, timedelta(minutes=30)),
    "fixtures": (_fixtures, timedelta(hours=2)),
    "weather": (_weather, timedelta(hours=1)),
    "venues": (_venues, timedelta(hours=24)),
    "availability": (_availability, timedelta(hours=24)),
}


def _last_runs() -> dict[str, datetime]:
    d = read_sql("""SELECT detail->>'job' AS job, max(at) AS at FROM update_log
                    WHERE component = 'crawler' AND event = 'job_done' GROUP BY 1""")
    return {r.job: r.at for r in d.itertuples()}


def run_due(only: list[str] | None = None, force: bool = False) -> dict:
    init_db()
    last = _last_runs()
    now = datetime.now(timezone.utc)
    out = {}
    for name, (fn, every) in JOBS.items():
        if only and name not in only:
            continue
        prev = last.get(name)
        if not force and prev is not None and now - prev < every:
            continue
        t0 = time.monotonic()
        try:
            res = fn()
            ok = True
        except Exception as e:  # keep the other jobs running
            log.exception("crawler job %s failed", name)
            res, ok = {"error": str(e)[:500]}, False
        detail = {"job": name, "ok": ok, "seconds": round(time.monotonic() - t0, 1), "result": res}
        log_event("crawler", "job_done" if ok else "job_failed", detail)
        out[name] = detail
    return out


def run_forever(poll_s: int = 60) -> None:
    log.info("crawler started; jobs: %s", ", ".join(f"{k} every {v[1]}" for k, v in JOBS.items()))
    while True:
        try:
            done = run_due()
            for k, v in done.items():
                log.info("crawler %s: ok=%s %.0fs", k, v["ok"], v["seconds"])
        except Exception:
            log.exception("crawler loop error (continuing)")
        time.sleep(poll_s)
