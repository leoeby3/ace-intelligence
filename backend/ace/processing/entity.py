"""Player entity resolution across providers.

Internal player ids:
  ATP Sackmann players: sackmann_id
  WTA Sackmann players: sackmann_id + 1_000_000
  New players first seen in another provider: 5_000_000 + n

Resolution of continuation-provider ids (alphanumeric, names like "Sinner J."):
  1. Match co-occurrence: identical score strings within +-10 days in both sources
     vote for winner->winner and loser->loser pairings (very strong evidence).
  2. Name key (normalised surname + first initial) restricted to recently active
     players, disambiguated by country (IOC), then by age implied by date of birth.
  3. Otherwise a new player entity is created (method="new").
Every decision is stored with a method and confidence in player_aliases.
"""
from __future__ import annotations

import re
import unicodedata
from collections import Counter, defaultdict

import numpy as np
import pandas as pd

from ace.config import get_logger

log = get_logger(__name__)

WTA_OFFSET = 1_000_000
NEW_OFFSET = 5_000_000


def norm(s: object) -> str:
    if not isinstance(s, str):
        return ""
    s = unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z]", "", s.lower())


def internal_id(tour: str, sackmann_id: int) -> int:
    return int(sackmann_id) + (WTA_OFFSET if tour == "wta" else 0)


def parse_abbrev(name: str) -> tuple[str, str]:
    """'Auger-Aliassime F.' -> ('augeraliassime', 'f'); 'Etcheverry T. M.' -> ('etcheverry','t')."""
    toks = str(name).replace("-", " ").split()
    initials = [t for t in toks if t.endswith(".")]
    last = [t for t in toks if not t.endswith(".")]
    if initials:
        return norm("".join(last)), norm(initials[0])[:1]
    # no initials (e.g. "Tam Sin Hang"): treat first token as surname
    return norm(toks[0]) if toks else "", norm(toks[1])[:1] if len(toks) > 1 else ""


def sackmann_keys(first: object, last: object) -> set[str]:
    f, l = norm(first), norm(last)
    keys = {l + "|" + f[:1]}
    lt = str(last).replace("-", " ").split() if isinstance(last, str) else []
    ft = str(first).replace("-", " ").split() if isinstance(first, str) else []
    if len(lt) > 1:  # "Dellien Velasco" vs source "Dellien" and vice versa
        keys.add(norm(lt[0]) + "|" + f[:1])
    if ft and len(ft) > 1:  # surname-first ordering for some Asian names
        keys.add(norm(ft[0]) + "|" + norm(last)[:1])
    keys.add(norm(first) + "|" + norm(last)[:1])  # swapped order
    return keys


def _norm_score(s: object) -> str:
    return re.sub(r"\s+", " ", str(s).strip().upper())


