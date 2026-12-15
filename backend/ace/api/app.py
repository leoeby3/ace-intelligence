"""FastAPI backend for the ACE Intelligence dashboard."""
from __future__ import annotations

import json
import time
from datetime import datetime, timezone
from functools import wraps
from typing import Any

import numpy as np
import pandas as pd
from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

from ace.config import get_logger
from ace.db.session import jsonable, read_sql
from ace.features.dataset import artifact_dir
from ace.models.library import MODEL_INFO

log = get_logger(__name__)
app = FastAPI(title="ACE Intelligence API", version="0.1.0")
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])

_TTL: dict[str, tuple[float, Any]] = {}


def cached(seconds: int):
    def deco(fn):
        @wraps(fn)
        def wrapper(*a, **kw):
            key = fn.__name__ + json.dumps([a, kw], default=str, sort_keys=True)
            hit = _TTL.get(key)
            if hit and time.time() - hit[0] < seconds:
                return hit[1]
            v = fn(*a, **kw)
            _TTL[key] = (time.time(), v)
            return v
        return wrapper
    return deco


def records(df: pd.DataFrame) -> list[dict]:
    return jsonable(df.replace({np.nan: None}).to_dict(orient="records"))


def backtest_summary() -> dict:
    p = artifact_dir() / "backtest_summary.json"
    return json.loads(p.read_text()) if p.exists() else {}


# ------------------------------------------------------------------ health / meta
@app.get("/api/health")
def health():
    m = read_sql("SELECT tour, max(match_date) AS last, count(*) AS n FROM matches GROUP BY tour")
    return {"ok": True, "time": datetime.now(timezone.utc).isoformat(), "data": records(m)}


@app.get("/api/meta")
@cached(60)
def meta():
    m = read_sql("SELECT tour, max(match_date) AS last_match, count(*) AS matches FROM matches GROUP BY tour")
    v = read_sql("SELECT id, tour, status, created_at, train_window, notes FROM model_versions "
                 "WHERE status = 'champion' ORDER BY id DESC")
    runs = read_sql("SELECT provider, max(finished_at) AS last_fetch FROM ingest_runs WHERE status='ok' GROUP BY provider")
    disc = read_sql("SELECT max(updated_at) AS last_discovery, count(*) AS fixtures FROM upcoming_matches")
    return {"data": records(m), "champions": records(v), "fetches": records(runs), "discovery": records(disc)[0],
            "sources": [
                {"name": "Jeff Sackmann tennis_atp / tennis_wta (archive mirror)", "license": "CC BY-NC-SA 4.0",
                 "role": "historical results, match statistics, players, rankings (to June 2026)"},
                {"name": "ATP & WTA matches with odds (Hugging Face, weekly)", "license": "CC BY 4.0",
                 "role": "2025+ results, statistics, start times and bookmaker closing odds"},
                {"name": "ESPN public scoreboard feed", "license": "public, undocumented — used at low rate",
                 "role": "upcoming fixtures and live/final results"},
            ]}


