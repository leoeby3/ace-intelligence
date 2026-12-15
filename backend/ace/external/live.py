"""External context for a forecast: news reports, availability, travel and expected conditions.

Used by the forecast service to (a) show what is known and (b) set the confidence label. It does
not change probabilities on its own: a factor moves probabilities only after a study shows an
out-of-sample gain and it has been added to the models (see docs/DECISIONS.md, E1–E4).
"""
from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

import pandas as pd

from ace.config import get_logger
from ace.db.session import read_sql
from ace.external.http import PoliteFetcher
from ace.external.venues import haversine_km, resolve

log = get_logger(__name__)
_FORECAST: dict[tuple, dict | None] = {}
_FETCH = None


def _venue(tournament: str | None, venue_hint: str | None, d: date) -> dict | None:
    try:
        return resolve(tournament or "", d.year, venue_hint)
    except Exception:
        return None


def _climatology(lat: float, lon: float, d: date) -> dict | None:
    """Typical conditions for this place and time of year, from stored station history (±10 days of year)."""
    w = read_sql("""SELECT w.date, w.tmax, w.wspd, w.prcp FROM weather_daily w
                    JOIN weather_stations s ON s.id = w.station_id
                    WHERE abs(s.lat - :lat) < 0.6 AND abs(s.lon - :lon) < 0.8""", {"lat": lat, "lon": lon})
    if w.empty:
        return None
    doy = pd.to_datetime(w["date"]).dt.dayofyear
    t = pd.Timestamp(d).dayofyear
    dd = (doy - t).abs()
    w = w[(dd <= 10) | (dd >= 355)]
    if len(w) < 10:
        return None
    return {"kind": "climatology", "n_days": int(len(w)),
            "tmax_mean": float(w["tmax"].mean()) if w["tmax"].notna().any() else None,
            "tmax_p90": float(w["tmax"].quantile(0.9)) if w["tmax"].notna().any() else None,
            "wind_mean": float(w["wspd"].mean()) if w["wspd"].notna().any() else None,
            "rain_day_share": float((w["prcp"] > 1).mean()) if w["prcp"].notna().any() else None}


def _forecast(lat: float, lon: float, d: date) -> dict | None:
    """Open-Meteo forecast for the match day (only within 14 days; cached; None if unavailable)."""
    global _FETCH
    if not (0 <= (d - date.today()).days <= 14):
        return None
    k = (round(lat, 2), round(lon, 2), d)
    if k in _FORECAST:
        return _FORECAST[k]
    _FETCH = _FETCH or PoliteFetcher("forecast")
    url = (f"https://api.open-meteo.com/v1/forecast?latitude={lat:.3f}&longitude={lon:.3f}"
           f"&daily=temperature_2m_max,wind_speed_10m_max,precipitation_sum&timezone=auto"
           f"&start_date={d}&end_date={d}")
    r = _FETCH.get(url, timeout=20)
    out = None
    if r is not None and r.status_code == 200:
        dj = r.json().get("daily") or {}
        if dj.get("time"):
            out = {"kind": "forecast", "source": "open-meteo", "tmax": dj["temperature_2m_max"][0],
                   "wind_max": dj["wind_speed_10m_max"][0], "precip": dj["precipitation_sum"][0]}
    _FORECAST[k] = out
    return out


def _last_event_venue(pid: int, before: date) -> dict | None:
    r = read_sql("""SELECT m.match_date, m.tourney_name, v.city, v.country, v.lat, v.lon, v.timezone
                    FROM matches m
                    JOIN tourney_venues tv ON tv.tour = m.tour AND tv.tourney_id = m.tourney_id
                    JOIN venues v ON v.id = tv.venue_id
                    WHERE (m.winner_id = :p OR m.loser_id = :p) AND m.match_date < :d
                    ORDER BY m.match_date DESC LIMIT 1""", {"p": int(pid), "d": before})
    return None if r.empty else r.iloc[0].to_dict()


def _offset(tz: str | None, d: date) -> float | None:
    try:
        o = datetime(d.year, d.month, d.day, 12, tzinfo=ZoneInfo(tz)).utcoffset()
        return o.total_seconds() / 3600 if o is not None else None
    except Exception:
        return None


