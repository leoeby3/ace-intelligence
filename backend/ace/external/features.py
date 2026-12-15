"""Point-in-time external-factor features: availability/injury history, travel, playing conditions.

All values for a match use only information from strictly earlier dates (the conditions on the
match day itself are known beforehand via forecasts, so they are allowed). Built from *all*
levels (ITF, Challenger, qualifying, tour) so that a player's travel and injury history is complete.

Output: one row per tour-level feature row (match_id), with p1_*/p2_* values and x_* columns
that are antisymmetric under swapping the players, ready for the walk-forward studies.
"""
from __future__ import annotations

from datetime import datetime
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd

from ace.config import get_logger
from ace.db import schema
from ace.db.session import copy_dataframe, get_engine, init_db, read_sql
from ace.external.venues import haversine_km

log = get_logger(__name__)

LAYOFF_DAYS = 60
OFFSEASON_DISCOUNT = 45  # a gap that spans Christmas includes the normal off-season


def _effective_gap(prev: pd.Series, cur: pd.Series) -> pd.Series:
    """Days between matches, minus the off-season for each Christmas inside the gap."""
    gap = (cur - prev).dt.days
    xmas = (cur.dt.year - prev.dt.year) - ((prev.dt.month == 12) & (prev.dt.day > 25)).astype(float) \
        - ((cur.dt.month < 12) | (cur.dt.day < 25)).astype(float) + 1
    return gap - OFFSEASON_DISCOUNT * xmas.clip(lower=0).fillna(0)
HOT_C, WINDY_KMH, HIGH_M = 30.0, 20.0, 700.0
SHRINK_N = 20.0


def _long_form(player_ids: list[int] | None = None) -> pd.DataFrame:
    where, params = "", None
    if player_ids is not None:
        where, params = "WHERE m.winner_id = ANY(:p) OR m.loser_id = ANY(:p)", {"p": [int(x) for x in player_ids]}
    m = read_sql(f"""SELECT m.id AS match_id, m.tour, m.tourney_id, m.match_date, m.seq, m.winner_id, m.loser_id,
                           m.outcome_type, m.level_group, tv.venue_id, v.lat, v.lon, v.timezone
                    FROM matches m
                    LEFT JOIN tourney_venues tv ON tv.tour = m.tour AND tv.tourney_id = m.tourney_id
                    LEFT JOIN venues v ON v.id = tv.venue_id {where}""", params)
    m["match_date"] = pd.to_datetime(m["match_date"]).astype("datetime64[ns]")
    w = m.rename(columns={"winner_id": "player_id", "loser_id": "opp_id"}).assign(won=1)
    lo = m.rename(columns={"loser_id": "player_id", "winner_id": "opp_id"}).assign(won=0)
    L = pd.concat([w, lo], ignore_index=True)
    if player_ids is not None:
        L = L[L["player_id"].isin(player_ids)]
    L = L[L["outcome_type"] != "def"]  # defaults are disciplinary, not availability
    return L.sort_values(["player_id", "match_date", "seq"]).reset_index(drop=True)