# ------------------------------------------------------------------ command center
@app.get("/api/overview")
@cached(30)
def overview():
    preds = _latest_predictions()
    now = pd.Timestamp.now(tz="UTC")
    upcoming = [p for p in preds if p["status"] == "STATUS_SCHEDULED"]
    today = [p for p in upcoming if p["start_time_utc"] and pd.Timestamp(p["start_time_utc"]) < now + pd.Timedelta(hours=30)]
    top = sorted([p for p in upcoming if p["confidence"] == "high"], key=lambda p: -max(p["prob_p1"], 1 - p["prob_p1"]))[:8]
    close = sorted(upcoming, key=lambda p: abs(p["prob_p1"] - 0.5))[:6]
    tours = read_sql("""SELECT tour, tournament, surface, level, min(start_time_utc) AS start, max(start_time_utc) AS last,
                               count(*) AS matches, sum(CASE WHEN status='STATUS_FINAL' THEN 1 ELSE 0 END) AS finished
                        FROM upcoming_matches WHERE start_time_utc > now() - interval '7 days'
                        GROUP BY tour, tournament, surface, level ORDER BY min(start_time_utc)""")
    bs = backtest_summary()
    perf = {}
    for t in ("atp", "wta"):
        if t in bs:
            ens = next((r for r in bs[t]["leaderboard"] if r["model"] == "ensemble"), None)
            elo = next((r for r in bs[t]["leaderboard"] if r["model"] == "elo"), None)
            rank = next((r for r in bs[t]["leaderboard"] if r["model"] == "rank"), None)
            last_years = bs[t]["yearly_log_loss"][-3:]
            perf[t] = {"ensemble": ens, "elo": elo, "rank": rank, "eval_years": bs[t]["eval_years"],
                       "recent_years": last_years}
    from ace.learning.evaluate import live_report
    try:
        live = live_report()
    except Exception as e:  # empty ledger etc.
        live = {"n": 0, "message": str(e)}
    return {"today": today, "upcoming_count": len(upcoming), "top_confidence": top, "closest": close,
            "tournaments": records(tours), "backtest": perf, "live": jsonable(live), "meta": meta()}


def _latest_predictions(tour: str | None = None) -> list[dict]:
    q = """SELECT DISTINCT ON (u.id) u.id AS match_id, u.tour, u.tournament, u.surface, u.level, u.best_of, u.round,
                  u.start_time_utc, u.status, u.score, u.winner_side, u.p1_name, u.p2_name, u.p1_id, u.p2_id, u.venue,
                  p.id AS prediction_id, p.prob_p1, p.confidence, p.uncertainty, p.created_at,
                  p.analysis->'upset_probability' AS upset_probability,
                  p.analysis->'model_agreement' AS model_agreement,
                  p.analysis->'sets'->'expected_sets' AS expected_sets,
                  p.analysis->'competitiveness' AS competitiveness, p.outcome
           FROM upcoming_matches u JOIN predictions p ON p.upcoming_id = u.id
           WHERE (CAST(:tour AS text) IS NULL OR u.tour = :tour)
           ORDER BY u.id, p.created_at DESC"""
    d = read_sql(q, {"tour": tour})
    return records(d.sort_values("start_time_utc")) if len(d) else []


# ------------------------------------------------------------------ match predictions
@app.get("/api/matches")
def matches(tour: str | None = None, surface: str | None = None, tournament: str | None = None,
            q: str | None = None, status: str = "upcoming", sort: str = "time"):
    d = pd.DataFrame(_latest_predictions(tour))
    fixtures = read_sql("""SELECT id AS match_id, tour, tournament, surface, round, start_time_utc, status,
                                  p1_name, p2_name, p1_id, p2_id FROM upcoming_matches
                           WHERE start_time_utc > now() - interval '3 days' AND (p1_id IS NULL OR p2_id IS NULL)
                             AND status = 'STATUS_SCHEDULED'
                             AND coalesce(p1_name, 'TBD') <> 'TBD' AND coalesce(p2_name, 'TBD') <> 'TBD'""")
    if d.empty:
        return {"matches": [], "unpredicted": records(fixtures), "tournaments": []}
    if status == "upcoming":
        d = d[d["status"] == "STATUS_SCHEDULED"]
    elif status == "finished":
        d = d[d["status"] == "STATUS_FINAL"]
    if surface:
        d = d[d["surface"] == surface]
    if tournament:
        d = d[d["tournament"] == tournament]
    if q:
        ql = q.lower()
        d = d[d["p1_name"].str.lower().str.contains(ql) | d["p2_name"].str.lower().str.contains(ql)
              | d["tournament"].str.lower().str.contains(ql)]
    if sort == "probability":
        d = d.assign(_k=-(d["prob_p1"] - 0.5).abs()).sort_values("_k").drop(columns="_k")
    elif sort == "upset":
        d = d.sort_values("upset_probability", ascending=False)
    return {"matches": records(d), "unpredicted": records(fixtures),
            "tournaments": sorted(d["tournament"].dropna().unique().tolist())}


