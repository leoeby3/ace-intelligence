"""PostgreSQL schema (SQLAlchemy Core).

Layering:
  ingest_runs / source_files      -> provenance of every file we pulled (checksums, timestamps)
  raw_matches                     -> rows exactly as each provider delivered them (+ run id)
  players / player_aliases        -> resolved entities, with every external id we have seen
  matches                         -> canonical, de-duplicated, validated match table
  rating_history / player_state   -> point-in-time ratings (per match) and latest snapshot
  upcoming_matches                -> discovered fixtures
  predictions                     -> immutable prediction ledger (graded later)
  model_versions / backtest_*     -> model registry and validation results
  research_findings / data_quality_reports / update_log
"""
from __future__ import annotations

from sqlalchemy import (
    JSON, BigInteger, Boolean, Column, Date, DateTime, Float, ForeignKey, Index, Integer,
    MetaData, String, Table, Text, UniqueConstraint, func,
)

metadata = MetaData()

ingest_runs = Table(
    "ingest_runs", metadata,
    Column("id", Integer, primary_key=True),
    Column("provider", String(64), nullable=False),
    Column("started_at", DateTime(timezone=True), server_default=func.now()),
    Column("finished_at", DateTime(timezone=True)),
    Column("status", String(16), default="running"),
    Column("rows_in", Integer, default=0),
    Column("rows_new", Integer, default=0),
    Column("notes", Text),
)

source_files = Table(
    "source_files", metadata,
    Column("id", Integer, primary_key=True),
    Column("run_id", Integer, ForeignKey("ingest_runs.id")),
    Column("provider", String(64)),
    Column("url", Text),
    Column("local_path", Text),
    Column("sha256", String(64)),
    Column("bytes", BigInteger),
    Column("rows", Integer),
    Column("fetched_at", DateTime(timezone=True), server_default=func.now()),
    Column("changed", Boolean),
)

players = Table(
    "players", metadata,
    Column("id", Integer, primary_key=True),
    Column("tour", String(3), nullable=False),
    Column("full_name", String(128), nullable=False),
    Column("first_name", String(64)),
    Column("last_name", String(64)),
    Column("hand", String(1)),
    Column("dob", Date),
    Column("ioc", String(3)),
    Column("height_cm", Float),
    Column("sackmann_id", BigInteger),
    Column("resolution", String(32)),  # how the identity was established
    Index("ix_players_tour_name", "tour", "full_name"),
)

player_aliases = Table(
    "player_aliases", metadata,
    Column("id", Integer, primary_key=True),
    Column("player_id", Integer, ForeignKey("players.id"), index=True),
    Column("provider", String(64)),
    Column("external_id", String(64)),
    Column("alias", String(128)),
    Column("confidence", Float),
    Column("method", String(32)),
    UniqueConstraint("provider", "external_id", name="uq_alias_provider_ext"),
)

matches = Table(
    "matches", metadata,
    Column("id", BigInteger, primary_key=True),
    Column("tour", String(3), nullable=False, index=True),
    Column("source", String(32), nullable=False),
    Column("source_key", String(96), nullable=False, unique=True),
    Column("tourney_id", String(48)),
    Column("tourney_name", String(128)),
    Column("tourney_date", Date, index=True),
    Column("match_date", Date, index=True),
    Column("date_is_estimated", Boolean),
    Column("surface", String(8)),
    Column("indoor", Boolean),
    Column("level", String(4)),
    Column("level_group", String(16)),  # slam / masters / tour / finals / team / challenger / itf / qual
    Column("is_tour_main", Boolean, index=True),
    Column("draw_size", Integer),
    Column("best_of", Integer),
    Column("round", String(8)),
    Column("round_order", Integer),
    Column("seq", BigInteger, index=True),  # global chronological order key
    Column("winner_id", Integer, ForeignKey("players.id"), index=True),
    Column("loser_id", Integer, ForeignKey("players.id"), index=True),
    Column("score", String(64)),
    Column("outcome_type", String(8)),  # complete / ret / wo / def
    Column("minutes", Float),
    Column("winner_rank", Float), Column("loser_rank", Float),
    Column("winner_rank_points", Float), Column("loser_rank_points", Float),
    Column("winner_age", Float), Column("loser_age", Float),
    Column("winner_seed", String(8)), Column("loser_seed", String(8)),
    Column("winner_entry", String(8)), Column("loser_entry", String(8)),
    *[Column(f"{s}_{k}", Float) for s in ("w", "l") for k in (
        "ace", "df", "svpt", "1stIn", "1stWon", "2ndWon", "SvGms", "bpSaved", "bpFaced")],
    Column("winner_close_prob", Float),
    Column("winner_open_prob", Float),
    Column("bookmakers", Float),
    Column("start_time_utc", DateTime(timezone=True)),
    Column("quality_flags", String(128)),
    Column("ingest_run_id", Integer),
)

