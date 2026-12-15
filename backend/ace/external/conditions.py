"""Venues, weather and per-match playing conditions.

Pipeline (each step is idempotent and resumable):
  build_venues()    every tournament instance -> venue (GeoNames; see venues.py)
  assign_stations() each venue -> up to 3 nearest Meteostat stations with daily data (<= 60 km)
  fetch_weather()   download station daily files from bulk.meteostat.net (CC BY-NC 4.0), within a
                    per-run budget, keeping only dates on which matches were played nearby
  build_conditions() each match -> weather on its date at the nearest station with data

Weather is for outdoor play; indoor matches keep the venue (elevation, travel) but their weather
is not used as a feature.
"""
from __future__ import annotations

import gzip
import io
import json
from datetime import datetime, timezone

import numpy as np
import pandas as pd
from sqlalchemy import select, text, update

from ace.config import get_logger
from ace.db import schema
from ace.db.session import copy_dataframe, get_engine, init_db, log_event, read_sql
from ace.external.http import PoliteFetcher
from ace.external.venues import EXT_DIR, haversine_km, resolve

log = get_logger(__name__)

STATIONS_URL = "https://bulk.meteostat.net/v2/stations/lite.json.gz"
DAILY_URL = "https://bulk.meteostat.net/v2/daily/{id}.csv.gz"
MAX_STATION_KM = 60.0
DAILY_COLS = ["date", "tavg", "tmin", "tmax", "prcp", "snow", "wdir", "wspd", "wpgt", "pres", "tsun"]


def build_venues() -> dict:
    init_db()
    ev = read_sql("""SELECT tour, tourney_id, min(tourney_name) AS tourney_name,
                            min(match_date) AS start_date, max(match_date) AS end_date
                     FROM matches WHERE level_group <> 'team' GROUP BY tour, tourney_id""")
    ev["year"] = pd.to_datetime(ev["start_date"]).dt.year
    cache: dict[tuple[str, int], dict | None] = {}
    out = []
    for r in ev.itertuples(index=False):
        k = (r.tourney_name, int(r.year))
        if k not in cache:
            cache[k] = resolve(r.tourney_name, int(r.year))
        v = cache[k]
        out.append(v)
    ev["v"] = out
    ok = ev[ev["v"].notna()].copy()
    vdf = pd.DataFrame(list(ok["v"])).drop_duplicates("geonameid")
    eng = get_engine()
    with eng.begin() as c:
        existing = {g: i for i, g in c.execute(select(schema.venues.c.id, schema.venues.c.geonameid))}
        new = vdf[~vdf["geonameid"].isin(existing)]
        for r in new.itertuples(index=False):
            vid = c.execute(schema.venues.insert().values(
                geonameid=int(r.geonameid), city=r.city, country=r.country, lat=r.lat, lon=r.lon,
                elevation_m=r.elevation_m, timezone=r.timezone, source="geonames")
                .returning(schema.venues.c.id)).scalar_one()
            existing[int(r.geonameid)] = vid
        c.execute(text("DELETE FROM tourney_venues"))
    ok["venue_id"] = ok["v"].map(lambda v: existing[v["geonameid"]])
    ok["method"] = ok["v"].map(lambda v: v["method"])
    ok["confidence"] = ok["v"].map(lambda v: v["confidence"])
    copy_dataframe(ok[["tour", "tourney_id", "tourney_name", "year", "start_date", "end_date", "venue_id",
                       "method", "confidence"]], "tourney_venues", eng)
    res = {"events": int(len(ev)), "resolved": int(len(ok)), "venues": int(len(existing)),
           "unresolved_names": int(ev[ev["v"].isna()]["tourney_name"].nunique())}
    log_event("external", "venues_built", res)
    log.info("venues: %s", res)
    return res


def _station_catalogue(f: PoliteFetcher) -> pd.DataFrame:
    path = EXT_DIR / "meteostat_stations_lite.json.gz"
    if not path.exists():
        r = f.get(STATIONS_URL)
        if r is None or r.status_code != 200:
            raise RuntimeError("could not download the Meteostat station list")
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(r.content)
    rows = []
    for s in json.load(gzip.open(path)):
        d = (s.get("inventory") or {}).get("daily") or {}
        if not d.get("start"):
            continue
        loc = s.get("location") or {}
        rows.append({"id": s["id"], "name": (s.get("name") or {}).get("en"), "country": s.get("country"),
                     "lat": loc.get("latitude"), "lon": loc.get("longitude"), "elevation_m": loc.get("elevation"),
                     "daily_start": d.get("start"), "daily_end": d.get("end")})
    return pd.DataFrame(rows).dropna(subset=["lat", "lon"])