@app.get("/api/matches/{match_id}")
def match_detail(match_id: int):
    u = read_sql("SELECT * FROM upcoming_matches WHERE id = :i", {"i": match_id})
    if u.empty:
        raise HTTPException(404, "match not found")
    p = read_sql("SELECT * FROM predictions WHERE upcoming_id = :i ORDER BY created_at DESC", {"i": match_id})
    fx = records(u.drop(columns=["raw"]))[0]
    hist = records(p[["id", "created_at", "prob_p1", "confidence", "model_version_id", "outcome"]]) if len(p) else []
    latest = records(p.head(1))[0] if len(p) else None
    return {"fixture": fx, "prediction": latest, "history": hist, "context": (u["raw"].iloc[0] or {}).get("context")}


class MatchupRequest(BaseModel):
    tour: str
    p1_id: int
    p2_id: int
    surface: str = "Hard"
    best_of: int = 3
    level: str = "tour"
    indoor: bool = False


@app.post("/api/matchup")
def matchup(req: MatchupRequest):
    from ace.predict.service import predict_matchup
    if req.p1_id == req.p2_id:
        raise HTTPException(400, "choose two different players")
    try:
        return predict_matchup(req.tour, req.p1_id, req.p2_id, req.surface, req.best_of, req.level, req.indoor)
    except RuntimeError as e:
        raise HTTPException(503, str(e))


# ------------------------------------------------------------------ players
@app.get("/api/players")
@cached(120)
def players(tour: str = "atp", q: str | None = None, limit: int = 100):
    d = read_sql("""SELECT p.id, p.full_name, p.ioc, p.hand, p.dob, p.height_cm, s.state
                    FROM player_state s JOIN players p ON p.id = s.player_id WHERE s.tour = :t""", {"t": tour})
    if q:
        d = d[d["full_name"].str.lower().str.contains(q.lower(), na=False)]
    st = d["state"].map(lambda s: s if isinstance(s, dict) else json.loads(s))
    d["elo"] = st.map(lambda s: s["elo"])
    d["rank"] = st.map(lambda s: s.get("rank"))
    d["glicko_rd"] = st.map(lambda s: s.get("glicko_rd"))
    d["hard"] = st.map(lambda s: s["surface_elo"]["Hard"])
    d["clay"] = st.map(lambda s: s["surface_elo"]["Clay"])
    d["grass"] = st.map(lambda s: s["surface_elo"]["Grass"])
    d["last_match"] = st.map(lambda s: s["last_match_day"])
    d["tour_main_n"] = st.map(lambda s: s["tour_main_n"])
    last = pd.to_datetime(d["last_match"])
    d["days_inactive"] = (last.max() - last).dt.days
    if not q:
        d = d[(d["days_inactive"] <= 365) & (d["tour_main_n"] >= 5)]
    d = d.sort_values("elo", ascending=False).head(limit)
    d["elo_rank"] = range(1, len(d) + 1)
    return records(d.drop(columns=["state"]))