rating_history = Table(
    "rating_history", metadata,
    Column("match_id", BigInteger, index=True),
    Column("player_id", Integer, index=True),
    Column("match_date", Date),
    Column("surface", String(8)),
    Column("elo", Float),
    Column("surface_elo", Float),
    Column("glicko", Float),
    Column("glicko_rd", Float),
    Column("won", Boolean),
)

player_state = Table(
    "player_state", metadata,
    Column("player_id", Integer, primary_key=True),
    Column("tour", String(3)),
    Column("as_of", Date),
    Column("state", JSON),  # full feature-state snapshot (ratings, serve/return, form ...)
)

upcoming_matches = Table(
    "upcoming_matches", metadata,
    Column("id", Integer, primary_key=True),
    Column("provider", String(32)),
    Column("external_id", String(64)),
    Column("tour", String(3)),
    Column("tournament", String(128)),
    Column("tournament_external_id", String(64)),
    Column("surface", String(8)),
    Column("level", String(16)),
    Column("best_of", Integer),
    Column("round", String(32)),
    Column("start_time_utc", DateTime(timezone=True)),
    Column("status", String(32)),
    Column("p1_name", String(128)), Column("p2_name", String(128)),
    Column("p1_id", Integer), Column("p2_id", Integer),
    Column("p1_external_id", String(64)), Column("p2_external_id", String(64)),
    Column("winner_side", Integer),  # filled once final (1 or 2)
    Column("score", String(64)),
    Column("venue", String(128)),
    Column("raw", JSON),
    Column("first_seen_at", DateTime(timezone=True), server_default=func.now()),
    Column("updated_at", DateTime(timezone=True), server_default=func.now()),
    UniqueConstraint("provider", "external_id", name="uq_upcoming_provider_ext"),
)

predictions = Table(
    "predictions", metadata,
    Column("id", Integer, primary_key=True),
    Column("created_at", DateTime(timezone=True), server_default=func.now(), index=True),
    Column("upcoming_id", Integer, ForeignKey("upcoming_matches.id"), index=True),
    Column("model_version_id", Integer),
    Column("tour", String(3)),
    Column("p1_id", Integer), Column("p2_id", Integer),
    Column("p1_name", String(128)), Column("p2_name", String(128)),
    Column("prob_p1", Float, nullable=False),
    Column("confidence", String(16)),
    Column("uncertainty", Float),
    Column("components", JSON),   # per-model probabilities
    Column("analysis", JSON),     # explanation, matchup, sets, etc.
    Column("features", JSON),     # exact inputs used
    Column("data_as_of", JSON),   # latest match date + ingest runs used
    Column("outcome", Integer),   # 1 if p1 won, 0 if p2 won, null if pending
    Column("graded_at", DateTime(timezone=True)),
)

model_versions = Table(
    "model_versions", metadata,
    Column("id", Integer, primary_key=True),
    Column("name", String(64)),
    Column("tour", String(3)),
    Column("created_at", DateTime(timezone=True), server_default=func.now()),
    Column("status", String(16)),  # champion / challenger / retired / rolled_back
    Column("config", JSON),
    Column("train_window", JSON),
    Column("metrics", JSON),
    Column("artifact_path", Text),
    Column("parent_id", Integer),
    Column("notes", Text),
)

backtest_runs = Table(
    "backtest_runs", metadata,
    Column("id", Integer, primary_key=True),
    Column("created_at", DateTime(timezone=True), server_default=func.now()),
    Column("label", String(64)),
    Column("config", JSON),
    Column("summary", JSON),
    Column("status", String(16)),
)

backtest_predictions = Table(
    "backtest_predictions", metadata,
    Column("run_id", Integer, index=True),
    Column("match_id", BigInteger, index=True),
    Column("model", String(32)),
    Column("prob_winner", Float),
)

research_findings = Table(
    "research_findings", metadata,
    Column("id", Integer, primary_key=True),
    Column("created_at", DateTime(timezone=True), server_default=func.now()),
    Column("study", String(64), index=True),
    Column("question", Text),
    Column("hypothesis", Text),
    Column("method", Text),
    Column("result", JSON),
    Column("conclusion", Text),
    Column("significant", Boolean),
    Column("recommendation", Text),
    Column("limitations", Text),
)

data_quality_reports = Table(
    "data_quality_reports", metadata,
    Column("id", Integer, primary_key=True),
    Column("created_at", DateTime(timezone=True), server_default=func.now()),
    Column("report", JSON),
)

