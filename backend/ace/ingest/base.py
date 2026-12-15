"""Provider interface + polite HTTP client.

A provider knows how to *fetch* raw files/payloads and how to *parse* them into a
standard long-form DataFrame. Adding a provider = subclass `Provider`, register it
in `ace.ingest.registry`. Nothing downstream changes.
"""
from __future__ import annotations

import hashlib
import time
from abc import ABC, abstractmethod
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pandas as pd
import requests

from ace.config import get_logger, settings

log = get_logger(__name__)


class PoliteSession:
    """requests.Session with a minimum interval between calls, retries and a UA."""

    def __init__(self, min_interval: float | None = None):
        self.s = requests.Session()
        self.s.headers["User-Agent"] = settings.http_user_agent
        self.min_interval = settings.http_min_interval_s if min_interval is None else min_interval
        self._last = 0.0

    def get(self, url: str, **kw: Any) -> requests.Response:
        last_exc: Exception | None = None
        for attempt in range(4):
            wait = self.min_interval - (time.monotonic() - self._last)
            if wait > 0:
                time.sleep(wait)
            self._last = time.monotonic()
            try:
                r = self.s.get(url, timeout=kw.pop("timeout", 60), **kw)
                if r.status_code in (429, 500, 502, 503, 504):
                    raise requests.HTTPError(f"{r.status_code} for {url}")
                return r
            except (requests.ConnectionError, requests.Timeout, requests.HTTPError) as e:
                last_exc = e
                time.sleep(2 ** attempt)
        raise RuntimeError(f"GET failed after retries: {url}: {last_exc}")


@dataclass
class FetchedFile:
    url: str
    path: Path
    sha256: str
    bytes: int
    changed: bool


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def download(session: PoliteSession, url: str, dest: Path, optional: bool = False) -> FetchedFile | None:
    dest.parent.mkdir(parents=True, exist_ok=True)
    old = sha256_file(dest) if dest.exists() else None
    r = session.get(url)
    if r.status_code == 404 and optional:
        return None
    r.raise_for_status()
    tmp = dest.with_suffix(dest.suffix + ".part")
    tmp.write_bytes(r.content)
    tmp.replace(dest)
    new = sha256_file(dest)
    return FetchedFile(url, dest, new, dest.stat().st_size, new != old)


class Provider(ABC):
    name: str = "base"
    license: str = ""
    description: str = ""

    @abstractmethod
    def fetch(self, offline: bool = False) -> list[FetchedFile]:
        """Download (or locate cached) raw files. offline=True uses only the cache."""

    @abstractmethod
    def load_matches(self) -> pd.DataFrame:
        """Return matches in the Sackmann-compatible column layout plus `tour`,
        `source`, `source_key` columns."""