@app.get("/api/players/{pid}")
def player(pid: int):
    p = read_sql("SELECT * FROM players WHERE id = :i", {"i": pid})
    if p.empty:
        raise HTTPException(404, "player not found")
    s = read_sql("SELECT state, as_of FROM player_state WHERE player_id = :i", {"i": pid})
    state = None
    if len(s):
        state = s["state"].iloc[0]
        state = state if isinstance(state, dict) else json.loads(state)
    hist = read_sql("""SELECT match_date, surface, elo, surface_elo, glicko, glicko_rd, won
                       FROM rating_history WHERE player_id = :i ORDER BY match_date, match_id""", {"i": pid})
    if len(hist) > 600:
        hist = hist.iloc[np.unique(np.linspace(0, len(hist) - 1, 600).astype(int))]
    recent = read_sql("""SELECT m.id, m.match_date, m.tourney_name, m.surface, m.level_group, m.round, m.score,
                                m.winner_id = :i AS won,
                                CASE WHEN m.winner_id = :i THEN lp.full_name ELSE wp.full_name END AS opponent,
                                CASE WHEN m.winner_id = :i THEN m.loser_id ELSE m.winner_id END AS opponent_id,
                                CASE WHEN m.winner_id = :i THEN m.loser_rank ELSE m.winner_rank END AS opponent_rank
                         FROM matches m JOIN players wp ON wp.id = m.winner_id JOIN players lp ON lp.id = m.loser_id
                         WHERE m.winner_id = :i OR m.loser_id = :i ORDER BY m.seq DESC LIMIT 40""", {"i": pid})
    splits = read_sql("""SELECT surface, level_group IN ('slam','masters','tour','finals') AS tour_level,
                                sum(CASE WHEN winner_id = :i THEN 1 ELSE 0 END) AS wins,
                                sum(CASE WHEN loser_id = :i THEN 1 ELSE 0 END) AS losses
                         FROM matches WHERE (winner_id = :i OR loser_id = :i) AND outcome_type <> 'wo'
                         GROUP BY 1, 2""", {"i": pid})
    yearly = read_sql("""
        SELECT extract(year FROM match_date)::int AS year,
               sum(CASE WHEN winner_id = :i THEN 1 ELSE 0 END) AS wins, count(*) AS matches,
               sum(CASE WHEN winner_id = :i THEN "w_1stWon" + "w_2ndWon" ELSE "l_1stWon" + "l_2ndWon" END) AS sv_won,
               sum(CASE WHEN winner_id = :i THEN w_svpt ELSE l_svpt END) AS sv_pts,
               sum(CASE WHEN winner_id = :i THEN l_svpt - "l_1stWon" - "l_2ndWon" ELSE w_svpt - "w_1stWon" - "w_2ndWon" END) AS rt_won,
               sum(CASE WHEN winner_id = :i THEN l_svpt ELSE w_svpt END) AS rt_pts,
               sum(CASE WHEN winner_id = :i THEN w_ace ELSE l_ace END) AS aces,
               sum(CASE WHEN winner_id = :i THEN w_df ELSE l_df END) AS dfs,
               sum(CASE WHEN winner_id = :i THEN "w_1stIn" ELSE "l_1stIn" END) AS first_in,
               sum(CASE WHEN winner_id = :i THEN "w_bpSaved" ELSE "l_bpSaved" END) AS bp_saved,
               sum(CASE WHEN winner_id = :i THEN "w_bpFaced" ELSE "l_bpFaced" END) AS bp_faced,
               sum(CASE WHEN winner_id = :i THEN "l_bpFaced" - "l_bpSaved" ELSE "w_bpFaced" - "w_bpSaved" END) AS bp_won,
               sum(CASE WHEN winner_id = :i THEN "l_bpFaced" ELSE "w_bpFaced" END) AS bp_chances
        FROM matches WHERE (winner_id = :i OR loser_id = :i) AND outcome_type <> 'wo'
          AND w_svpt IS NOT NULL AND l_svpt IS NOT NULL
        GROUP BY 1 ORDER BY 1""", {"i": pid})
    if len(yearly):
        y = yearly
        yearly = pd.DataFrame({"year": y["year"], "matches": y["matches"], "win_rate": y["wins"] / y["matches"],
                               "serve_pts_won": y["sv_won"] / y["sv_pts"], "return_pts_won": y["rt_won"] / y["rt_pts"],
                               "ace_rate": y["aces"] / y["sv_pts"], "df_rate": y["dfs"] / y["sv_pts"],
                               "first_in": y["first_in"] / y["sv_pts"], "bp_saved": y["bp_saved"] / y["bp_faced"],
                               "bp_conv": y["bp_won"] / y["bp_chances"]})
    style = None
    if state:
        from ace.predict.explain import percentile, style_profile
        from ace.predict.service import style_refs
        try:
            refs = style_refs(p["tour"].iloc[0])
            f = state["by_surface"]["Hard"]
            style = style_profile(percentile(refs["sv"], f["sv_rel"]), percentile(refs["rt"], f["rt_rel"]),
                                  percentile(refs["ace"], f["ace_rate"]), f["stat_w"])
        except Exception as e:
            log.warning("style failed: %s", e)
    events = read_sql("""SELECT event_date, event_type, body_part, detail, source, source_ref, confidence
                         FROM player_events WHERE player_id = :i ORDER BY event_date DESC LIMIT 60""", {"i": pid})
    return {"player": records(p)[0], "state": jsonable(state), "as_of": str(s["as_of"].iloc[0]) if len(s) else None,
            "rating_history": records(hist), "recent_matches": records(recent), "surface_splits": records(splits),
            "yearly": records(yearly) if isinstance(yearly, pd.DataFrame) else [], "style": jsonable(style),
            "availability_events": records(events)}


