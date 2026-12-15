"""Resolve a fixture's tournament context (surface, level, format, indoor) from history.

Discovery feeds (ESPN) do not publish surface. We match the event against our own
catalogue of tournaments played in the last few seasons by (1) normalised event
name, (2) venue city. When nothing matches we fall back to the calendar (clay
swing / grass swing / hard otherwise) and flag the context as inferred so the
prediction's uncertainty notes say so.
"""
from __future__ import annotations

import re
from datetime import date
from functools import lru_cache

import pandas as pd

from ace.db.session import read_sql
from ace.processing.canonical import tourney_key

SLAMS = {
    "australian open": ("Hard", False), "roland garros": ("Clay", False), "french open": ("Clay", False),
    "wimbledon": ("Grass", False), "us open": ("Hard", False),
}
# sponsor / marketing names -> historical tournament keys
ALIASES = {
    "asb classic": "auckland", "united cup": "united cup", "adelaide international": "adelaide",
    "brisbane international": "brisbane", "qatar": "doha", "dubai duty free": "dubai",
    "bnp paribas open": "indian wells masters", "miami open": "miami masters",
    "mutua madrid": "madrid masters", "internazionali bnl": "rome masters", "italian open": "rome masters",
    "monte-carlo": "monte carlo masters", "rolex monte": "monte carlo masters",
    "national bank open": "canada masters", "omnium banque nationale": "canada masters",
    "western & southern": "cincinnati masters", "cincinnati open": "cincinnati masters",
    "rolex shanghai": "shanghai masters", "rolex paris": "paris masters", "nitto atp finals": "tour finals",
    "atp finals": "tour finals", "wta finals": "wta finals", "next gen": "next gen finals",
    "abn amro": "rotterdam", "open 13": "marseille", "mexican open": "acapulco", "abierto mexicano": "acapulco",
    "china open": "beijing", "japan open": "tokyo", "swiss indoors": "basel", "erste bank": "vienna",
    "terra wortmann": "halle", "cinch": "queen's club", "queen's": "queen's club", "hsbc championships": "queen's club",
    "libema": "s hertogenbosch", "mallorca": "mallorca", "eastbourne": "eastbourne", "hamburg": "hamburg",
    "citi open": "washington", "mubadala citi": "washington", "winston-salem": "winston salem",
    "chengdu": "chengdu", "stockholm": "stockholm", "european open": "antwerp", "moselle": "metz",
    "davis cup": "davis cup", "billie jean king": "bjk cup", "laver cup": "laver cup",
    "wuhan": "wuhan", "guadalajara": "guadalajara", "abu dhabi": "abu dhabi", "linz": "linz",
}


@lru_cache(maxsize=1)
def catalogue() -> pd.DataFrame:
    m = read_sql("""
        SELECT tour, tourney_name, surface, indoor, level_group, best_of, match_date
        FROM matches WHERE match_date >= now() - interval '4 years'
          AND level_group IN ('slam','masters','tour','finals','team','challenger')""")
    m["key"] = m["tourney_name"].map(tourney_key)
    m = m.sort_values("match_date")
    g = m.groupby(["tour", "key"]).agg(surface=("surface", "last"), indoor=("indoor", "last"),
                                        level_group=("level_group", lambda s: s.mode().iloc[0]),
                                        best_of=("best_of", "max"), last=("match_date", "max"),
                                        n=("surface", "size")).reset_index()
    return g


def _calendar_surface(d: date | None) -> str:
    if d is None:
        return "Hard"
    md = (d.month, d.day)
    if (4, 1) <= md <= (6, 8):
        return "Clay"
    if (6, 9) <= md <= (7, 14):
        return "Grass"
    return "Hard"


def resolve_tournament(name: str | None, venue: str | None, tour: str, d: date | None,
                       major: bool = False) -> dict:
    n = (name or "").lower()
    for slam, (surf, indoor) in SLAMS.items():
        if slam in n:
            return {"surface": surf, "indoor": indoor, "level_group": "slam",
                    "best_of": 5 if tour == "atp" else 3,
                    "matched": "roland garros" if slam == "french open" else slam,  # history key
                    "method": "slam", "inferred": False}
    cat = catalogue()
    c = cat[cat["tour"] == tour]
    keys = []
    # the alias that starts earliest in the name wins, then the longest one
    # ("next gen atp finals" -> next gen finals, not atp finals)
    hits = sorted(((n.find(a), -len(a), k) for a, k in ALIASES.items() if a in n))
    keys.extend(k for _, _, k in hits)
    nk = tourney_key(name or "")
    keys.append(nk)
    keys.append(re.sub(r"\b(open|international|championships?|cup|classic|masters|atp|wta|tennis)\b", "", nk).strip())
    if venue:
        parts = [p.strip() for p in venue.split(",") if p.strip()]
        if len(parts) >= 2:
            keys.append(tourney_key(parts[-2]))
        keys.append(tourney_key(parts[0]))
    for k in [k for k in keys if k]:
        hit = c[c["key"] == k]
        if hit.empty:
            hit = c[c["key"].str.startswith(k + " ") | c["key"].str.endswith(" " + k)]
        if not hit.empty:
            h = hit.sort_values(["last", "n"]).iloc[-1]
            return {"surface": h["surface"], "indoor": bool(h["indoor"]), "level_group": h["level_group"],
                    "best_of": int(h["best_of"]) if not major else (5 if tour == "atp" else 3),
                    "matched": h["key"], "method": "catalogue", "inferred": False}
    return {"surface": _calendar_surface(d), "indoor": False,
            "level_group": "slam" if major else "tour", "best_of": 5 if (major and tour == "atp") else 3,
            "matched": None, "method": "calendar_fallback", "inferred": True}