def _availability(L: pd.DataFrame) -> pd.DataFrame:
    """Per (player, match): retirement/walkover history and layoff/return status, strictly before the date."""
    ev = L[(L["won"] == 0) & L["outcome_type"].isin(["ret", "wo"])][["player_id", "match_date", "outcome_type"]]
    ev = ev.sort_values(["player_id", "match_date"]).copy()
    ev["k"] = ev.groupby("player_id").cumcount() + 1
    out = L[["match_id", "player_id", "match_date"]].copy()
    out = out.sort_values("match_date")
    ev = ev.sort_values("match_date")
    a = pd.merge_asof(out, ev.rename(columns={"match_date": "last_retwo"}), left_on="match_date",
                      right_on="last_retwo", by="player_id", allow_exact_matches=False, direction="backward")
    out["days_since_retwo"] = (a["match_date"] - a["last_retwo"]).dt.days.to_numpy()
    out["last_retwo_type"] = a["outcome_type"].to_numpy()
    k_now = a["k"].fillna(0).to_numpy()
    back = out[["player_id", "match_date"]].copy()
    back["t"] = (back["match_date"] - pd.Timedelta(days=365)).astype("datetime64[ns]")
    b = pd.merge_asof(back.sort_values("t"), ev[["player_id", "match_date", "k"]].rename(columns={"match_date": "e"}),
                      left_on="t", right_on="e", by="player_id", allow_exact_matches=False, direction="backward")
    b = b.set_index(back.sort_values("t").index).reindex(out.index)
    out["retwo_365"] = k_now - b["k"].fillna(0).to_numpy()

    # layoffs: gaps between distinct match dates
    d = L[["player_id", "match_date", "won", "outcome_type"]].copy()
    d["retwo"] = ((d["won"] == 0) & d["outcome_type"].isin(["ret", "wo"])).astype(int)
    days = d.groupby(["player_id", "match_date"], as_index=False)["retwo"].max().sort_values(["player_id", "match_date"])
    days["prev_date"] = days.groupby("player_id")["match_date"].shift()
    days["prev_retwo"] = days.groupby("player_id")["retwo"].shift().fillna(0)
    days["gap"] = _effective_gap(days["prev_date"], days["match_date"])
    days["is_return"] = days["gap"] >= LAYOFF_DAYS
    ret = days[days["is_return"]][["player_id", "match_date", "gap", "prev_retwo"]].rename(
        columns={"match_date": "return_date", "gap": "layoff_days", "prev_retwo": "layoff_after_retwo"})
    c = pd.merge_asof(out.sort_values("match_date"), ret.sort_values("return_date"), left_on="match_date",
                      right_on="return_date", by="player_id", allow_exact_matches=True, direction="backward")
    c.index = out.sort_values("match_date").index
    c = c.reindex(out.index)
    out["days_since_return"] = (c["match_date"] - c["return_date"]).dt.days.to_numpy()
    out["layoff_days"] = c["layoff_days"].to_numpy()
    out["layoff_after_retwo"] = c["layoff_after_retwo"].to_numpy()
    # matches played since the return (before this one)
    days["n"] = 1
    days["cum_days"] = days.groupby("player_id")["n"].cumsum()
    e = pd.merge_asof(out.sort_values("match_date"), days[["player_id", "match_date", "cum_days"]].sort_values("match_date"),
                      on="match_date", by="player_id", allow_exact_matches=False, direction="backward")
    e.index = out.sort_values("match_date").index
    e = e.reindex(out.index)
    r2 = pd.merge_asof(out.sort_values("match_date"),
                       days[days["is_return"]][["player_id", "match_date", "cum_days"]].rename(
                           columns={"match_date": "rd", "cum_days": "cum_at_return"}).sort_values("rd"),
                       left_on="match_date", right_on="rd", by="player_id", allow_exact_matches=True, direction="backward")
    r2.index = out.sort_values("match_date").index
    r2 = r2.reindex(out.index)
    out["days_played_since_return"] = (e["cum_days"] - r2["cum_at_return"] + 1).where(r2["rd"].notna()).to_numpy()
    return out


_OFFSETS: dict[tuple[str, str], float] = {}


def _utc_offset_h(tz: str | None, d: pd.Timestamp) -> float:
    if not isinstance(tz, str):
        return np.nan
    k = (tz, d.strftime("%Y-%m"))
    if k not in _OFFSETS:
        try:
            off = datetime(d.year, d.month, 15, 12, tzinfo=ZoneInfo(tz)).utcoffset()
            _OFFSETS[k] = off.total_seconds() / 3600 if off is not None else np.nan
        except Exception:
            _OFFSETS[k] = np.nan
    return _OFFSETS[k]


def _travel(L: pd.DataFrame) -> pd.DataFrame:
    """Per (player, match): distance and time-zone shift from the previous event's venue."""
    ev = (L.groupby(["player_id", "tour", "tourney_id"], as_index=False)
          .agg(start=("match_date", "min"), end=("match_date", "max"), lat=("lat", "first"),
               lon=("lon", "first"), tz=("timezone", "first"))
          .sort_values(["player_id", "start", "end"]))
    ev["off"] = [_utc_offset_h(t, s) for t, s in zip(ev["tz"], ev["start"])]
    g = ev.groupby("player_id")
    for c in ("lat", "lon", "off", "end"):
        ev["prev_" + c] = g[c].shift()
    ev["travel_km"] = haversine_km(ev["prev_lat"], ev["prev_lon"], ev["lat"], ev["lon"])
    dz = (ev["off"] - ev["prev_off"]).abs()
    ev["tz_shift_h"] = np.minimum(dz, 24 - dz)  # +13 to -10 is a 1-hour shift across the date line
    ev["days_between_events"] = (ev["start"] - ev["prev_end"]).dt.days
    out = L[["match_id", "player_id", "tour", "tourney_id", "match_date"]].merge(
        ev[["player_id", "tour", "tourney_id", "start", "travel_km", "tz_shift_h", "days_between_events"]],
        on=["player_id", "tour", "tourney_id"], how="left")
    out["days_at_event"] = (out["match_date"] - out["start"]).dt.days
    return out[["match_id", "player_id", "travel_km", "tz_shift_h", "days_between_events", "days_at_event"]]