# ------------------------------------------------------------------ tournaments
@app.get("/api/tournaments")
@cached(60)
def tournaments(tour: str | None = None):
    cur = read_sql("""SELECT tour, tournament, tournament_external_id, surface, level, min(start_time_utc) AS start,
                             max(start_time_utc) AS last, count(*) AS matches,
                             sum(CASE WHEN status='STATUS_FINAL' THEN 1 ELSE 0 END) AS finished, max(venue) AS venue
                      FROM upcoming_matches WHERE (CAST(:t AS text) IS NULL OR tour = :t)
                      GROUP BY tour, tournament, tournament_external_id, surface, level
                      ORDER BY min(start_time_utc) DESC""", {"t": tour})
    hist = read_sql("""SELECT tour, tourney_id, tourney_name, surface, level_group, min(match_date) AS start,
                              max(match_date) AS last, count(*) AS matches
                       FROM matches WHERE match_date >= (SELECT max(match_date) FROM matches) - interval '120 days'
                         AND level_group IN ('slam','masters','tour','finals') AND (CAST(:t AS text) IS NULL OR tour = :t)
                       GROUP BY tour, tourney_id, tourney_name, surface, level_group ORDER BY max(match_date) DESC""",
                    {"t": tour})
    return {"live": records(cur), "recent": records(hist)}


@app.get("/api/tournaments/live/{tour}/{external_id}")
def live_tournament(tour: str, external_id: str):
    preds = pd.DataFrame(_latest_predictions(tour))
    u = read_sql("""SELECT id AS match_id, tournament, round, start_time_utc, status, p1_name, p2_name, p1_id, p2_id,
                           winner_side, score, surface FROM upcoming_matches
                    WHERE tour = :t AND tournament_external_id = :e ORDER BY start_time_utc""", {"t": tour, "e": external_id})
    if len(preds):
        u = u.merge(preds[["match_id", "prob_p1", "confidence", "outcome"]], on="match_id", how="left")
    return {"matches": records(u)}


ROUND_ORDER_SQL = """CASE round WHEN 'R128' THEN 1 WHEN 'R64' THEN 2 WHEN 'R32' THEN 3 WHEN 'R16' THEN 4
                     WHEN 'RR' THEN 4.5 WHEN 'QF' THEN 5 WHEN 'SF' THEN 6 WHEN 'BR' THEN 6.5 WHEN 'F' THEN 7 ELSE 0 END"""


@app.get("/api/tournaments/history/{tour}/{tourney_id}")
def tournament_history(tour: str, tourney_id: str):
    run = read_sql("SELECT max(id) AS r FROM backtest_runs WHERE status='ok'")
    rid = int(run["r"].iloc[0]) if len(run) and run["r"].iloc[0] is not None else -1
    d = read_sql(f"""SELECT m.id, m.round, m.match_date, m.score, m.winner_id, m.loser_id,
                            wp.full_name AS winner, lp.full_name AS loser, m.winner_rank, m.loser_rank,
                            bp.prob_winner AS model_prob_winner, m.winner_close_prob AS market_prob_winner,
                            {ROUND_ORDER_SQL} AS ro
                     FROM matches m JOIN players wp ON wp.id = m.winner_id JOIN players lp ON lp.id = m.loser_id
                     LEFT JOIN backtest_predictions bp ON bp.match_id = m.id AND bp.model = 'ensemble' AND bp.run_id = :r
                     WHERE m.tour = :t AND m.tourney_id = :tid AND m.round !~ '^Q[0-9]$'
                     ORDER BY ro, m.match_num""", {"t": tour, "tid": tourney_id, "r": rid})
    return {"matches": records(d.drop(columns=["ro"]))}


