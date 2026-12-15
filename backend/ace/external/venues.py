"""Resolve every tournament instance to a physical venue (city, coordinates, elevation, timezone).

Source: GeoNames `cities1000` (CC BY 4.0), used offline, so no per-request quota is involved.
Event names that are not places (Roland Garros, Queen's Club), and events whose host city
changes by year (Canada Masters, Tour Finals, Olympics), come from the curated `OVERRIDES` /
`BY_YEAR` tables below. Everything else is matched by name (accent-folded, alternate names
included), preferring the most populous place. Each resolution records its method and a
confidence so that downstream users can filter.
"""
from __future__ import annotations

import re
import unicodedata
import zipfile
from functools import lru_cache
from pathlib import Path

import numpy as np
import pandas as pd

from ace.config import get_logger, settings
from ace.ingest.base import PoliteSession, download

log = get_logger(__name__)

EXT_DIR = settings.raw_dir / "external"
GEONAMES_URL = "https://download.geonames.org/export/dump/cities1000.zip"

# event name (normalised) -> (city query, ISO country)
OVERRIDES: dict[str, tuple[str, str]] = {
    "roland garros": ("Paris", "FR"), "french": ("Paris", "FR"),
    "australian": ("Melbourne", "AU"), "wimbledon": ("Wimbledon", "GB"), "us": ("New York City", "US"), "halle": ("Bielefeld", "DE"), "gerry weber": ("Bielefeld", "DE"),
    "queen's club": ("London", "GB"), "queens club": ("London", "GB"), "eastbourne": ("Eastbourne", "GB"),
    "monte carlo": ("Monaco", "MC"), "indian wells": ("Indian Wells", "US"), "miami": ("Key Biscayne", "US"),
    "key biscayne": ("Key Biscayne", "US"), "cincinnati": ("Mason", "US"), "washington": ("Washington", "US"),
    "newport": ("Newport", "US"), "memphis": ("Memphis", "US"), "san jose": ("San Jose", "US"),
    "los angeles": ("Los Angeles", "US"), "long island": ("Commack", "US"), "stratton mountain": ("Stratton", "US"),
    "boca west": ("Boca Raton", "US"), "new york": ("New York City", "US"), "bronx": ("The Bronx", "US"),
    "columbus": ("Columbus", "US"), "birmingham": ("Birmingham", "GB"), "valencia": ("Valencia", "ES"),
    "cordoba": ("Cordoba", "AR"), "merida": ("Merida", "MX"), "s hertogenbosch": ("'s-Hertogenbosch", "NL"),
    "'s hertogenbosch": ("'s-Hertogenbosch", "NL"), "rosmalen": ("Rosmalen", "NL"), "mallorca": ("Palma", "ES"),
    "costa do sauipe": ("Mata de Sao Joao", "BR"), "bermuda": ("Hamilton", "BM"),
    "reunion island": ("Saint-Denis", "RE"), "costa rica": ("San Jose", "CR"), "maui": ("Kapalua", "US"),
    "los cabos": ("Cabo San Lucas", "MX"), "jersey": ("Saint Helier", "JE"), "st. vincent": ("Saint-Vincent", "IT"),
    "kiev": ("Kyiv", "UA"), "dnepropetrovsk": ("Dnipro", "UA"), "nur-sultan": ("Astana", "KZ"),
    "astana": ("Astana", "KZ"), "ho chi minh": ("Ho Chi Minh City", "VN"), "karshi": ("Qarshi", "UZ"),
    "an-ning": ("Anning", "CN"), "playford": ("Elizabeth", "AU"), "napoli": ("Naples", "IT"),
    "grand slam": ("Munich", "DE"), "boston": ("Boston", "US"), "kingston": ("Kingston", "JM"),
    "portland": ("Portland", "US"), "richmond": ("Richmond", "US"), "charleston": ("Charleston", "US"),
    "dallas": ("Dallas", "US"), "houston": ("Houston", "US"), "atlanta": ("Atlanta", "US"),
    "tanger": ("Tangier", "MA"), "athens": ("Athens", "GR"), "rome": ("Rome", "IT"), "naples": ("Naples", "IT"),
    "st petersburg": ("Saint Petersburg", "RU"), "st. petersburg": ("Saint Petersburg", "RU"),
    "san marino": ("San Marino", "SM"), "santiago": ("Santiago", "CL"), "cali": ("Cali", "CO"),
    "guadalajara": ("Guadalajara", "MX"), "leon": ("Leon", "MX"), "salvador": ("Salvador", "BR"),
    "hamilton": ("Hamilton", "CA"), "victoria": ("Victoria", "CA"), "granby": ("Granby", "CA"),
    "manchester": ("Manchester", "GB"), "nottingham": ("Nottingham", "GB"), "london": ("London", "GB"),
    "paris": ("Paris", "FR"), "canberra": ("Canberra", "AU"), "perth": ("Perth", "AU"),
    "lexington": ("Lexington", "US"), "aptos": ("Aptos", "US"), "tallahassee": ("Tallahassee", "US"),
    "savannah": ("Savannah", "US"), "sarasota": ("Sarasota", "US"), "winston salem": ("Winston-Salem", "US"),
    "winston-salem": ("Winston-Salem", "US"), "delray beach": ("Delray Beach", "US"), "san diego": ("San Diego", "US"),
    "stanford": ("Stanford", "US"), "carlsbad": ("Carlsbad", "US"), "manhattan beach": ("Manhattan Beach", "US"),
    "oklahoma city": ("Oklahoma City", "US"), "san antonio": ("San Antonio", "US"), "orlando": ("Orlando", "US"),
    "tampa": ("Tampa", "US"), "seoul": ("Seoul", "KR"), "tokyo": ("Tokyo", "JP"), "osaka": ("Osaka", "JP"),
    "eckental": ("Erlangen", "DE"), "playford": ("Adelaide", "AU"), "stratton mountain": ("Rutland", "US"),
    "rosmalen": ("'s-Hertogenbosch", "NL"), "mauthausen": ("Enns", "AT"), "cortina": ("Cortina d'Ampezzo", "IT"),
    "maui": ("Lahaina", "US"), "poertschach": ("Klagenfurt", "AT"), "lanzarote": ("Arrecife", "ES"),
    "tarzana": ("Los Angeles", "US"), "hersonissos": ("Heraklion", "GR"), "dharwad": ("Hubli", "IN"),
    "tasmania": ("Hobart", "AU"), "soma bay": ("Hurghada", "EG"), "menorca": ("Mahon", "ES"),
    "montemar": ("Alicante", "ES"), "murray river": ("Melbourne", "AU"), "great ocean road": ("Melbourne", "AU"),
    "yarra valley": ("Melbourne", "AU"), "gippsland": ("Melbourne", "AU"), "cap cana": ("Punta Cana", "DO"),
    "champaign urbana": ("Champaign", "US"), "champaign-urbana": ("Champaign", "US"), "bercuit": ("Wavre", "BE"),
    "new caledonia": ("Noumea", "NC"), "mordovia": ("Saransk", "RU"), "el espinar": ("Segovia", "ES"),
    "braunchweig": ("Braunschweig", "DE"), "mas palomas": ("Maspalomas", "ES"), "losinj": ("Mali Losinj", "HR"),
    "kozerki": ("Grodzisk Mazowiecki", "PL"), "nextgen finals": ("Milan", "IT"),
    "livingston": ("Livingston", "US"), "parma": ("Parma", "IT"), "zaragoza": ("Zaragoza", "ES"),
    "oeiras": ("Oeiras", "PT"), "bol": ("Bol", "HR"), "sardinia": ("Cagliari", "IT"), "masters dec": ("New York City", "US"),
    "japan tokyo": ("Tokyo", "JP"), "cancun finals": ("Cancun", "MX"), "sun city": ("Sun City", "ZA"),
    "oahu": ("Honolulu", "US"), "livesport prague": ("Prague", "CZ"), "grampians": ("Melbourne", "AU"),
    "menorca": ("Mahon", "ES"), "medjugorje": ("Mostar", "BA"), "mauritius": ("Port Louis", "MU"),
    "slovakia": ("Bratislava", "SK"), "kachreti": ("Telavi", "GE"), "yeongwol": ("Yeongwol", "KR"),
    "st.brieuc": ("Saint-Brieuc", "FR"), "potro alegre": ("Porto Alegre", "BR"), "poprad tatry": ("Poprad", "SK"),
    "ottignies louvain la neuve": ("Ottignies", "BE"), "riyadh finals": ("Riyadh", "SA"),
}