def resolve_continuation(cont: pd.DataFrame, sack: pd.DataFrame,
                         players: pd.DataFrame) -> tuple[dict[tuple[str, str], int], pd.DataFrame, pd.DataFrame]:
    """Map (tour, continuation_player_id) -> internal player id.

    cont: continuation matches; sack: Sackmann matches (with internal winner/loser ids,
    `match_date`); players: Sackmann player table with internal `id`.
    Returns mapping, new-player table and an alias table (player_id, provider, external_id, alias, confidence, method).
    """
    mapping: dict[tuple[str, str], int] = {}
    alias_rows = []

    # names, age per continuation id
    side = []
    for s in ("winner", "loser"):
        side.append(pd.DataFrame({
            "tour": cont["tour"], "ext": cont[f"{s}_id"].astype(str), "name": cont[f"{s}_name"],
            "ioc": cont[f"{s}_ioc"], "age": cont[f"{s}_age"], "date": cont["match_date"],
            "hand": cont[f"{s}_hand"]}))
    ext = pd.concat(side, ignore_index=True)
    ext_info = ext.dropna(subset=["ext"]).groupby(["tour", "ext"]).agg(
        name=("name", "last"), ioc=("ioc", "last"), hand=("hand", "last"),
        age=("age", "last"), date=("date", "last")).reset_index()

    # ---- 1. co-occurrence votes -------------------------------------------------
    votes: dict[tuple[str, str], Counter] = defaultdict(Counter)
    lo = cont["match_date"].min() - pd.Timedelta(days=15)
    s_recent = sack[sack["match_date"] >= lo].copy()
    s_recent["nscore"] = s_recent["score"].map(_norm_score)
    c = cont.copy()
    c["nscore"] = c["score"].map(_norm_score)
    s_idx = s_recent.groupby(["tour", "nscore"])
    groups = {k: g for k, g in s_idx}
    sid_keys = {}
    for _, r in players.iterrows():
        sid_keys[r["id"]] = sackmann_keys(r["first_name"], r["last_name"])
    for r in c.itertuples(index=False):
        g = groups.get((r.tour, r.nscore))
        if g is None or r.nscore in ("W/O", ""):
            continue
        near = g[(g["match_date"] - r.match_date).abs() <= pd.Timedelta(days=10)]
        if len(near) == 0 or len(near) > 25:
            continue
        wk = "|".join(parse_abbrev(r.winner_name))
        lk = "|".join(parse_abbrev(r.loser_name))
        for s in near.itertuples(index=False):
            # require at least one name to agree, so that common scores (6-4 6-4)
            # do not create spurious votes
            w_ok = wk in sid_keys.get(s.winner_id, ())
            l_ok = lk in sid_keys.get(s.loser_id, ())
            if w_ok or l_ok:
                votes[(r.tour, str(r.winner_id))][s.winner_id] += 2 if w_ok else 1
                votes[(r.tour, str(r.loser_id))][s.loser_id] += 2 if l_ok else 1

    for key, cnt in votes.items():
        (best, n), *rest = cnt.most_common(2) + [(None, 0)]
        second = rest[0][1] if rest else 0
        if n >= 3 and n >= 2 * second:
            mapping[key] = int(best)
            alias_rows.append((int(best), key, "cooccurrence", min(0.99, 0.7 + 0.03 * n)))

    # ---- 2. name key + country + age -------------------------------------------
    pl = players.copy()
    key_index: dict[tuple[str, str], list[int]] = defaultdict(list)
    for r in pl.itertuples(index=False):
        for k in sid_keys[r.id]:
            key_index[(r.tour, k)].append(r.id)
    pinfo = pl.set_index("id")
    used = set(mapping.values())
    for r in ext_info.itertuples(index=False):
        key = (r.tour, r.ext)
        if key in mapping:
            continue
        k = "|".join(parse_abbrev(r.name))
        cands = [i for i in key_index.get((r.tour, k), []) if i not in used]
        if not cands:
            continue
        cdf = pinfo.loc[cands]
        if isinstance(r.ioc, str) and len(r.ioc) == 3:
            same = cdf[cdf["ioc"] == r.ioc]
            if len(same):
                cdf = same
        if pd.notna(r.age) and cdf["dob"].notna().any():
            implied = (r.date - pd.to_timedelta(r.age * 365.25, unit="D"))
            diff = (cdf["dob"] - implied).abs().dt.days
            close = cdf[diff <= 120]
            if len(close):
                cdf = close
            elif cdf["dob"].notna().all():
                cdf = cdf.iloc[0:0]
        if len(cdf) == 1:
            pid = int(cdf.index[0])
            mapping[key] = pid
            used.add(pid)
            alias_rows.append((pid, key, "name_ioc_age", 0.9))

    # ---- 3. new entities ----------------------------------------------------------
    n_new = 0
    new_players = []
    for r in ext_info.itertuples(index=False):
        key = (r.tour, r.ext)
        if key in mapping:
            continue
        pid = NEW_OFFSET + n_new + (WTA_OFFSET if r.tour == "wta" else 0)
        n_new += 1
        mapping[key] = pid
        last, _ = (str(r.name).rsplit(" ", 1) + [""])[:2] if " " in str(r.name) else (r.name, "")
        dob = (r.date - pd.to_timedelta(r.age * 365.25, unit="D")) if pd.notna(r.age) else pd.NaT
        new_players.append({"id": pid, "tour": r.tour, "full_name": r.name, "first_name": None,
                            "last_name": last, "hand": r.hand if r.hand in ("R", "L") else None,
                            "dob": dob, "ioc": r.ioc if isinstance(r.ioc, str) else None,
                            "height_cm": np.nan, "sackmann_id": None, "resolution": "new:continuation"})
        alias_rows.append((pid, key, "new", 1.0))

    names = ext_info.set_index(["tour", "ext"])["name"].to_dict()
    aliases = pd.DataFrame([{"player_id": pid, "provider": "continuation", "external_id": f"{k[0]}:{k[1]}",
                             "alias": names.get(k), "confidence": conf, "method": meth}
                            for pid, k, meth, conf in alias_rows])
    stats = aliases["method"].value_counts().to_dict() if len(aliases) else {}
    log.info("entity resolution (continuation): %s", stats)
    return mapping, pd.DataFrame(new_players), aliases