def _condition_skill(tour_rows: pd.DataFrame) -> pd.DataFrame:
    """Shrunk point-in-time residual (wins minus Elo expectation) in hot / windy / high-altitude matches."""
    f = tour_rows
    pe = 1 / (1 + 10 ** (-(f["p1_elo"] - f["p2_elo"]) / 400))
    flags = {"heat": (f["tmax"] >= HOT_C) & ~f["indoor"].astype(bool),
             "wind": (f["wspd"] >= WINDY_KMH) & ~f["indoor"].astype(bool),
             "alt": f["elevation_m"] >= HIGH_M}
    res = {}
    for side, sgn in (("p1", 1), ("p2", -1)):
        pid = f[f"{side}_id"]
        r = (f["y"] - pe) * sgn  # residual from this player's perspective
        for k, fl in flags.items():
            t = pd.DataFrame({"pid": pid, "date": f["match_date"], "seq": f["seq"], "r": r.where(fl, 0.0),
                              "n": fl.astype(float), "idx": f.index, "side": side})
            res.setdefault(k, []).append(t)
    out = pd.DataFrame(index=f.index)
    for k, parts in res.items():
        t = pd.concat(parts).sort_values(["pid", "date", "seq"])
        g = t.groupby("pid")
        # cumulative sums over strictly earlier dates: subtract the same-date block
        t["cr"] = g["r"].cumsum() - t["r"]
        t["cn"] = g["n"].cumsum() - t["n"]
        same = t.groupby(["pid", "date"])
        t["cr"] = t["cr"] - (same["r"].cumsum() - t["r"])
        t["cn"] = t["cn"] - (same["n"].cumsum() - t["n"])
        t["skill"] = t["cr"] / (t["cn"] + SHRINK_N)
        for side in ("p1", "p2"):
            s = t[t["side"] == side].set_index("idx")
            out[f"{side}_{k}_skill"] = s["skill"].reindex(f.index)
            out[f"{side}_{k}_n"] = s["cn"].reindex(f.index)
    return out


RAW = ["days_since_retwo", "retwo_365", "layoff_days", "days_played_since_return", "layoff_after_retwo",
       "travel_km", "tz_shift_h", "days_between_events", "days_at_event"]
DERIVED = ["retwo_recent", "retwo_365", "returning", "injury_return", "travel", "jetlag"]


def derive(df: pd.DataFrame) -> dict[str, pd.Series]:
    """Model features from raw per-player columns (p1_*, p2_*); antisymmetric; zeros when raw is missing.
    The single definition used by the studies, model training and live forecasts."""
    def col(side, name, default):
        c = f"{side}_{name}"
        return pd.to_numeric(df[c], errors="coerce").fillna(default) if c in df else pd.Series(default, index=df.index, dtype=float)

    def recent_retwo(s):  # decays over ~3 months; 0 when no retirement/walkover on record
        return np.exp(-col(s, "days_since_retwo", 1e4) / 90.0)

    def returning(s):  # first ~10 match-days back from a layoff (off-season discounted) of >= 60 days
        on = (col(s, "days_played_since_return", 1e4) <= 10).astype(float)
        return on * np.log1p(col(s, "layoff_days", 0) / 30.0)

    def fresh(s):  # first days at a new event, within 10 days of the previous one
        return ((col(s, "days_at_event", 99) <= 4) & (col(s, "days_between_events", 99) <= 10)).astype(float)

    out = {
        "retwo_recent": recent_retwo("p1") - recent_retwo("p2"),
        "retwo_365": col("p1", "retwo_365", 0) - col("p2", "retwo_365", 0),
        "returning": returning("p1") - returning("p2"),
        "injury_return": returning("p1") * col("p1", "layoff_after_retwo", 0)
                         - returning("p2") * col("p2", "layoff_after_retwo", 0),
        "travel": np.log1p(col("p1", "travel_km", 0) / 1000.0) * fresh("p1")
                  - np.log1p(col("p2", "travel_km", 0) / 1000.0) * fresh("p2"),
        "jetlag": col("p1", "tz_shift_h", 0) * fresh("p1") - col("p2", "tz_shift_h", 0) * fresh("p2"),
    }
    return out


