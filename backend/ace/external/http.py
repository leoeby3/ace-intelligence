"""Polite fetcher shared by the external-data collectors.

Rules applied to every request:
  * robots.txt is fetched once per host and obeyed (disallowed URLs are skipped and logged);
  * a minimum interval per host (default 2 s; some hosts slower);
  * an identifying User-Agent;
  * retries with exponential back-off on 429/5xx; a 429 also pauses that host for 15 minutes;
  * every request is written to `crawl_log` (job, url, status, bytes) for auditability.
"""
from __future__ import annotations

import time
import urllib.robotparser
from urllib.parse import urlparse

import requests
from sqlalchemy import insert

from ace.config import get_logger, settings
from ace.db import schema
from ace.db.session import get_engine

log = get_logger(__name__)

HOST_INTERVAL = {"bulk.meteostat.net": 1.5, "site.api.espn.com": 3.0, "now.core.api.espn.com": 3.0,
                 "feeds.bbci.co.uk": 5.0}
DEFAULT_INTERVAL = 2.0
PAUSE_ON_429_S = 900


class PoliteFetcher:
    def __init__(self, job: str):
        self.job = job
        self.s = requests.Session()
        self.s.headers["User-Agent"] = settings.http_user_agent
        self._last: dict[str, float] = {}
        self._paused_until: dict[str, float] = {}
        self._robots: dict[str, urllib.robotparser.RobotFileParser | None] = {}

    def _allowed(self, url: str) -> bool:
        p = urlparse(url)
        host = p.netloc
        if host not in self._robots:
            rp = urllib.robotparser.RobotFileParser()
            try:
                r = self.s.get(f"{p.scheme}://{host}/robots.txt", timeout=20)
                if r.status_code == 200:
                    rp.parse(r.text.splitlines())
                    self._robots[host] = rp
                else:  # no robots.txt (or not readable): treat as allowed, per the convention
                    self._robots[host] = None
            except requests.RequestException:
                self._robots[host] = None
        rp = self._robots[host]
        return True if rp is None else rp.can_fetch(settings.http_user_agent, url)

    def _log(self, url: str, status: int, nbytes: int, note: str = "") -> None:
        try:
            with get_engine().begin() as c:
                c.execute(insert(schema.crawl_log).values(job=self.job, url=url[:2000], status=status,
                                                          bytes=nbytes, note=note[:500]))
        except Exception as e:  # logging must never break collection
            log.debug("crawl_log write failed: %s", e)

    def get(self, url: str, timeout: int = 60) -> requests.Response | None:
        host = urlparse(url).netloc
        if time.monotonic() < self._paused_until.get(host, 0):
            return None
        if not self._allowed(url):
            self._log(url, 0, 0, "disallowed by robots.txt")
            return None
        interval = HOST_INTERVAL.get(host, DEFAULT_INTERVAL)
        for attempt in range(4):
            wait = interval - (time.monotonic() - self._last.get(host, 0))
            if wait > 0:
                time.sleep(wait)
            self._last[host] = time.monotonic()
            try:
                r = self.s.get(url, timeout=timeout)
            except requests.RequestException as e:
                self._log(url, -1, 0, str(e))
                time.sleep(2 ** attempt)
                continue
            self._log(url, r.status_code, len(r.content))
            if r.status_code == 429:
                self._paused_until[host] = time.monotonic() + PAUSE_ON_429_S
                log.warning("%s rate-limited us; pausing that host for %d s", host, PAUSE_ON_429_S)
                return None
            if r.status_code >= 500:
                time.sleep(2 ** attempt * 2)
                continue
            return r
        return None
