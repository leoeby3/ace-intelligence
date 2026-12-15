"""Upcoming-match discovery + live results from ESPN's public scoreboard feed.

Endpoint: site.api.espn.com/apis/site/v2/sports/tennis/{atp|wta}/scoreboard?dates=YYYYMMDD
This is an undocumented public JSON feed (no key). We request at most one page per
tour per day of the look-ahead window, at >= 1 s intervals, and cache raw payloads to
disk with timestamps. ESPN does not provide surface, so tournament context is
resolved against our own historical tournament catalogue (ace.predict.context).
If ESPN changes or blocks the feed, discovery degrades to "no upcoming matches"
(never to fabricated fixtures).
"""
from __future__ import annotations

import json
import re
from datetime import date, datetime, timedelta, timezone

import pandas as pd
from sqlalchemy import select, text, update
from sqlalchemy.dialects.postgresql import insert as pg_insert

from ace.config import get_logger, settings
from ace.db import schema
from ace.db.session import get_engine, init_db, jsonable, log_event
from ace.ingest.base import PoliteSession

log = get_logger(__name__)

ROUND_MAP = [
    (r"^final$", "F"), (r"semi", "SF"), (r"quarter", "QF"), (r"round of 16|4th round|fourth round", "R16"),
    (r"round of 32", "R32"), (r"round of 64", "R64"), (r"round of 128", "R128"),
    (r"group|round robin", "RR"), (r"qualif", "Q1"),
]


def map_round(name: str, major: bool) -> str:
    n = (name or "").lower().strip()
    for pat, code in ROUND_MAP:
        if re.search(pat, n):
            return code
    m = re.search(r"round (\d)", n)
    if m:
        k = int(m.group(1))
        seq = ["R128", "R64", "R32", "R16"] if major else ["R32", "R16", "QF", "SF"]
        return seq[min(k - 1, len(seq) - 1)]
    return "R32"


def _country(comp: dict) -> str | None:
    href = (comp.get("athlete", {}).get("flag") or {}).get("href", "")
    m = re.search(r"/([a-z]{3})\.png", href)
    return m.group(1).upper() if m else None


def parse_scoreboard(payload: dict, tour: str) -> list[dict]:
    out = []
    for ev in payload.get("events", []):
        venue = (ev.get("venue") or {}).get("displayName", "")
        for grp in ev.get("groupings", []):
            gname = (grp.get("grouping") or {}).get("displayName", "")
            if "singles" not in gname.lower():
                continue
            for c in grp.get("competitions", []):
                comps = [x for x in c.get("competitors", []) if x.get("type") == "athlete" and x.get("athlete")]
                if len(comps) != 2:
                    continue
                comps.sort(key=lambda x: x.get("order", 0))
                st = (c.get("status") or {}).get("type", {})
                winner_side = None
                if st.get("completed"):
                    for i, x in enumerate(comps):
                        if x.get("winner"):
                            winner_side = i + 1
                score = None
                if comps[0].get("linescores"):
                    parts = []
                    for a, b in zip(comps[0]["linescores"], comps[1].get("linescores", [])):
                        parts.append(f"{int(a.get('value', 0))}-{int(b.get('value', 0))}")
                    score = " ".join(parts)
                out.append({
                    "provider": "espn", "external_id": str(c.get("id")), "tour": tour,
                    "tournament": ev.get("name"), "tournament_external_id": str(ev.get("id")),
                    "major": bool(ev.get("major")), "venue": venue,
                    "round": (c.get("round") or {}).get("displayName"),
                    "start_time_utc": c.get("date") or c.get("startDate"),
                    "status": st.get("name"), "state": st.get("state"),
                    "p1_name": comps[0]["athlete"].get("displayName"),
                    "p2_name": comps[1]["athlete"].get("displayName"),
                    "p1_external_id": str(comps[0].get("id")), "p2_external_id": str(comps[1].get("id")),
                    "p1_country": _country(comps[0]), "p2_country": _country(comps[1]),
                    "p1_seed_rank": (comps[0].get("curatedRank") or {}).get("current"),
                    "p2_seed_rank": (comps[1].get("curatedRank") or {}).get("current"),
                    "winner_side": winner_side, "score": score,
                })
    return out


def fetch_window(days_back: int = 3, days_ahead: int = 10, today: date | None = None) -> list[dict]:
    today = today or datetime.now(timezone.utc).date()
    sess = PoliteSession()
    raw_dir = settings.raw_dir / "espn" / today.isoformat()
    raw_dir.mkdir(parents=True, exist_ok=True)
    rows: dict[str, dict] = {}
    for tour in ("atp", "wta"):
        for k in range(-days_back, days_ahead + 1):
            d = today + timedelta(days=k)
            url = f"{settings.espn_base}/{tour}/scoreboard?dates={d:%Y%m%d}"
            try:
                r = sess.get(url)
                if r.status_code != 200:
                    log.warning("espn %s -> %s", url, r.status_code)
                    continue
                payload = r.json()
            except Exception as e:  # network / JSON problems: skip that day
                log.warning("espn fetch failed %s: %s", url, e)
                continue
            (raw_dir / f"{tour}_{d:%Y%m%d}.json").write_text(json.dumps(payload))
            for row in parse_scoreboard(payload, tour):
                rows[f"{tour}:{row['external_id']}"] = row
    log.info("espn: %d singles matches in window", len(rows))
    return list(rows.values())


def upsert(rows: list[dict]) -> int:
    from ace.predict.context import resolve_tournament
    from ace.predict.players import PlayerResolver
    if not rows:
        return 0
    init_db()
    eng = get_engine()
    resolver = PlayerResolver()
    n = 0
    with eng.begin() as conn:
        for r in rows:
            start = pd.to_datetime(r["start_time_utc"], utc=True, errors="coerce")
            ctx = resolve_tournament(r["tournament"], r["venue"], r["tour"],
                                     start.date() if start is not pd.NaT else None, r["major"])
            p1 = resolver.resolve(r["tour"], r["p1_name"], r["p1_country"], "espn", r["p1_external_id"])
            p2 = resolver.resolve(r["tour"], r["p2_name"], r["p2_country"], "espn", r["p2_external_id"])
            vals = {
                "provider": "espn", "external_id": r["external_id"], "tour": r["tour"],
                "tournament": r["tournament"], "tournament_external_id": r["tournament_external_id"],
                "surface": ctx["surface"], "level": ctx["level_group"], "best_of": ctx["best_of"],
                "round": map_round(r["round"] or "", r["major"]),
                "start_time_utc": None if start is pd.NaT else start.to_pydatetime(),
                "status": r["status"], "p1_name": r["p1_name"], "p2_name": r["p2_name"],
                "p1_id": p1, "p2_id": p2, "p1_external_id": r["p1_external_id"],
                "p2_external_id": r["p2_external_id"], "winner_side": r["winner_side"],
                "score": r["score"], "venue": r["venue"],
                "raw": jsonable({**r, "context": ctx}),
                "updated_at": datetime.now(timezone.utc),
            }
            stmt = pg_insert(schema.upcoming_matches).values(**vals)
            stmt = stmt.on_conflict_do_update(constraint="uq_upcoming_provider_ext",
                                              set_={k: stmt.excluded[k] for k in vals if k not in ("provider", "external_id")})
            conn.execute(stmt)
            n += 1
    resolver.flush()
    log_event("discovery", "espn_upsert", {"rows": n})
    return n


def discover(days_back: int = 3, days_ahead: int = 10) -> int:
    return upsert(fetch_window(days_back, days_ahead))
