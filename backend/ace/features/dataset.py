"""Build point-in-time feature tables for both tours and persist engine state."""
from __future__ import annotations

import pickle
from pathlib import Path

import numpy as np
import pandas as pd
from sqlalchemy import text

from ace.config import get_logger, settings
from ace.db.session import copy_dataframe, get_engine, jsonable, read_sql
from ace.features.engine import FeatureEngine, run_engine

log = get_logger(__name__)


def artifact_dir() -> Path:
    d = settings.artifact_dir
    d.mkdir(parents=True, exist_ok=True)
    return d


def load_matches() -> pd.DataFrame:
    m = read_sql("SELECT * FROM matches ORDER BY seq")
    m["match_date"] = pd.to_datetime(m["match_date"])
    m["tourney_date"] = pd.to_datetime(m["tourney_date"])
    return m


def load_players() -> pd.DataFrame:
    return read_sql("SELECT id, tour, full_name, hand, dob, ioc, height_cm FROM players")


def add_bio(f: pd.DataFrame, players: pd.DataFrame) -> pd.DataFrame:
    p = players.set_index("id")
    for side in ("p1", "p2"):
        ids = f[f"{side}_id"]
        f[f"{side}_lefty"] = ids.map(p["hand"]).eq("L").astype(float)
        f[f"{side}_hand_known"] = ids.map(p["hand"]).isin(["L", "R"]).astype(float)
        f[f"{side}_height"] = ids.map(p["height_cm"])
        dob = pd.to_datetime(ids.map(p["dob"]))
        age_from_dob = (pd.to_datetime(f["match_date"]) - dob).dt.days / 365.25
        f[f"{side}_age"] = f[f"{side}_age"].fillna(age_from_dob)
    return f


def build_features(persist_db: bool = True) -> dict[str, pd.DataFrame]:
    m = load_matches()
    players = load_players()
    out = {}
    for tour in settings.tours:
        hist: list = []
        eng, f = run_engine(m, tour, history=hist)
        f = add_bio(f, players)
        f.to_parquet(artifact_dir() / f"features_{tour}.parquet")
        with open(artifact_dir() / f"engine_{tour}.pkl", "wb") as fh:
            pickle.dump(eng, fh, protocol=pickle.HIGHEST_PROTOCOL)
        out[tour] = f
        if persist_db:
            _persist_history(tour, hist)
            _persist_state(eng, tour, players)
    return out


def load_engine(tour: str) -> FeatureEngine:
    with open(artifact_dir() / f"engine_{tour}.pkl", "rb") as fh:
        return pickle.load(fh)


def load_features(tour: str) -> pd.DataFrame:
    f = pd.read_parquet(artifact_dir() / f"features_{tour}.parquet")
    f["match_date"] = pd.to_datetime(f["match_date"])
    return f


def _persist_history(tour: str, hist: list) -> None:
    h = pd.DataFrame(hist, columns=["match_id", "player_id", "match_date", "surface", "elo",
                                    "surface_elo", "glicko", "glicko_rd", "won"])
    eng = get_engine()
    with eng.begin() as conn:
        conn.execute(text("DELETE FROM rating_history WHERE player_id IN "
                          "(SELECT id FROM players WHERE tour = :t)"), {"t": tour})
    h["match_date"] = pd.to_datetime(h["match_date"]).dt.date
    copy_dataframe(h, "rating_history", eng)
    log.info("rating_history[%s]: %d rows", tour, len(h))


def _persist_state(fe: FeatureEngine, tour: str, players: pd.DataFrame) -> None:
    """Snapshot current state for players active in the last 3 years."""
    cutoff = fe.last_day - 3 * 365
    rows = []
    for pid, s in fe.players.items():
        if not s.recent or s.recent[-1][0] < cutoff:
            continue
        last_day = s.recent[-1][0]
        feats = {surf: fe.player_features(pid, surf, fe.last_day, "") for surf in ("Hard", "Clay", "Grass")}
        state = {
            "elo": s.elo, "elo_n": s.n, "welo": s.welo, "glicko": s.g_r, "glicko_rd": fe._rd_now(s, fe.last_day),
            "surface_elo": dict(s.selo), "surface_n": dict(s.sn), "rank": s.rank, "rank_points": s.rank_points,
            "last_match_day": pd.Timestamp.fromordinal(last_day).date().isoformat(),
            "tour_main_n": s.tour_main_n,
            "by_surface": feats,
        }
        rows.append({"player_id": pid, "tour": tour,
                     "as_of": pd.Timestamp.fromordinal(fe.last_day).date(), "state": jsonable(state)})
    eng = get_engine()
    import json
    df = pd.DataFrame(rows)
    df["state"] = df["state"].map(json.dumps)
    with eng.begin() as conn:
        conn.execute(text("DELETE FROM player_state WHERE tour = :t"), {"t": tour})
    copy_dataframe(df, "player_state", eng)
    log.info("player_state[%s]: %d active players", tour, len(df))
