"""Jeff Sackmann tennis_atp / tennis_wta data (CC BY-NC-SA 4.0).

The original GitHub repositories went offline in mid-2026; we read an archival
mirror on Hugging Face (configurable via ACE_SACKMANN_MIRROR) that keeps the exact
upstream files and licence. Coverage: ATP tour 1968-2026-05, ATP challengers /
qualifying 1978-2026-06, WTA tour 2010-2026-05 (+ ITF/qualifying).
"""
from __future__ import annotations

from pathlib import Path

import pandas as pd

from ace.config import get_logger, settings
from ace.ingest.base import FetchedFile, PoliteSession, Provider, download

log = get_logger(__name__)

ATP_MAIN_YEARS = range(1985, 2027)
ATP_CHALL_YEARS = range(2000, 2027)
WTA_MAIN_YEARS = range(2010, 2027)
WTA_ITF_YEARS = range(2005, 2027)


def _file_list() -> list[str]:
    f = [f"atp/atp_matches_{y}.csv" for y in ATP_MAIN_YEARS]
    f += [f"atp/atp_matches_qual_chall_{y}.csv" for y in ATP_CHALL_YEARS]
    f += [f"wta/wta_matches_{y}.csv" for y in WTA_MAIN_YEARS]
    f += [f"wta/wta_matches_qual_itf_{y}.csv" for y in WTA_ITF_YEARS]
    f += ["atp/atp_players.csv", "wta/wta_players.csv",
          "atp/atp_rankings_current.csv", "wta/wta_rankings_current.csv",
          "atp/atp_rankings_20s.csv", "wta/wta_rankings_20s.csv",
          "atp/atp_rankings_10s.csv", "wta/wta_rankings_10s.csv"]
    return f


class SackmannProvider(Provider):
    name = "sackmann"
    license = "CC BY-NC-SA 4.0 — data by Jeff Sackmann / Tennis Abstract"
    description = "Historical ATP/WTA match results, match stats, players and rankings"

    def __init__(self, root: Path | None = None):
        self.root = root or settings.raw_dir / "sackmann"

    def fetch(self, offline: bool = False) -> list[FetchedFile]:
        out: list[FetchedFile] = []
        if offline:
            return out
        sess = PoliteSession(min_interval=0.25)
        for rel in _file_list():
            url = f"{settings.sackmann_mirror}/{rel}"
            ff = download(sess, url, self.root / rel, optional=True)
            if ff is None:
                log.warning("missing upstream file %s", rel)
                continue
            out.append(ff)
        return out

    def load_matches(self) -> pd.DataFrame:
        frames = []
        for rel in _file_list():
            if "matches" not in rel:
                continue
            p = self.root / rel
            if not p.exists():
                continue
            df = pd.read_csv(p, low_memory=False, dtype={"tourney_level": str, "winner_seed": str,
                                                         "loser_seed": str, "winner_entry": str,
                                                         "loser_entry": str, "tourney_id": str})
            if df.empty:
                continue
            tour = rel.split("/")[0]
            df["tour"] = tour
            df["file_kind"] = ("main" if rel.split("_matches_")[1][:4].isdigit() else "qual_chall_itf")
            frames.append(df)
        m = pd.concat(frames, ignore_index=True)
        m["source"] = "sackmann"
        m["source_key"] = ("sackmann:" + m["tour"] + ":" + m["tourney_id"].astype(str) + ":"
                           + m["match_num"].astype(str) + ":" + m["winner_id"].astype(str) + ":"
                           + m["loser_id"].astype(str))
        before = len(m)
        m = m.drop_duplicates("source_key")
        if before != len(m):
            log.info("sackmann: dropped %d exact duplicate rows", before - len(m))
        return m

    def load_players(self) -> pd.DataFrame:
        frames = []
        for tour in ("atp", "wta"):
            p = self.root / tour / f"{tour}_players.csv"
            df = pd.read_csv(p, low_memory=False)
            df["tour"] = tour
            frames.append(df)
        return pd.concat(frames, ignore_index=True)

    def load_rankings(self, tour: str) -> pd.DataFrame:
        frames = []
        for suffix in ("10s", "20s", "current"):
            p = self.root / tour / f"{tour}_rankings_{suffix}.csv"
            if p.exists():
                frames.append(pd.read_csv(p))
        r = pd.concat(frames, ignore_index=True).drop_duplicates(["ranking_date", "player"])
        return r
