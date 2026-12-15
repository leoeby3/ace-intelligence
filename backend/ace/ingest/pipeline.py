"""Ingestion orchestration: fetch -> provenance -> canonical build -> load."""
from __future__ import annotations

from datetime import datetime, timezone

import pandas as pd
from sqlalchemy import insert, text, update

from ace.config import get_logger
from ace.db import schema
from ace.db.session import copy_dataframe, get_engine, init_db, jsonable, log_event
from ace.ingest.base import sha256_file
from ace.ingest.continuation import ContinuationProvider
from ace.ingest.sackmann import SackmannProvider
from ace.processing.canonical import BuildResult, build

log = get_logger(__name__)

MATCH_COLS = [c.name for c in schema.matches.columns]
PLAYER_COLS = [c.name for c in schema.players.columns]


def _start_run(conn, provider: str) -> int:
    return conn.execute(insert(schema.ingest_runs).values(provider=provider, status="running")
                        .returning(schema.ingest_runs.c.id)).scalar_one()


def fetch_all(offline: bool = False) -> dict[str, int]:
    """Fetch raw files from every provider, recording checksums in source_files."""
    eng = get_engine()
    init_db(eng)
    run_ids = {}
    for prov in (SackmannProvider(), ContinuationProvider()):
        with eng.begin() as conn:
            rid = _start_run(conn, prov.name)
        try:
            files = prov.fetch(offline=offline)
            if offline:  # record what is on disk
                root = prov.root
                files_meta = [{"url": None, "local_path": str(p), "sha256": sha256_file(p),
                               "bytes": p.stat().st_size, "changed": None}
                              for p in sorted(root.rglob("*.csv"))]
            else:
                files_meta = [{"url": f.url, "local_path": str(f.path), "sha256": f.sha256,
                               "bytes": f.bytes, "changed": f.changed} for f in files]
            with eng.begin() as conn:
                if files_meta:
                    conn.execute(insert(schema.source_files),
                                 [{**fm, "run_id": rid, "provider": prov.name} for fm in files_meta])
                conn.execute(update(schema.ingest_runs).where(schema.ingest_runs.c.id == rid).values(
                    status="ok", finished_at=datetime.now(timezone.utc), rows_in=len(files_meta),
                    rows_new=sum(1 for f in files_meta if f["changed"]),
                    notes=f"{prov.license}"))
            log.info("%s: %d files (%d changed)", prov.name, len(files_meta),
                     sum(1 for f in files_meta if f["changed"]))
        except Exception as e:  # keep going: other providers may still work
            log.exception("fetch failed for %s", prov.name)
            with eng.begin() as conn:
                conn.execute(update(schema.ingest_runs).where(schema.ingest_runs.c.id == rid).values(
                    status="failed", finished_at=datetime.now(timezone.utc), notes=str(e)[:2000]))
        run_ids[prov.name] = rid
    return run_ids


def build_canonical() -> BuildResult:
    sp = SackmannProvider()
    cp = ContinuationProvider()
    res = build(sp.load_matches(), sp.load_players(), cp.load_matches())
    return res


def load_canonical(res: BuildResult, run_ids: dict[str, int] | None = None) -> None:
    eng = get_engine()
    init_db(eng)
    m = res.matches.copy()
    m["ingest_run_id"] = (run_ids or {}).get("sackmann")
    for c in ("tourney_date", "match_date"):
        m[c] = pd.to_datetime(m[c]).dt.date
    m["start_time_utc"] = pd.to_datetime(m["start_time_utc"], utc=True)
    for c in ("winner_seed", "loser_seed", "winner_entry", "loser_entry"):
        m[c] = m[c].astype(str).replace({"nan": None, "None": None}).str.slice(0, 8)
    p = res.players.copy()
    p["dob"] = pd.to_datetime(p["dob"]).dt.date
    for c in ("sackmann_id",):
        p[c] = p[c].astype("Int64")
    with eng.begin() as conn:
        conn.execute(text("TRUNCATE matches, player_aliases, players, rating_history, player_state "
                          "RESTART IDENTITY CASCADE"))
    copy_dataframe(p[[c for c in PLAYER_COLS if c in p]], "players", eng)
    if len(res.aliases):
        copy_dataframe(res.aliases, "player_aliases", eng)
    copy_dataframe(m[[c for c in MATCH_COLS if c in m]], "matches", eng)
    with eng.begin() as conn:
        conn.execute(insert(schema.data_quality_reports).values(report=jsonable(res.quality)))
    log_event("ingest", "canonical_loaded", {"matches": len(m), "players": len(p),
                                             "run_ids": run_ids or {}})
    log.info("loaded %d matches / %d players", len(m), len(p))


def run(offline: bool = False) -> BuildResult:
    run_ids = fetch_all(offline=offline)
    res = build_canonical()
    load_canonical(res, run_ids)
    return res