# ------------------------------------------------------------------ model lab
@app.get("/api/model-lab")
@cached(60)
def model_lab():
    bs = backtest_summary()
    versions = read_sql("SELECT id, tour, name, status, created_at, train_window, notes, parent_id, "
                        "metrics->'ensemble' AS ensemble_metrics FROM model_versions ORDER BY id DESC")
    runs = read_sql("SELECT id, created_at, label, status, config FROM backtest_runs ORDER BY id DESC LIMIT 20")
    from ace.learning.evaluate import backtest_drift
    drift = {t: backtest_drift(t) for t in ("atp", "wta")}
    return {"summary": bs, "model_info": MODEL_INFO, "versions": records(versions), "runs": records(runs),
            "season_metrics": jsonable(drift)}


# ------------------------------------------------------------------ tracker
@app.get("/api/tracker")
def tracker(limit: int = 200):
    from ace.learning.evaluate import ledger, live_report
    led = ledger(final_only=False)
    live = live_report()
    run = read_sql("SELECT max(id) AS r FROM backtest_runs WHERE status='ok'")
    rid = run["r"].iloc[0]
    back = pd.DataFrame()
    if rid is not None:
        back = read_sql("""SELECT m.match_date, m.tour, m.tourney_name, m.surface, m.round, wp.full_name AS winner,
                                  lp.full_name AS loser, bp.prob_winner, m.winner_close_prob AS market_prob_winner
                           FROM backtest_predictions bp JOIN matches m ON m.id = bp.match_id
                           JOIN players wp ON wp.id = m.winner_id JOIN players lp ON lp.id = m.loser_id
                           WHERE bp.run_id = :r AND bp.model = 'ensemble'
                           ORDER BY m.match_date DESC, m.seq DESC LIMIT :l""", {"r": int(rid), "l": limit})
    cols = ["upcoming_id", "created_at", "tour", "tournament", "surface", "round", "start_time_utc", "p1_name",
            "p2_name", "prob_p1", "confidence", "outcome", "score"]
    return {"live_ledger": records(led[cols]) if len(led) else [], "live_report": jsonable(live),
            "backtest_recent": records(back), "backtest_summary": {
                t: {k: v for k, v in s.items() if k in ("eval_years", "n_matches", "slices", "yearly_log_loss")}
                for t, s in backtest_summary().items() if isinstance(s, dict)}}


# ------------------------------------------------------------------ research
@app.get("/api/research")
def research():
    d = read_sql("""SELECT DISTINCT ON (study) id, created_at, study, question, hypothesis, method, result,
                           conclusion, significant, recommendation, limitations
                    FROM research_findings ORDER BY study, created_at DESC""")
    return {"findings": records(d)}


class Ask(BaseModel):
    question: str
    tour: str | None = None


@app.post("/api/research/ask")
def research_ask(a: Ask):
    from ace.research.agent import ask
    return ask(a.question, a.tour)