def _availability(pid: int, d: date) -> dict:
    ev = read_sql("""SELECT event_date, event_type, body_part, detail, source, source_ref, confidence
                     FROM player_events WHERE player_id = :p AND event_date < :d
                       AND event_date >= :d - interval '400 days'
                     ORDER BY event_date DESC""", {"p": int(pid), "d": d})
    last = read_sql("""SELECT max(match_date) AS d FROM matches WHERE winner_id = :p OR loser_id = :p""",
                    {"p": int(pid)})["d"].iloc[0]
    news = ev[(ev["source"] != "match_records") & (pd.to_datetime(ev["event_date"]) >= pd.Timestamp(d) - pd.Timedelta(days=45))]
    rw = ev[ev["event_type"].isin(["retired", "walkover"])]
    return {"news_reports": news.to_dict("records"),
            "last_retirement_or_walkover": rw.iloc[0].to_dict() if len(rw) else None,
            "retirements_walkovers_365d": int((pd.to_datetime(rw["event_date"]) >= pd.Timestamp(d) - pd.Timedelta(days=365)).sum()),
            "last_match": str(last) if last is not None else None,
            "days_since_last_match": (d - last).days if last is not None else None}


def context(fx: dict, names: tuple[str, str]) -> dict:
    """External context for one fixture: per-player availability/news/travel, and venue conditions."""
    d = fx.get("date") or date.today()
    if isinstance(d, datetime):
        d = d.date()
    v = _venue(fx.get("tournament"), fx.get("venue"), d)
    out: dict = {"venue": v, "players": {}, "conditions": None, "notes": [], "confidence_flags": []}
    if v:
        cond = {"elevation_m": v["elevation_m"], "indoor": bool(fx.get("indoor"))}
        if not fx.get("indoor"):
            cond["forecast"] = _forecast(v["lat"], v["lon"], d)
            cond["climatology"] = _climatology(v["lat"], v["lon"], d)
        out["conditions"] = cond
    for side, pid, nm in (("p1", fx["p1_id"], names[0]), ("p2", fx["p2_id"], names[1])):
        a = _availability(pid, d)
        tr = None
        lv = _last_event_venue(pid, d)
        if lv and v:
            km = float(haversine_km(lv["lat"], lv["lon"], v["lat"], v["lon"]))
            o1, o2 = _offset(lv["timezone"], d), _offset(v["timezone"], d)
            dz = abs(o2 - o1) if o1 is not None and o2 is not None else None
            tr = {"from": f"{lv['city']}, {lv['country']}", "from_event": lv["tourney_name"],
                  "last_played": str(lv["match_date"]), "km": round(km), "tz_shift_h": None if dz is None else min(dz, 24 - dz)}
        a["travel"] = tr
        out["players"][side] = a
        for r in a["news_reports"]:
            what = {"news_withdrawal": "withdrawal", "news_injury": "injury/illness", "news_return": "comeback"}[r["event_type"]]
            bp = f" ({r['body_part']})" if r.get("body_part") else ""
            out["notes"].append(f"{nm}: reported {what}{bp} on {r['event_date']} — \"{str(r['detail'])[:140]}\" [{r['source']}]")
            if r["event_type"] in ("news_withdrawal", "news_injury"):
                out["confidence_flags"].append(f"recent injury/withdrawal report for {nm}")
        lr = a["last_retirement_or_walkover"]
        if lr is not None and (d - pd.Timestamp(lr["event_date"]).date()).days <= 60:
            kind = "retired during a match" if lr["event_type"] == "retired" else "gave a walkover"
            out["notes"].append(f"{nm} {kind} {(d - pd.Timestamp(lr['event_date']).date()).days} days ago ({lr['detail']}).")
            out["confidence_flags"].append(f"{nm} retired or withdrew in the last 60 days")
        if a["retirements_walkovers_365d"] >= 3:
            out["notes"].append(f"{nm} has {a['retirements_walkovers_365d']} retirements/walkovers in the last 12 months.")
        if tr and tr["tz_shift_h"] is not None and tr["tz_shift_h"] >= 5 and (d - pd.Timestamp(tr["last_played"]).date()).days <= 10:
            out["notes"].append(f"{nm} last played in {tr['from']} on {tr['last_played']}: {tr['km']:,} km and a "
                                f"{tr['tz_shift_h']:.0f}-hour time-zone change to this venue.")
    if v and out["conditions"]:
        c = out["conditions"]
        if c.get("elevation_m") and c["elevation_m"] >= 700:
            out["notes"].append(f"Venue at {c['elevation_m']:.0f} m altitude (thinner air: faster ball, more serve-dominant).")
        f = c.get("forecast")
        cl = c.get("climatology")
        if f:
            out["notes"].append(f"Forecast for {v['city']}: max {f['tmax']:.0f}°C, wind up to {f['wind_max']:.0f} km/h, "
                                f"rain {f['precip']:.1f} mm (Open-Meteo).")
        elif cl and cl.get("tmax_mean") is not None:
            wind = f", mean wind {cl['wind_mean']:.0f} km/h" if cl.get("wind_mean") is not None else ""
            out["notes"].append(f"Typical conditions in {v['city']} at this time of year: max {cl['tmax_mean']:.0f}°C "
                                f"(90th pct {cl['tmax_p90']:.0f}°C){wind} — climatology from station records, not a forecast.")
    return out