def per_player(L: pd.DataFrame | None = None) -> pd.DataFrame:
    """Raw external columns per (match_id, player_id), for every recorded match."""
    L = _long_form() if L is None else L
    a = _availability(L)
    t = _travel(L)
    return a.merge(t, on=["match_id", "player_id"], how="left")[["match_id", "player_id"] + RAW]


def attach(feats: pd.DataFrame, per: pd.DataFrame) -> pd.DataFrame:
    """Add p1_<raw>/p2_<raw> columns to a feature frame (training)."""
    out = feats.drop(columns=[c for c in feats.columns if c[3:] in RAW and c[:3] in ("p1_", "p2_")])
    for side in ("p1", "p2"):
        p = per.rename(columns={c: f"{side}_{c}" for c in RAW}).rename(columns={"player_id": f"{side}_id"})
        out = out.merge(p, on=["match_id", f"{side}_id"], how="left")
    return out


def serving_values(fixtures: list[dict]) -> pd.DataFrame:
    """Raw external columns for upcoming fixtures, computed with the same code as training: each fixture
    is appended to the players' history as a placeholder row and the history functions are re-run."""
    from ace.external.venues import resolve
    ids = sorted({int(fx[k]) for fx in fixtures for k in ("p1_id", "p2_id")})
    L = _long_form(ids)
    rows = []
    for i, fx in enumerate(fixtures):
        d = pd.Timestamp(fx.get("date") or pd.Timestamp.today().date())
        v = None
        try:
            v = resolve(fx.get("tournament") or "", d.year, fx.get("venue"))
        except Exception:
            v = None
        for side in ("p1", "p2"):
            rows.append({"match_id": -(i + 1), "tour": fx.get("tour", "x"), "tourney_id": f"upcoming:{fx.get('tournament')}",
                         "match_date": d, "seq": 1e9, "player_id": int(fx[f"{side}_id"]), "won": 1,
                         "outcome_type": "complete", "lat": v["lat"] if v else np.nan, "lon": v["lon"] if v else np.nan,
                         "timezone": v["timezone"] if v else None})
    if not rows:
        return pd.DataFrame()
    up = pd.DataFrame(rows)
    up["match_date"] = up["match_date"].astype("datetime64[ns]")
    # the fixture's own event must not merge with a recorded event of the same name
    LL = pd.concat([L, up], ignore_index=True).sort_values(["player_id", "match_date", "seq"]).reset_index(drop=True)
    pp = per_player(LL)
    pp = pp[pp["match_id"] < 0]
    out = []
    for i, fx in enumerate(fixtures):
        r = {}
        for side in ("p1", "p2"):
            x = pp[(pp["match_id"] == -(i + 1)) & (pp["player_id"] == int(fx[f"{side}_id"]))]
            for c in RAW:
                r[f"{side}_{c}"] = x[c].iloc[0] if len(x) else np.nan
        out.append(r)
    return pd.DataFrame(out)


