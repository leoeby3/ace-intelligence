"""Continuous learning loop: grade predictions, track live performance, detect drift.

Retraining is deliberately NOT automatic per result. `ace retrain` (scheduled weekly)
re-ingests, rebuilds features, re-runs the walk-forward backtest and registers a
challenger bundle that is promoted only if it is not worse (see registry.py).
"""
from __future__ import annotations

import json
from datetime import datetime, timezone

import numpy as np
import pandas as pd
from scipy import stats as st
from sqlalchemy import text

from ace.backtest.metrics import calibration_curve, metrics
from ace.config import get_logger
from ace.db.session import get_engine, jsonable, log_event, read_sql
from ace.features.dataset import artifact_dir

log = get_logger(__name__)


def grade() -> int:
    """Attach outcomes to predictions whose matches have finished."""
    eng = get_engine()
    with eng.begin() as conn:
        res = conn.execute(text("""
            UPDATE predictions p SET outcome = CASE WHEN u.winner_side = 1 THEN 1 ELSE 0 END,
                                     graded_at = now()
            FROM upcoming_matches u
            WHERE p.upcoming_id = u.id AND p.outcome IS NULL AND u.winner_side IN (1, 2)
              AND u.status = 'STATUS_FINAL'
              AND coalesce(u.score, '') NOT ILIKE '%%w/o%%'"""))
        n = res.rowcount
    log_event("learning", "graded", {"n": n})
    return n


def ledger(final_only: bool = True) -> pd.DataFrame:
    """One graded row per match: the latest prediction made before the scheduled start."""
    q = """SELECT DISTINCT ON (p.upcoming_id) p.*, u.start_time_utc, u.tournament, u.surface, u.level,
                  u.round, u.score, u.winner_side
           FROM predictions p JOIN upcoming_matches u ON u.id = p.upcoming_id
           WHERE p.created_at <= u.start_time_utc + interval '5 minutes'
           ORDER BY p.upcoming_id, p.created_at DESC"""
    d = read_sql(q)
    if final_only:
        d = d[d["outcome"].notna()]
    return d


def live_report() -> dict:
    d = ledger()
    if d.empty:
        return {"n": 0, "message": "No graded live predictions yet."}
    out = {"overall": metrics(d["outcome"], d["prob_p1"]), "calibration": calibration_curve(d["outcome"], d["prob_p1"])}
    out["by_tour"] = {t: metrics(g["outcome"], g["prob_p1"]) for t, g in d.groupby("tour")}
    out["by_confidence"] = {c: metrics(g["outcome"], g["prob_p1"]) for c, g in d.groupby("confidence")}
    out["by_surface"] = {s: metrics(g["outcome"], g["prob_p1"]) for s, g in d.groupby("surface")}
    out["drift"] = drift(d)
    return out


def _expected_ll() -> dict:
    p = artifact_dir() / "backtest_summary.json"
    if not p.exists():
        return {}
    s = json.loads(p.read_text())
    out = {}
    for t in ("atp", "wta"):
        if t in s:
            last = [r for r in s[t]["yearly_log_loss"] if "ensemble" in r]
            if last:
                out[t] = float(np.mean([r["ensemble"] for r in last[-2:]]))
    return out


def drift(d: pd.DataFrame) -> dict:
    """Is live log loss significantly worse than the backtest expectation?"""
    exp = _expected_ll()
    res = {}
    for t, g in d.groupby("tour"):
        if t not in exp or len(g) < 30:
            res[t] = {"status": "insufficient data", "n": int(len(g))}
            continue
        p = np.clip(g["prob_p1"].to_numpy(), 1e-4, 1 - 1e-4)
        y = g["outcome"].to_numpy()
        ll = -(y * np.log(p) + (1 - y) * np.log(1 - p))
        tstat, pval = st.ttest_1samp(ll, exp[t], alternative="greater")
        res[t] = {"n": int(len(g)), "live_log_loss": float(ll.mean()), "expected_log_loss": exp[t],
                  "p_value_worse": float(pval),
                  "status": "drift" if (pval < 0.05 and len(g) >= 100) else "ok"}
    return res


def backtest_drift(tour: str) -> list[dict]:
    """Calibration over time from the walk-forward run (ECE per season)."""
    p = artifact_dir() / f"oof_{tour}.parquet"
    if not p.exists():
        return []
    o = pd.read_parquet(p).dropna(subset=["ensemble"])
    return [{"year": int(y), **metrics(g["y"], g["ensemble"])} for y, g in o.groupby("year")]