# events whose host city changes: name -> [(first_year, last_year, city, country)]
BY_YEAR: dict[str, list[tuple[int, int, str, str]]] = {
    "canada": [(y, y, "Toronto" if y % 2 == 0 else "Montreal", "CA") for y in range(1985, 2030)],
    "montreal / toronto": [(y, y, "Toronto" if y % 2 == 0 else "Montreal", "CA") for y in range(1985, 2030)],
    "tour finals": [(1985, 1989, "New York City", "US"), (1990, 1995, "Frankfurt am Main", "DE"),
                    (1996, 1999, "Hannover", "DE"), (2000, 2000, "Lisbon", "PT"), (2001, 2001, "Sydney", "AU"),
                    (2002, 2002, "Shanghai", "CN"), (2003, 2004, "Houston", "US"), (2005, 2008, "Shanghai", "CN"),
                    (2009, 2020, "London", "GB"), (2021, 2030, "Turin", "IT")],
    "next gen finals": [(2017, 2022, "Milan", "IT"), (2023, 2030, "Jeddah", "SA")],
    "wta finals": [(2010, 2010, "Doha", "QA"), (2011, 2013, "Istanbul", "TR"), (2014, 2018, "Singapore", "SG"),
                   (2019, 2019, "Shenzhen", "CN"), (2021, 2021, "Guadalajara", "MX"), (2022, 2022, "Fort Worth", "US"),
                   (2023, 2023, "Cancun", "MX"), (2024, 2030, "Riyadh", "SA")],
    "olympics": [(1988, 1988, "Seoul", "KR"), (1992, 1992, "Barcelona", "ES"), (1996, 1996, "Atlanta", "US"),
                 (2000, 2000, "Sydney", "AU"), (2004, 2004, "Athens", "GR"), (2008, 2008, "Beijing", "CN"),
                 (2012, 2012, "Wimbledon", "GB"), (2016, 2016, "Rio de Janeiro", "BR"), (2021, 2021, "Tokyo", "JP"),
                 (2024, 2024, "Paris", "FR")],
    "atp": [(2020, 2023, "Sydney", "AU")],  # ATP Cup (multi-city; main hub)
    "united": [(2023, 2030, "Sydney", "AU")],  # United Cup (Sydney/Perth; main hub)
}
BY_YEAR["masters cup"] = BY_YEAR["tour finals"]
BY_YEAR["tokyo olympics"] = BY_YEAR["olympics"]
BY_YEAR["paris olympics"] = BY_YEAR["olympics"]