update_log = Table(
    "update_log", metadata,
    Column("id", Integer, primary_key=True),
    Column("at", DateTime(timezone=True), server_default=func.now()),
    Column("component", String(64)),
    Column("event", String(64)),
    Column("detail", JSON),
)

# ---------------------------------------------------------------------------
# External factors (venues, weather, travel, availability/injury, news).
# Every row records where it came from; see docs/DATA_SOURCES.md.
# ---------------------------------------------------------------------------

venues = Table(
    "venues", metadata,
    Column("id", Integer, primary_key=True),
    Column("geonameid", BigInteger, unique=True),
    Column("city", String(128)),
    Column("country", String(2)),
    Column("lat", Float),
    Column("lon", Float),
    Column("elevation_m", Float),
    Column("timezone", String(64)),
    Column("source", String(32), default="geonames"),
)

tourney_venues = Table(
    "tourney_venues", metadata,
    Column("tour", String(3), primary_key=True),
    Column("tourney_id", String(64), primary_key=True),
    Column("tourney_name", String(128)),
    Column("year", Integer),
    Column("start_date", Date),
    Column("end_date", Date),
    Column("venue_id", Integer, ForeignKey("venues.id")),
    Column("method", String(32)),
    Column("confidence", Float),
)

weather_stations = Table(
    "weather_stations", metadata,
    Column("id", String(16), primary_key=True),  # Meteostat station id
    Column("name", String(128)),
    Column("country", String(2)),
    Column("lat", Float),
    Column("lon", Float),
    Column("elevation_m", Float),
    Column("daily_start", Date),
    Column("daily_end", Date),
    Column("fetched_at", DateTime(timezone=True)),
    Column("status", String(16)),  # pending / ok / missing
)

venue_stations = Table(
    "venue_stations", metadata,
    Column("venue_id", Integer, ForeignKey("venues.id"), primary_key=True),
    Column("station_id", String(16), primary_key=True),
    Column("distance_km", Float),
    Column("rank", Integer),
)

weather_daily = Table(
    "weather_daily", metadata,
    Column("station_id", String(16), primary_key=True),
    Column("date", Date, primary_key=True),
    Column("tavg", Float), Column("tmin", Float), Column("tmax", Float),
    Column("prcp", Float), Column("snow", Float), Column("wdir", Float),
    Column("wspd", Float), Column("wpgt", Float), Column("pres", Float), Column("tsun", Float),
)

match_conditions = Table(
    "match_conditions", metadata,
    Column("match_id", BigInteger, primary_key=True),
    Column("venue_id", Integer),
    Column("station_id", String(16)),
    Column("station_km", Float),
    Column("elevation_m", Float),
    Column("tavg", Float), Column("tmax", Float), Column("prcp", Float),
    Column("wspd", Float), Column("wpgt", Float), Column("pres", Float),
)

player_events = Table(
    "player_events", metadata,
    Column("id", Integer, primary_key=True),
    Column("player_id", BigInteger, index=True),
    Column("event_date", Date, index=True),
    Column("event_type", String(32)),  # retired / walkover / layoff / news_injury / news_withdrawal / news_return
    Column("detail", Text),
    Column("body_part", String(32)),
    Column("source", String(32)),
    Column("source_ref", String(256)),
    Column("confidence", Float),
    UniqueConstraint("player_id", "event_date", "event_type", "source_ref", name="uq_player_event"),
)

news_articles = Table(
    "news_articles", metadata,
    Column("id", Integer, primary_key=True),
    Column("provider", String(32)),
    Column("external_id", Text),
    Column("published_at", DateTime(timezone=True), index=True),
    Column("headline", Text),
    Column("description", Text),
    Column("url", Text),
    Column("fetched_at", DateTime(timezone=True), server_default=func.now()),
    Column("tags", JSON),
    Column("player_ids", JSON),
    UniqueConstraint("provider", "external_id", name="uq_news"),
)

crawl_log = Table(
    "crawl_log", metadata,
    Column("id", Integer, primary_key=True),
    Column("at", DateTime(timezone=True), server_default=func.now()),
    Column("job", String(32)),
    Column("url", Text),
    Column("status", Integer),
    Column("bytes", Integer),
    Column("note", Text),
)

# Shadow forecasts: other model versions (previous champion, latest challenger) score every live match too,
# so each version builds a live track record on the same matches; the live gate promotes/demotes on it.
shadow_predictions = Table(
    "shadow_predictions", metadata,
    Column("id", Integer, primary_key=True),
    Column("created_at", DateTime(timezone=True), server_default=func.now()),
    Column("prediction_id", Integer, ForeignKey("predictions.id"), index=True),
    Column("model_version_id", Integer, index=True),
    Column("prob_p1", Float, nullable=False),
    UniqueConstraint("prediction_id", "model_version_id", name="uq_shadow"),
)
