"""Build the canonical, validated, de-duplicated match + player tables.

Rules (see docs/DECISIONS.md):
* Sackmann is the system of record up to its last covered date per tour.
* Continuation rows that duplicate a Sackmann match (same unordered pair, +-14 days)
  are merged: the Sackmann row is kept and *enriched* with odds/start time.
* Non-duplicate continuation rows (after Sackmann's coverage ends) are appended.
* Match dates inside a tournament are estimated from the round when the source only
  gives the tournament start date (flag `date_is_estimated`).
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

import numpy as np
import pandas as pd

from ace.config import get_logger
from ace.processing.entity import WTA_OFFSET, internal_id, resolve_continuation
from ace.processing.score import parse_score

log = get_logger(__name__)

ROUND_ORDER = {"Q1": 1, "Q2": 2, "Q3": 3, "Q4": 4, "ER": 9, "R128": 10, "R64": 11, "R32": 12,
               "R16": 13, "RR": 13.5, "QF": 14, "SF": 15, "BR": 16, "F": 17}

INDOOR_PATTERNS = [
    "paris masters", "paris", "rotterdam", "marseille", "montpellier", "sofia", "metz", "stockholm",
    "antwerp", "vienna", "basel", "tour finals", "masters cup", "atp finals", "next gen", "nextgen",
    "dallas", "st. petersburg", "st petersburg", "moscow", "kremlin", "zagreb", "memphis", "linz",
    "ostrava", "luxembourg", "quebec", "cluj", "transylvania", "wta finals", "lyon", "tallinn",
    "davis cup finals", "billie jean king cup finals", "belgrade 2", "gijon", "nur-sultan", "astana",
    "almaty", "milan", "riyadh", "limoges", "jeddah", "doha 2", "brest", "bergamo", "eckental", "ortisei",
]
_INDOOR_RE = re.compile("|".join(re.escape(p) for p in INDOOR_PATTERNS))

STAT_COLS = ["ace", "df", "svpt", "1stIn", "1stWon", "2ndWon", "SvGms", "bpSaved", "bpFaced"]


_QUAL_RE = re.compile(r"^Q\d$")


def is_qual_round(rnd: object) -> bool:
    return isinstance(rnd, str) and bool(_QUAL_RE.match(rnd.strip().upper()))


def level_group(tour: str, level: str, rnd: str, file_kind: str) -> str:
    lv = str(level)
    if is_qual_round(rnd):  # Q1..Q4 — NOT "QF" (quarter-final)
        return "qual"
    if lv == "G":
        return "slam"
    if lv in ("M", "PM"):
        return "masters"
    if lv in ("A", "P", "I", "W", "O"):
        return "tour" if file_kind == "main" else ("challenger" if lv == "W" else "tour")
    if lv == "F":
        return "finals"
    if lv == "D":
        return "team"
    if lv == "C":
        return "challenger"
    if lv in ("S", "15", "25", "35", "40", "50", "60", "75", "80", "100", "125", "10", "E", "J"):
        return "itf"
    return "other"


def surface_group(s: object) -> str:
    s = str(s).strip().capitalize()
    if s in ("Hard", "Clay", "Grass"):
        return s
    if s == "Carpet":
        return "Hard"
    return "Hard"


def tourney_key(name: object) -> str:
    n = str(name).lower()
    n = re.sub(r"\b(19|20)\d\d\b", "", n)
    n = re.sub(r"\s+\d$", "", n.strip())
    n = re.sub(r"[^a-z ]", "", n)
    return re.sub(r"\s+", " ", n).strip()


def _estimate_dates(m: pd.DataFrame) -> pd.Series:
    td = m["tourney_date"]
    ro = m["round_order"]
    first = m.groupby("tourney_uid")["round_order"].transform(lambda s: s[s >= 9].min() if (s >= 9).any() else 9)
    is_q = ro < 9
    slam = m["level"].astype(str).eq("G")
    gap = np.where(slam, 2, 1)
    offs = np.where(is_q, -(5 - ro.clip(upper=4)) * np.where(slam, 1.5, 1),
                    (ro.clip(lower=9) - first.fillna(9)).clip(lower=0) * gap)
    offs = np.where(m["round"].eq("RR"), 1, offs)
    return td + pd.to_timedelta(np.round(offs).astype(int), unit="D")


@dataclass
class BuildResult:
    players: pd.DataFrame
    aliases: pd.DataFrame
    matches: pd.DataFrame
    quality: dict = field(default_factory=dict)


def build_players(sack_players: pd.DataFrame) -> pd.DataFrame:
    p = sack_players.copy()
    p["id"] = [internal_id(t, i) for t, i in zip(p["tour"], p["player_id"])]
    p["first_name"] = p["name_first"].where(p["name_first"].notna(), None)
    p["last_name"] = p["name_last"].where(p["name_last"].notna(), None)
    p["full_name"] = (p["name_first"].fillna("") + " " + p["name_last"].fillna("")).str.strip()
    p["dob"] = pd.to_datetime(p["dob"].astype("Int64").astype(str), format="%Y%m%d", errors="coerce")
    p["hand"] = p["hand"].where(p["hand"].isin(["R", "L"]), None)
    p["ioc"] = p["ioc"].where(p["ioc"].astype(str).str.len() == 3, None)
    p["height_cm"] = pd.to_numeric(p["height"], errors="coerce")
    p.loc[(p["height_cm"] < 140) | (p["height_cm"] > 225), "height_cm"] = np.nan
    p["sackmann_id"] = p["player_id"].astype("int64")
    p["resolution"] = "sackmann"
    return p[["id", "tour", "full_name", "first_name", "last_name", "hand", "dob", "ioc",
              "height_cm", "sackmann_id", "resolution"]].drop_duplicates("id")


def _common_frame(m: pd.DataFrame) -> pd.DataFrame:
    out = pd.DataFrame(index=m.index)
    out["tour"] = m["tour"]
    out["source"] = m["source"]
    out["source_key"] = m["source_key"]
    out["tourney_id"] = m["tourney_id"].astype(str)
    out["tourney_name"] = m["tourney_name"].astype(str)
    out["tourney_date"] = pd.to_datetime(m["tourney_date"].astype("Int64").astype(str), format="%Y%m%d",
                                         errors="coerce")
    out["surface"] = m["surface"].map(surface_group)
    out["indoor"] = (m["surface"].astype(str).str.lower().eq("carpet")
                     | m["tourney_name"].astype(str).str.lower().str.contains(_INDOOR_RE))
    out["level"] = m["tourney_level"].astype(str)
    out["round"] = m["round"].astype(str).str.strip().str.upper().where(m["round"].notna(), "R32")
    out["level_group"] = [level_group(t, l, r, k) for t, l, r, k in
                          zip(m["tour"], m["tourney_level"], out["round"], m["file_kind"])]
    out["draw_size"] = pd.to_numeric(m["draw_size"], errors="coerce")
    out["best_of"] = pd.to_numeric(m["best_of"], errors="coerce").fillna(3).astype(int)
    out["round_order"] = out["round"].map(ROUND_ORDER).fillna(12.0)
    out["match_num"] = pd.to_numeric(m["match_num"], errors="coerce").fillna(0)
    out["score"] = m["score"].astype(str).where(m["score"].notna(), None)
    out["minutes"] = pd.to_numeric(m["minutes"], errors="coerce")
    for s in ("winner", "loser"):
        for k in ("rank", "rank_points", "age", "seed", "entry"):
            col = f"{s}_{k}"
            out[col] = m[col] if col in m else np.nan
    for s in ("w", "l"):
        for k in STAT_COLS:
            out[f"{s}_{k}"] = pd.to_numeric(m[f"{s}_{k}"], errors="coerce")
    for c in ("winner_close_prob", "winner_open_prob", "bookmakers"):
        out[c] = pd.to_numeric(m[c], errors="coerce") if c in m else np.nan
    out["start_time_utc"] = pd.to_datetime(m["start_time_utc"], utc=True, errors="coerce") \
        if "start_time_utc" in m else pd.Series(pd.NaT, index=m.index, dtype="datetime64[ns, UTC]")
    out["tourney_uid"] = out["tour"] + ":" + out["tourney_id"]
    return out


def validate(m: pd.DataFrame) -> tuple[pd.DataFrame, dict]:
    """Flag / repair invalid rows. Returns cleaned frame and a quality report."""
    rep: dict = {"rows_in": int(len(m))}
    flags = pd.Series("", index=m.index)

    def add(mask: pd.Series, flag: str) -> None:
        nonlocal flags
        flags = flags.where(~mask, flags + flag + ";")
        rep[flag] = int(mask.sum())

    add(m["winner_id"] == m["loser_id"], "self_match")
    add(m["tourney_date"].isna(), "no_date")
    # stats consistency — invalid stat blocks are nulled (results are kept)
    for s in ("w", "l"):
        bad = ((m[f"{s}_1stIn"] > m[f"{s}_svpt"]) | (m[f"{s}_1stWon"] > m[f"{s}_1stIn"])
               | (m[f"{s}_2ndWon"] > (m[f"{s}_svpt"] - m[f"{s}_1stIn"]))
               | (m[f"{s}_bpSaved"] > m[f"{s}_bpFaced"]) | (m[f"{s}_ace"] > m[f"{s}_svpt"])
               | (m[f"{s}_svpt"] <= 0))
        add(bad.fillna(False), f"bad_stats_{s}")
        for k in STAT_COLS:
            m.loc[bad.fillna(False), f"{s}_{k}"] = np.nan
    has_stats = m["w_svpt"].notna() & m["l_svpt"].notna()
    rep["with_stats"] = int(has_stats.sum())
    m.loc[(m["minutes"] < 15) | (m["minutes"] > 420), "minutes"] = np.nan
    parsed = m["score"].map(parse_score)
    m["outcome_type"] = parsed.map(lambda p: p.outcome)
    add(~parsed.map(lambda p: p.valid) & m["outcome_type"].ne("wo"), "unparsed_score")
    # potential duplicates: same unordered pair, same tournament, same round
    a = m[["winner_id", "loser_id"]].min(axis=1).astype(str)
    b = m[["winner_id", "loser_id"]].max(axis=1).astype(str)
    m["_pair"] = a + "-" + b
    key = ["tourney_uid", "round", "_pair"]
    dup = m.duplicated(key, keep=False) & m["round"].ne("RR")
    add(dup, "possible_duplicate")
    m["quality_flags"] = flags.where(flags != "", None)
    keep = ~m["quality_flags"].fillna("").str.contains("self_match|no_date")
    m = m[keep].copy()
    second = m.duplicated(key, keep="first") & m["round"].ne("RR")
    rep["dropped_duplicates"] = int(second.sum())
    m = m[~second].drop(columns=["_pair"])
    rep["rows_out"] = int(len(m))
    return m, rep


def build(sack_matches: pd.DataFrame, sack_players: pd.DataFrame,
          cont_matches: pd.DataFrame) -> BuildResult:
    quality: dict = {}
    players = build_players(sack_players)

    s = _common_frame(sack_matches)
    s["winner_id"] = [internal_id(t, i) for t, i in zip(sack_matches["tour"], sack_matches["winner_id"])]
    s["loser_id"] = [internal_id(t, i) for t, i in zip(sack_matches["tour"], sack_matches["loser_id"])]
    s["match_date"] = _estimate_dates(s)
    s["date_is_estimated"] = True

    known = set(players["id"])
    missing = (set(s["winner_id"]) | set(s["loser_id"])) - known
    if missing:  # players appearing in matches but not in players file
        quality["players_missing_from_player_file"] = len(missing)
        extra = []
        for pid in missing:
            row = s[s["winner_id"] == pid].head(1)
            nm = sack_matches.loc[row.index, "winner_name"] if len(row) else \
                sack_matches.loc[s[s["loser_id"] == pid].head(1).index, "loser_name"]
            extra.append({"id": pid, "tour": "wta" if pid >= WTA_OFFSET else "atp",
                          "full_name": str(nm.iloc[0]) if len(nm) else f"Player {pid}",
                          "resolution": "sackmann:match_only"})
        players = pd.concat([players, pd.DataFrame(extra)], ignore_index=True)

    aliases = pd.DataFrame()
    if len(cont_matches):
        c = _common_frame(cont_matches)
        c["match_date"] = c["start_time_utc"].dt.tz_convert(None).dt.normalize()
        est = _estimate_dates(c)
        c["date_is_estimated"] = c["match_date"].isna()
        c["match_date"] = c["match_date"].fillna(est)
        cm = cont_matches.copy()
        cm["match_date"] = c["match_date"]
        s_for_res = s[["tour", "match_date", "score", "winner_id", "loser_id"]]
        mapping, new_players, aliases = resolve_continuation(cm, s_for_res, players)
        c["winner_id"] = [mapping[(t, str(i))] for t, i in zip(cm["tour"], cm["winner_id"])]
        c["loser_id"] = [mapping[(t, str(i))] for t, i in zip(cm["tour"], cm["loser_id"])]
        if len(new_players):
            players = pd.concat([players, new_players], ignore_index=True)
        # fill player bio gaps from the continuation feed (hand/height) where Sackmann lacks them
        # ---- de-duplicate against Sackmann ---------------------------------------
        s_pairs = s[["tour", "winner_id", "loser_id", "match_date"]].copy()
        s_pairs["a"] = s_pairs[["winner_id", "loser_id"]].min(axis=1)
        s_pairs["b"] = s_pairs[["winner_id", "loser_id"]].max(axis=1)
        c["a"] = c[["winner_id", "loser_id"]].min(axis=1)
        c["b"] = c[["winner_id", "loser_id"]].max(axis=1)
        lo = c["match_date"].min() - pd.Timedelta(days=30)
        sp = s_pairs[s_pairs["match_date"] >= lo].reset_index().rename(columns={"index": "s_idx"})
        j = c.reset_index().rename(columns={"index": "c_idx"}).merge(
            sp, on=["tour", "a", "b"], suffixes=("", "_s"))
        j = j[(j["match_date"] - j["match_date_s"]).abs() <= pd.Timedelta(days=14)]
        j = j.sort_values("c_idx").drop_duplicates("c_idx").drop_duplicates("s_idx")
        # enrich Sackmann rows with odds + exact start time
        for col in ("winner_close_prob", "winner_open_prob", "bookmakers"):
            vals = c.loc[j["c_idx"], col].to_numpy()
            # continuation probabilities are from the continuation winner's view
            if col.endswith("prob"):
                same = (c.loc[j["c_idx"], "winner_id"].to_numpy() == s.loc[j["s_idx"], "winner_id"].to_numpy())
                vals = np.where(same, vals, 1 - vals)
            s.loc[j["s_idx"], col] = vals
        s.loc[j["s_idx"], "start_time_utc"] = pd.Series(c.loc[j["c_idx"], "start_time_utc"].to_list(),
                                                       index=j["s_idx"].to_numpy(), dtype="datetime64[ns, UTC]")
        exact_dates = c.loc[j["c_idx"], "match_date"].to_numpy()
        s.loc[j["s_idx"], "match_date"] = exact_dates
        s.loc[j["s_idx"], "date_is_estimated"] = False
        quality["continuation_rows"] = int(len(c))
        quality["continuation_merged_into_sackmann"] = int(len(j))
        # only append continuation rows after Sackmann's coverage for that tour
        last = s[s["level_group"].isin(["slam", "masters", "tour", "finals", "team"])] \
            .groupby("tour")["match_date"].max()
        rest = c.drop(index=j["c_idx"])
        cutoff = rest["tour"].map(last) - pd.Timedelta(days=3)
        unmatched_overlap = rest[rest["match_date"] <= cutoff]
        quality["continuation_unmatched_in_overlap"] = int(len(unmatched_overlap))
        appended = rest[rest["match_date"] > cutoff]
        quality["continuation_appended"] = int(len(appended))
        quality["sackmann_last_date"] = {k: str(v.date()) for k, v in last.items()}
        c = appended.drop(columns=["a", "b"])
        m = pd.concat([s, c], ignore_index=True)
    else:
        m = s

    m, vrep = validate(m)
    # ATP Grand Slam main draws are always best-of-5 (the source records 3 on a few RET/W-O rows)
    fix_bo = (m["tour"] == "atp") & (m["level_group"] == "slam") & (m["best_of"] != 5)
    m.loc[fix_bo, "best_of"] = 5
    vrep["atp_slam_best_of_corrected"] = int(fix_bo.sum())
    # dates within an event must not decrease with the round (exact dates merged from the odds
    # source occasionally put a semi-final before its quarter-final)
    order = m.sort_values(["tourney_uid", "round_order", "match_date"], kind="mergesort").index
    cm = m.loc[order].groupby("tourney_uid")["match_date"].cummax()
    moved = cm != m.loc[order, "match_date"]
    m.loc[order, "match_date"] = cm
    vrep["dates_raised_to_round_order"] = int(moved.sum())
    quality["validation"] = vrep
    m["is_tour_main"] = m["level_group"].isin(["slam", "masters", "tour", "finals"])
    m = m.sort_values(["match_date", "tourney_date", "tourney_uid", "round_order", "match_num"],
                      kind="mergesort").reset_index(drop=True)
    m["seq"] = np.arange(len(m), dtype=np.int64)
    m["id"] = m["seq"] + 1
    quality["matches_by_tour_level"] = m.groupby(["tour", "level_group"]).size() \
        .rename("n").reset_index().to_dict(orient="records")
    quality["date_range"] = {t: [str(g["match_date"].min().date()), str(g["match_date"].max().date())]
                             for t, g in m.groupby("tour")}
    quality["players"] = int(len(players))
    log.info("canonical build: %d matches, %d players", len(m), len(players))
    return BuildResult(players=players, aliases=aliases, matches=m, quality=quality)
