"""Central configuration. Everything is overridable with environment variables."""
from __future__ import annotations

import logging
import os
from dataclasses import dataclass, field
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]


@dataclass(frozen=True)
class Settings:
    database_url: str = os.environ.get(
        "ACE_DATABASE_URL", "postgresql+psycopg://ace:ace@localhost:5432/ace"
    )
    data_dir: Path = Path(os.environ.get("ACE_DATA_DIR", REPO_ROOT / "data"))
    artifact_dir: Path = Path(os.environ.get("ACE_ARTIFACT_DIR", REPO_ROOT / "artifacts"))
    # Data providers (all public; see docs/DATA_SOURCES.md for licences)
    sackmann_mirror: str = os.environ.get(
        "ACE_SACKMANN_MIRROR",
        "https://huggingface.co/datasets/Aneeshers/tennis-sackmann-archive/resolve/main",
    )
    continuation_mirror: str = os.environ.get(
        "ACE_CONTINUATION_MIRROR",
        "https://huggingface.co/datasets/minmaxxxer/atp-wta-matches-with-odds/resolve/main",
    )
    espn_base: str = os.environ.get(
        "ACE_ESPN_BASE", "https://site.api.espn.com/apis/site/v2/sports/tennis"
    )
    http_user_agent: str = os.environ.get("ACE_USER_AGENT", "ace-intelligence/0.1 (research)")
    http_min_interval_s: float = float(os.environ.get("ACE_HTTP_MIN_INTERVAL", "1.0"))
    # Modelling
    first_test_year: int = int(os.environ.get("ACE_FIRST_TEST_YEAR", "2012"))
    tours: tuple[str, ...] = field(default_factory=lambda: ("atp", "wta"))

    @property
    def raw_dir(self) -> Path:
        return self.data_dir / "raw"


settings = Settings()


def get_logger(name: str) -> logging.Logger:
    if not logging.getLogger().handlers:
        logging.basicConfig(
            level=os.environ.get("ACE_LOG_LEVEL", "INFO"),
            format="%(asctime)s %(levelname)-7s %(name)s: %(message)s",
        )
    return logging.getLogger(name)
