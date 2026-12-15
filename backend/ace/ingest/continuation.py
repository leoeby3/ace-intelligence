"""Weekly continuation of the Sackmann layout with bookmaker closing odds (CC BY 4.0).

Hugging Face dataset `minmaxxxer/atp-wta-matches-with-odds`: ATP + WTA tour-level main
draws 2025-2026, updated every Monday. Player ids are the source's own (alphanumeric)
and names are abbreviated ("Sinner J."), so these rows must go through entity
resolution before they can be joined to Sackmann history.
"""
from __future__ import annotations

from datetime import date
from pathlib import Path

import pandas as pd

from ace.config import get_logger, settings
from ace.ingest.base import FetchedFile, PoliteSession, Provider, download

log = get_logger(__name__)


def _years() -> list[int]:
    return list(range(2025, date.today().year + 1))


class ContinuationProvider(Provider):
    name = "continuation"
    license = "CC BY 4.0 — minmaxxxer/atp-wta-matches-with-odds (Hugging Face)"
    description = "2025+ tour-level results, match stats, start times and closing odds"

    def __init__(self, root: Path | None = None):
        self.root = root or settings.raw_dir / "odds"

    def fetch(self, offline: bool = False) -> list[FetchedFile]:
        if offline:
            return []
        sess = PoliteSession(min_interval=0.5)
        out = []
        for tour in ("atp", "wta"):
            for y in _years():
                rel = f"{tour}_matches_{y}.csv"
                ff = download(sess, f"{settings.continuation_mirror}/{rel}", self.root / rel,
                              optional=True)
                if ff:
                    out.append(ff)
        return out

    def load_matches(self) -> pd.DataFrame:
        frames = []
        for p in sorted(self.root.glob("*_matches_*.csv")):
            df = pd.read_csv(p, low_memory=False, dtype={"winner_id": str, "loser_id": str,
                                                         "tourney_id": str, "match_id": str})
            df["tour"] = p.name[:3]
            frames.append(df)
        if not frames:
            return pd.DataFrame()
        m = pd.concat(frames, ignore_index=True)
        m["source"] = "continuation"
        m["file_kind"] = "main"
        m["source_key"] = "cont:" + m["tour"] + ":" + m["match_id"].astype(str)
        return m.drop_duplicates("source_key")
