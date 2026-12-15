"""News collector: injury, illness, withdrawal and comeback reports.

Sources (polled; each keeps only its latest items, so history accumulates from the first run on):
  ESPN tennis news (ATP, WTA, all-tennis feeds; public JSON endpoints already used for fixtures)
  BBC Sport tennis RSS (public feed)

Stored per article: headline, summary, link, publish time, tags, linked player ids. Full article
text is scanned in memory for tagging but never stored. An article becomes a `player_events` row
only when a player's full name and an injury/withdrawal/return term occur in the same sentence.
"""
from __future__ import annotations

import re
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from functools import lru_cache

import pandas as pd
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert as pg_insert

from ace.config import get_logger
from ace.db import schema
from ace.db.session import get_engine, init_db, log_event, read_sql
from ace.external.http import PoliteFetcher
from ace.external.venues import fold

log = get_logger(__name__)

FEEDS = [
    ("espn_atp", "https://site.api.espn.com/apis/site/v2/sports/tennis/atp/news?limit=50"),
    ("espn_wta", "https://site.api.espn.com/apis/site/v2/sports/tennis/wta/news?limit=50"),
    ("espn_core", "https://now.core.api.espn.com/v1/sports/news?sport=tennis&limit=50"),
    ("bbc", "https://feeds.bbci.co.uk/sport/tennis/rss.xml"),
]

BODY = ["knee", "ankle", "wrist", "shoulder", "elbow", "back", "hip", "abdominal", "abdomen", "hamstring",
        "calf", "thigh", "quad", "groin", "foot", "heel", "toe", "hand", "finger", "neck", "rib", "oblique",
        "achilles", "adductor", "leg", "arm", "head", "concussion"]
INJURY = (r"\b(?:injur\w*|surgery|surgical|operation on|torn|tears? (?:in|to|of)|strain(?:ed)?|sprain(?:ed)?|"
          r"fractur\w*|inflam\w*|tendin\w*|tendon|ligament\w*|pain(?:ful)?|medical time-?out|blisters?|cramp\w*|"
          r"illness|ill|virus|covid|fever|sick|rehab\w*|niggle\w*|knock)\b")
WITHDRAW = (r"\b(?:withdr[ae]w|withdrawn|withdraws|withdrawal|pull(?:s|ed)? out|ruled out|will miss|to miss|"
            r"retired hurt|retire[sd]? (?:during|in the|with)|walkover|sidelined|forced out)\b")
RETURN = (r"\b(?:comeback|return(?:s|ed|ing)? (?:from|after) (?:injury|surgery|a layoff|an? \w+ (?:injury|layoff|absence))|"
          r"back in action|cleared to (?:play|return)|first match since)\b")
AMBIGUOUS_BODY = {"back", "hand", "head", "arm", "leg", "foot"}
_YEAR = re.compile(r"\b(19[89]\d|20[0-2]\d)\b")
_SENT = re.compile(r"(?<=[.!?])\s+")


@lru_cache(maxsize=1)
def _names() -> dict[str, int]:
    """Folded full name -> player id, for players active at tour/challenger level in the last 3 years."""
    p = read_sql("""SELECT p.id, p.full_name FROM players p WHERE p.id IN (
                        SELECT winner_id FROM matches WHERE match_date >= now() - interval '3 years'
                          AND level_group IN ('slam','masters','tour','finals','challenger','team')
                        UNION SELECT loser_id FROM matches WHERE match_date >= now() - interval '3 years'
                          AND level_group IN ('slam','masters','tour','finals','challenger','team'))""")
    out: dict[str, int] = {}
    dup: set[str] = set()
    for pid, name in zip(p["id"], p["full_name"]):
        k = fold(name)
        if len(k) < 6:
            continue
        if k in out and out[k] != pid:
            dup.add(k)
        out[k] = int(pid)
    for k in dup:  # ambiguous full names are not linked
        out.pop(k, None)
    return out


def _body_part(ls: str) -> str | None:
    """Body part mentioned within ~40 characters of an injury term (ambiguous words need 'X injury'-style)."""
    for m in re.finditer(INJURY, ls):
        window = ls[max(0, m.start() - 40): m.end() + 40]
        for b in BODY:
            if b in AMBIGUOUS_BODY:
                if re.search(rf"\b{b} (?:injur\w*|problem|pain|spasm|surgery|issue)", window):
                    return b
            elif re.search(rf"\b{b}s?\b", window):
                return b
    return None