@app.get("/api/data-quality")
@cached(120)
def data_quality():
    rep = read_sql("SELECT created_at, report FROM data_quality_reports ORDER BY id DESC LIMIT 1")
    runs = read_sql("SELECT id, provider, started_at, finished_at, status, rows_in, rows_new, notes "
                    "FROM ingest_runs ORDER BY id DESC LIMIT 20")
    files = read_sql("SELECT provider, count(*) AS files, sum(bytes) AS bytes, max(fetched_at) AS last_fetch "
                     "FROM source_files GROUP BY provider")
    cov = read_sql("""SELECT tour, extract(year FROM match_date)::int AS year, count(*) AS matches,
                             avg(CASE WHEN w_svpt IS NOT NULL THEN 1.0 ELSE 0 END) AS stats_coverage,
                             avg(CASE WHEN minutes IS NOT NULL THEN 1.0 ELSE 0 END) AS minutes_coverage,
                             avg(CASE WHEN winner_close_prob IS NOT NULL THEN 1.0 ELSE 0 END) AS odds_coverage
                      FROM matches WHERE is_tour_main GROUP BY 1, 2 ORDER BY 1, 2""")
    aliases = read_sql("SELECT provider, method, count(*) AS n, avg(confidence) AS conf FROM player_aliases GROUP BY 1, 2")
    log_ = read_sql("SELECT at, component, event, detail FROM update_log ORDER BY id DESC LIMIT 30")
    return {"report": records(rep)[0] if len(rep) else None, "ingest_runs": records(runs), "files": records(files),
            "coverage": records(cov), "entity_resolution": records(aliases), "update_log": records(log_)}


@app.get("/api/external/status")
@cached(60)
def external_status():
    """What the external-data collector has gathered, and when each job last ran."""
    q = lambda s: read_sql(s)  # noqa: E731
    counts = q("""SELECT
        (SELECT count(*) FROM venues) AS venues,
        (SELECT count(*) FROM tourney_venues) AS events_with_venue,
        (SELECT count(DISTINCT (tour, tourney_id)) FROM matches WHERE level_group <> 'team') AS events,
        (SELECT count(*) FROM weather_stations WHERE status = 'ok') AS stations_ok,
        (SELECT count(*) FROM weather_stations WHERE status = 'pending') AS stations_pending,
        (SELECT count(*) FROM weather_daily) AS weather_days,
        (SELECT count(*) FROM match_conditions) AS matches_with_venue,
        (SELECT count(tmax) FROM match_conditions) AS matches_with_weather,
        (SELECT count(*) FROM news_articles) AS news_articles,
        (SELECT count(*) FROM crawl_log WHERE at > now() - interval '24 hours') AS requests_24h""")
    events = q("SELECT source, event_type, count(*) AS n, max(event_date) AS latest FROM player_events GROUP BY 1, 2 ORDER BY 1, 2")
    jobs = q("""SELECT DISTINCT ON (detail->>'job') detail->>'job' AS job, at, event, detail->'seconds' AS seconds,
                       detail->'result' AS result FROM update_log WHERE component = 'crawler'
                ORDER BY detail->>'job', at DESC""")
    hosts = q("""SELECT split_part(split_part(url, '://', 2), '/', 1) AS host, count(*) AS requests,
                        sum(CASE WHEN status = 200 THEN 1 ELSE 0 END) AS ok, max(at) AS last
                 FROM crawl_log GROUP BY 1 ORDER BY 2 DESC""")
    return {"counts": records(counts)[0], "player_events": records(events), "jobs": records(jobs), "hosts": records(hosts)}


@app.get("/api/external/news")
@cached(60)
def external_news(limit: int = Query(100, le=500), injury_only: bool = False):
    arts = read_sql("""SELECT id, provider, published_at, headline, description, url, tags FROM news_articles
                       ORDER BY published_at DESC NULLS LAST LIMIT :n""", {"n": limit})
    if injury_only and len(arts):
        arts = arts[arts["tags"].map(lambda t: bool(t and (t.get("injury") or t.get("withdrawal"))))]
    ev = read_sql("""SELECT e.event_date, e.event_type, e.body_part, e.detail, e.source, e.source_ref, e.player_id,
                            p.full_name, e.confidence
                     FROM player_events e JOIN players p ON p.id = e.player_id
                     WHERE e.source <> 'match_records' ORDER BY e.event_date DESC LIMIT 200""")
    return {"articles": records(arts), "reports": records(ev)}