_DROP = re.compile(r"\b(ch|wct|masters|open|indoor|outdoor|wta|atp|125k?|cup|international|challenger|"
                   r"championships?|classic|trophy|tennis)\b")


def fold(s: str) -> str:
    s = unicodedata.normalize("NFKD", str(s)).encode("ascii", "ignore").decode().lower()
    return re.sub(r"\s+", " ", s.replace("-", " ")).strip()


def event_key(name: str) -> str:
    """Normalised event name: lower-case, no sponsor words or numbering ('Sao Paulo2 CH' -> 'sao paulo')."""
    s = str(name).lower()
    s = re.sub(r"(\D)\d+\b", r"\1", s)          # 'sao paulo2' -> 'sao paulo'
    s = re.sub(r"\b\d+\b", " ", s)
    s = re.sub(r"\b(ii|iii|iv|v)\b", " ", s)    # 'astana ii' -> 'astana'
    s = _DROP.sub(" ", s)
    return re.sub(r"\s+", " ", s).strip(" -")


def _variants(k: str) -> list[str]:
    out = [k, fold(k)]
    for a, b in (("st. ", "saint "), ("st ", "saint "), ("st. ", "sankt "), ("st ", "sankt "), ("st. ", "st ")):
        if k.startswith(a):
            out.append(fold(b + k[len(a):]))
    return list(dict.fromkeys(out))


def _ensure_geonames() -> Path:
    EXT_DIR.mkdir(parents=True, exist_ok=True)
    txt = EXT_DIR / "cities1000.txt"
    if not txt.exists():
        z = EXT_DIR / "cities1000.zip"
        if not z.exists():
            download(PoliteSession(), GEONAMES_URL, z)
        zipfile.ZipFile(z).extract("cities1000.txt", EXT_DIR)
    return txt


@lru_cache(maxsize=1)
def geonames() -> pd.DataFrame:
    cols = ["geonameid", "name", "asciiname", "alternatenames", "lat", "lon", "fclass", "fcode", "country",
            "cc2", "a1", "a2", "a3", "a4", "pop", "elev", "dem", "tz", "mod"]
    g = pd.read_csv(_ensure_geonames(), sep="\t", names=cols, low_memory=False, quoting=3,
                    keep_default_na=False, na_values=[""])
    g["elevation_m"] = g["elev"].where(g["elev"].notna(), g["dem"])
    return g