def assign_stations() -> dict:
    """Up to 3 nearest stations (<= 60 km) per venue, nearest first."""
    init_db()
    f = PoliteFetcher("weather")
    st = _station_catalogue(f)
    ven = read_sql("SELECT id, lat, lon FROM venues")
    used = read_sql("""SELECT tv.venue_id, min(tv.start_date) AS first, max(tv.end_date) AS last
                       FROM tourney_venues tv GROUP BY 1""")
    ven = ven.merge(used, left_on="id", right_on="venue_id")
    slat, slon = st["lat"].to_numpy(), st["lon"].to_numpy()
    pairs = []
    for v in ven.itertuples(index=False):
        d = haversine_km(v.lat, v.lon, slat, slon)
        near = np.argsort(d)[:12]
        rank = 0
        for i in near:
            if d[i] > MAX_STATION_KM or rank >= 3:
                break
            s = st.iloc[i]
            # skip stations whose daily record does not overlap the venue's tournament years
            if str(s["daily_end"]) < str(v.first) or str(s["daily_start"]) > str(v.last):
                continue
            rank += 1
            pairs.append({"venue_id": int(v.id), "station_id": s["id"], "distance_km": float(d[i]), "rank": rank})
    vs = pd.DataFrame(pairs)
    eng = get_engine()
    with eng.begin() as c:
        c.execute(text("DELETE FROM venue_stations"))
    copy_dataframe(vs, "venue_stations", eng)
    need = st[st["id"].isin(vs["station_id"])].copy()
    with eng.begin() as c:
        have = {r[0] for r in c.execute(select(schema.weather_stations.c.id))}
    need = need[~need["id"].isin(have)]
    need["status"] = "pending"
    copy_dataframe(need[["id", "name", "country", "lat", "lon", "elevation_m", "daily_start", "daily_end",
                         "status"]], "weather_stations", eng)
    res = {"venues_with_station": int(vs["venue_id"].nunique()), "venues": int(len(ven)),
           "stations": int(vs["station_id"].nunique())}
    log.info("stations: %s", res)
    return res


def _needed_dates(station_id: str) -> pd.DatetimeIndex:
    d = read_sql("""SELECT DISTINCT m.match_date AS d FROM matches m
                    JOIN tourney_venues tv ON tv.tour = m.tour AND tv.tourney_id = m.tourney_id
                    JOIN venue_stations vs ON vs.venue_id = tv.venue_id
                    WHERE vs.station_id = :s""", params={"s": station_id})
    return pd.DatetimeIndex(pd.to_datetime(d["d"]))


def fetch_weather(budget: int = 400) -> dict:
    """Download up to `budget` pending station files. Resumable: run repeatedly until 0 pending."""
    init_db()
    f = PoliteFetcher("weather")
    eng = get_engine()
    pend = read_sql("""SELECT ws.id, min(vs.rank) AS best_rank, count(*) AS venues FROM weather_stations ws
                       JOIN venue_stations vs ON vs.station_id = ws.id
                       WHERE ws.status = 'pending' GROUP BY ws.id ORDER BY best_rank, venues DESC""")
    done = rows = 0
    for sid in pend["id"].head(budget):
        r = f.get(DAILY_URL.format(id=sid))
        if r is None:
            break  # host paused or unreachable: stop this run, resume next time
        status = "missing"
        if r.status_code == 200:
            df = pd.read_csv(io.BytesIO(gzip.decompress(r.content)), names=DAILY_COLS, header=None)
            df["date"] = pd.to_datetime(df["date"], errors="coerce")
            df = df.dropna(subset=["date"])
            want = _needed_dates(sid)
            df = df[df["date"].isin(want)]
            if len(df):
                df.insert(0, "station_id", sid)
                df["date"] = df["date"].dt.date
                with eng.begin() as c:
                    c.execute(text("DELETE FROM weather_daily WHERE station_id = :s"), {"s": sid})
                copy_dataframe(df, "weather_daily", eng)
                rows += len(df)
            status = "ok"
        with eng.begin() as c:
            c.execute(update(schema.weather_stations).where(schema.weather_stations.c.id == sid)
                      .values(status=status, fetched_at=datetime.now(timezone.utc)))
        done += 1
    left = int(len(pend) - done)
    res = {"stations_fetched": done, "rows": rows, "pending": left}
    log_event("external", "weather_fetched", res)
    log.info("weather: %s", res)
    return res


def build_conditions() -> dict:
    """Per-match conditions: venue elevation + weather at the nearest station with data that day."""
    init_db()
    eng = get_engine()
    with eng.begin() as c:
        c.execute(text("DELETE FROM match_conditions"))
        c.execute(text("""
            INSERT INTO match_conditions (match_id, venue_id, station_id, station_km, elevation_m,
                                          tavg, tmax, prcp, wspd, wpgt, pres)
            SELECT DISTINCT ON (m.id) m.id, tv.venue_id, w.station_id, vs.distance_km, v.elevation_m,
                   w.tavg, w.tmax, w.prcp, w.wspd, w.wpgt, w.pres
            FROM matches m
            JOIN tourney_venues tv ON tv.tour = m.tour AND tv.tourney_id = m.tourney_id
            JOIN venues v ON v.id = tv.venue_id
            LEFT JOIN venue_stations vs ON vs.venue_id = tv.venue_id
            LEFT JOIN weather_daily w ON w.station_id = vs.station_id AND w.date = m.match_date
            ORDER BY m.id, (w.station_id IS NULL), vs.rank"""))
        n = c.execute(text("SELECT count(*), count(tmax), count(wspd), count(prcp) FROM match_conditions")).one()
    res = {"matches_with_venue": n[0], "with_tmax": n[1], "with_wind": n[2], "with_precip": n[3]}
    log_event("external", "conditions_built", res)
    log.info("conditions: %s", res)
    return res