def tag(text: str, year: int | None = None) -> dict:
    """Tags for an article, plus (player_id, event_type, body_part, sentence) links.

    A link needs a player's full name and an injury/withdrawal/return term in the same sentence;
    with several players named, only the one named nearest to the term is linked. Sentences that
    cite an earlier year are treated as background and not linked."""
    t = text or ""
    low = t.lower()
    tags = {"injury": bool(re.search(INJURY, low)), "withdrawal": bool(re.search(WITHDRAW, low)),
            "return": bool(re.search(RETURN, low))}
    tags["body_parts"] = sorted({b for b in [_body_part(x.lower()) for x in _SENT.split(t)] if b})
    names = _names()
    year = year or datetime.now(timezone.utc).year
    links = []
    for s in _SENT.split(t):
        fs = fold(s)
        hits = [(fs.find(n), pid) for n, pid in names.items() if n in fs]
        if not hits:
            continue
        if any(int(y) < year - 0 for y in _YEAR.findall(s)):
            continue
        ls = fold(s)
        kind, m = None, None
        for k, pat in (("news_withdrawal", WITHDRAW), ("news_injury", INJURY), ("news_return", RETURN)):
            m = re.search(pat, ls)
            if m:
                kind = k
                break
        if kind is None:
            continue
        dist, pid = min((abs(h[0] - m.start()), h[1]) for h in hits)
        if dist > 80:  # the named player is too far from the injury term to be its subject
            continue
        links.append((pid, kind, _body_part(ls), s.strip()[:400]))
    tags["mentions"] = sorted({pid for n, pid in names.items() if n in fold(t)})
    return {"tags": tags, "links": links}


def _parse_espn(provider: str, js: dict) -> list[dict]:
    items = js.get("articles") or js.get("headlines") or []
    out = []
    for a in items:
        url = ((a.get("links") or {}).get("web") or {}).get("href")
        body = re.sub(r"<[^>]+>", " ", a.get("story") or "")  # scanned for tags only; not stored
        out.append({"provider": "espn", "external_id": str(a.get("id") or a.get("dataSourceIdentifier") or url),
                    "published_at": a.get("published"), "headline": a.get("headline"),
                    "description": a.get("description"), "url": url, "_text": " ".join(
                        x.strip().rstrip(".") + "." for x in (a.get("headline"), a.get("description"), body) if x)})
    return out


def _parse_rss(provider: str, xml: str) -> list[dict]:
    out = []
    for it in ET.fromstring(xml).findall(".//item"):
        g = lambda k: (it.findtext(k) or "").strip()  # noqa: E731
        if "/sport/tennis" not in g("link"):  # the feed also carries promos for other BBC content
            continue
        try:
            pub = parsedate_to_datetime(g("pubDate")).isoformat()
        except (TypeError, ValueError):
            pub = None
        out.append({"provider": provider, "external_id": g("guid") or g("link"), "published_at": pub,
                    "headline": g("title"), "description": g("description"), "url": g("link"),
                    "_text": f"{g('title').rstrip('.')}. {g('description')}"})
    return out


def collect() -> dict:
    """Poll every feed once; insert new articles and the player events they support."""
    init_db()
    f = PoliteFetcher("news")
    eng = get_engine()
    seen = new_articles = new_events = 0
    for provider, url in FEEDS:
        r = f.get(url, timeout=30)
        if r is None or r.status_code != 200:
            continue
        try:
            items = _parse_rss(provider, r.text) if provider == "bbc" else _parse_espn(provider, r.json())
        except Exception as e:
            log.warning("news: could not parse %s: %s", provider, e)
            continue
        for a in items:
            seen += 1
            pub = pd.to_datetime(a["published_at"], utc=True) if a["published_at"] else None
            tg = tag(a.pop("_text"), year=pub.year if pub is not None else None)
            with eng.begin() as c:
                res = c.execute(pg_insert(schema.news_articles).values(
                    **a, tags=tg["tags"], player_ids=tg["tags"]["mentions"])
                    .on_conflict_do_nothing(constraint="uq_news").returning(schema.news_articles.c.id)).first()
                if res is None:
                    continue
                new_articles += 1
                day = (pd.to_datetime(a["published_at"], utc=True).date() if a["published_at"]
                       else datetime.now(timezone.utc).date())
                for pid, kind, bp, sent in tg["links"]:
                    ok = c.execute(pg_insert(schema.player_events).values(
                        player_id=pid, event_date=day, event_type=kind, detail=sent, body_part=bp,
                        source=a["provider"], source_ref=(a["url"] or a["external_id"])[:256], confidence=0.6)
                        .on_conflict_do_nothing(constraint="uq_player_event")
                        .returning(schema.player_events.c.id)).first()
                    new_events += ok is not None
    res = {"seen": seen, "new_articles": new_articles, "new_player_events": new_events}
    log_event("external", "news_collected", res)
    log.info("news: %s", res)
    return res


def active_reports(player_id: int, as_of: datetime | None = None, days: int = 45) -> list[dict]:
    """News-based injury/withdrawal/return events for a player in the last `days` days (newest first)."""
    as_of = as_of or datetime.now(timezone.utc)
    d = read_sql("""SELECT event_date, event_type, body_part, detail, source, source_ref FROM player_events
                    WHERE player_id = :p AND source <> 'match_records'
                      AND event_date >= (CAST(:t AS date) - :d * interval '1 day')
                    ORDER BY event_date DESC""", params={"p": int(player_id), "t": as_of.date(), "d": days})
    return d.to_dict("records")