def build(tour: str, feats: pd.DataFrame, L: pd.DataFrame | None = None,
          avail: pd.DataFrame | None = None, trav: pd.DataFrame | None = None) -> pd.DataFrame:
    """External features aligned to a tour's feature rows (match_id, p1_id, p2_id)."""
    L = _long_form() if L is None else L
    avail = _availability(L) if avail is None else avail
    trav = _travel(L) if trav is None else trav
    per = avail.merge(trav, on=["match_id", "player_id"], how="left")
    f = feats[["match_id", "p1_id", "p2_id", "match_date", "seq", "y", "p1_elo", "p2_elo", "indoor", "surface",
               "year", "p1_ace_rate", "p2_ace_rate", "p1_sv_rel", "p2_sv_rel"]].copy()
    f["match_date"] = pd.to_datetime(f["match_date"]).astype("datetime64[ns]")
    cond = read_sql("SELECT match_id, elevation_m, tmax, tavg, prcp, wspd, wpgt, station_km FROM match_conditions")
    f = f.merge(cond, on="match_id", how="left")
    cols = [c for c in per.columns if c not in ("match_id", "player_id", "match_date")]
    for side in ("p1", "p2"):
        p = per.rename(columns={c: f"{side}_{c}" for c in cols}).rename(columns={"player_id": f"{side}_id"})
        f = f.merge(p.drop(columns=["match_date"]), on=["match_id", f"{side}_id"], how="left")
    f = f.reset_index(drop=True)
    f = pd.concat([f, _condition_skill(f)], axis=1)
    outdoor = ~f["indoor"].astype(bool)

    x = pd.DataFrame({"match_id": f["match_id"]})
    for k, v in derive(f).items():
        x["x_" + k] = v
    hot = ((f["tmax"] >= HOT_C) & outdoor).astype(float)
    windy = ((f["wspd"] >= WINDY_KMH) & outdoor).astype(float)
    high = (f["elevation_m"].fillna(0) >= HIGH_M).astype(float)
    x["x_heat_skill"] = hot * (f["p1_heat_skill"].fillna(0) - f["p2_heat_skill"].fillna(0))
    x["x_wind_skill"] = windy * (f["p1_wind_skill"].fillna(0) - f["p2_wind_skill"].fillna(0))
    x["x_alt_skill"] = high * (f["p1_alt_skill"].fillna(0) - f["p2_alt_skill"].fillna(0))
    d_serve = f["p1_sv_rel"].fillna(0) - f["p2_sv_rel"].fillna(0)
    x["x_serve_x_alt"] = d_serve * f["elevation_m"].fillna(0).clip(0, 2500) / 1000.0
    x["x_serve_x_wind"] = d_serve * outdoor * (f["wspd"].fillna(0) / 20.0)
    x["x_serve_x_heat"] = d_serve * outdoor * ((f["tmax"].fillna(20) - 20).clip(0, 20) / 10.0)
    keep = ["match_id", "elevation_m", "tmax", "tavg", "prcp", "wspd", "station_km"] + \
           [c for c in f.columns if c.startswith(("p1_", "p2_")) and c not in feats.columns]
    return f[keep].merge(x, on="match_id")


def store_player_events(L: pd.DataFrame | None = None) -> int:
    """Write retirements, walkovers and long layoffs to player_events (source: match records)."""
    init_db()
    L = _long_form() if L is None else L
    m = read_sql("SELECT id AS match_id, tourney_name, round, score FROM matches WHERE outcome_type IN ('ret','wo')")
    rw = L[(L["won"] == 0) & L["outcome_type"].isin(["ret", "wo"])].merge(m, on="match_id")
    ev1 = pd.DataFrame({
        "player_id": rw["player_id"], "event_date": rw["match_date"].dt.date,
        "event_type": rw["outcome_type"].map({"ret": "retired", "wo": "walkover"}),
        "detail": rw["tourney_name"].astype(str) + " " + rw["round"].astype(str) + " " + rw["score"].fillna("").astype(str),
        "body_part": None, "source": "match_records", "source_ref": "match:" + rw["match_id"].astype(str),
        "confidence": np.where(rw["outcome_type"] == "ret", 0.9, 0.7)})
    d = L.groupby(["player_id", "match_date"], as_index=False).size().sort_values(["player_id", "match_date"])
    d["prev"] = d.groupby("player_id")["match_date"].shift()
    d["gap"] = _effective_gap(d["prev"], d["match_date"])
    lay = d[d["gap"] >= LAYOFF_DAYS]
    ev2 = pd.DataFrame({
        "player_id": lay["player_id"], "event_date": lay["match_date"].dt.date, "event_type": "layoff_return",
        "detail": "returned after " + (lay["match_date"] - lay["prev"]).dt.days.astype(str) + " days without a recorded match (off-season excluded from the threshold)",
        "body_part": None, "source": "match_records",
        "source_ref": "gap:" + lay["prev"].dt.strftime("%Y-%m-%d"), "confidence": 0.5})
    ev = pd.concat([ev1, ev2], ignore_index=True)
    eng = get_engine()
    with eng.begin() as c:
        c.execute(schema.player_events.delete().where(schema.player_events.c.source == "match_records"))
    copy_dataframe(ev, "player_events", eng)
    log.info("player_events (match records): %d", len(ev))
    return len(ev)