@lru_cache(maxsize=1)
def _index() -> tuple[dict, dict, dict, dict]:
    """Official-name and alternate-name indexes, each by name and by (name, country).
    Within an index the most populous place wins. Official names are always tried first, so an
    alternate spelling of a big city ('Indian Wells' for Indio) never shadows the real place."""
    g = geonames().sort_values("pop")
    prim, prim_cc, alt, alt_cc = {}, {}, {}, {}
    for r in g.itertuples(index=False):
        for n in {fold(r.name), fold(r.asciiname)}:  # later (more populous) rows overwrite
            prim[n] = r.geonameid
            prim_cc[(n, r.country)] = r.geonameid
        if isinstance(r.alternatenames, str) and r.pop >= 5000:
            for n in {fold(a) for a in r.alternatenames.split(",") if 2 < len(a) < 40}:
                alt[n] = r.geonameid
                alt_cc[(n, r.country)] = r.geonameid
    return prim, prim_cc, alt, alt_cc


def _lookup(city: str, country: str | None, allow_alt: bool = True) -> int | None:
    if not city or not city.strip():
        return None
    prim, prim_cc, alt, alt_cc = _index()
    tables = [(prim, prim_cc)] + ([(alt, alt_cc)] if allow_alt else [])
    for by_name, by_cc in tables:
        for v in _variants(city.lower()):
            if country and (v, country) in by_cc:
                return by_cc[(v, country)]
            if not country and v in by_name:
                return by_name[v]
    return None


def resolve(name: str, year: int, venue_hint: str | None = None) -> dict | None:
    """Resolve one event instance. venue_hint: e.g. ESPN's 'Centre, Limoges, France'."""
    raw = str(name).lower()
    if " - " in raw:  # 'Finals - Turin', 'US Open - WIC': event first, else the place after the dash
        left, right = raw.split(" - ", 1)
        if event_key(left) in ("finals", "next gen finals", "nextgen finals", ""):
            r = resolve(right.split(" - ")[0], year, venue_hint)
            if r:
                return r
        name = left
    k = event_key(name)
    if not k:  # name was only generic words: 'Masters', 'WTA Championships'
        k = "wta finals" if "championships" in raw else ("tour finals" if "masters" in raw else "")
        if not k:
            return None
    gid, method, conf = None, None, 0.0
    if k.endswith(" olympics"):
        k = "olympics"
    if k == "finals" or k.startswith("finals "):
        k = "wta finals"  # 'WTA Finals' loses 'wta' in event_key; 'Finals - Turin' style names
    if k == "nextgen finals":
        k = "next gen finals"
    for key, spans in BY_YEAR.items():
        if k == key or k.startswith(key + " "):
            for a, b, city, cc in spans:
                if a <= year <= b:
                    gid, method, conf = _lookup(city, cc), "override_by_year", 0.95
            if gid is None and k == key:  # known multi-city event outside listed years
                return None
            break
    if gid is None:
        if k in OVERRIDES:
            city, cc = OVERRIDES[k]
            gid, method, conf = _lookup(city, cc), "override", 0.95
    if gid is None and venue_hint:
        parts = [p.strip() for p in venue_hint.split(",")]
        for p in parts[1:] + parts[:1]:
            gid = _lookup(p, None)
            if gid:
                method, conf = "venue_hint", 0.85
                break
    if gid is None:
        gid = _lookup(k, None)
        method, conf = ("geonames_name", 0.75) if gid else (None, 0.0)
    words = k.split(" ")
    while gid is None and len(words) > 1:  # 'buenos aires tigre' -> 'buenos aires'; 'shenzhen futian' -> 'shenzhen'
        words = words[:-1]
        gid = _lookup(" ".join(words), None)
        method, conf = ("geonames_prefix", 0.6) if gid else (None, 0.0)
    if gid is None:
        return None
    g = geonames().set_index("geonameid").loc[gid]
    return {"geonameid": int(gid), "city": g["name"], "country": g["country"], "lat": float(g["lat"]),
            "lon": float(g["lon"]), "elevation_m": None if pd.isna(g["elevation_m"]) else float(g["elevation_m"]),
            "timezone": g["tz"], "method": method, "confidence": conf}


def haversine_km(lat1, lon1, lat2, lon2):
    lat1, lon1, lat2, lon2 = map(np.radians, (lat1, lon1, lat2, lon2))
    a = np.sin((lat2 - lat1) / 2) ** 2 + np.cos(lat1) * np.cos(lat2) * np.sin((lon2 - lon1) / 2) ** 2
    return 6371.0 * 2 * np.arcsin(np.sqrt(a))
