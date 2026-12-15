"""Live competition between model versions ("agents").

Every live match is forecast by the champion (the published probability) and, in shadow, by up to
MAX_SHADOWS other versions: the newest challenger that failed the backtest gate and the most recent
former champion. Once graded, each version has a live track record on exactly the same matches.

The live gate replaces the champion only on evidence: a shadow version must beat it on at least
MIN_LIVE_N shared graded matches, by more than LIVE_MARGIN log loss, with a paired-bootstrap 95% CI that
excludes zero. Agreement between models is never used as evidence; only results on unseen matches are.
"""
from __future__ import annotations

from pathlib import Path

import joblib
import numpy as np
import pandas as pd
from sqlalchemy import insert, select, update

from ace.config import get_logger
from ace.db import schema
from ace.db.session import get_engine, log_event, read_sql
from ace.models.features import context_flags

log = get_logger(__name__)
MAX_SHADOWS = 2
MIN_LIVE_N = 300
LIVE_MARGIN = 0.002
_BUNDLES: dict[int, dict] = {}


def ensemble_prob(bundle: dict, df: pd.DataFrame) -> np.ndarray:
    """A bundle's published probability for prepared rows (df must already hold markov_p1)."""
    P = pd.DataFrame({n: m.predict(df) for n, m in bundle["models"].items() if n != "random"}, index=df.index)
    ens = bundle["ensemble"]
    return np.asarray(ens.predict(P[ens.base], context_flags(df)), float)


def shadow_versions(tour: str, champion_id: int) -> list[tuple[int, dict]]:
    """Newest challenger and newest former champion whose artifacts still exist."""
    mv = read_sql("""SELECT id, status, artifact_path FROM model_versions
                     WHERE tour = :t AND id <> :c AND status IN ('challenger', 'retired', 'rolled_back', 'demoted_live')
                     ORDER BY id DESC""", {"t": tour, "c": champion_id})
    picks, seen = [], set()
    for r in mv.itertuples():
        kind = "challenger" if r.status == "challenger" else "former"
        if kind in seen or not Path(r.artifact_path).exists():
            continue
        seen.add(kind)
        picks.append(r)
        if len(picks) >= MAX_SHADOWS:
            break
    out = []
    for r in picks:
        if r.id not in _BUNDLES:
            try:
                _BUNDLES[r.id] = joblib.load(r.artifact_path)
            except Exception as e:  # a broken artifact must not stop forecasting
                log.warning("shadow v%d unavailable: %s", r.id, e)
                continue
        out.append((int(r.id), _BUNDLES[r.id]))
    return out


def shadow_scores(tour: str, champion_id: int, df: pd.DataFrame) -> dict[int, np.ndarray]:
    res = {}
    for vid, b in shadow_versions(tour, champion_id):
        try:
            res[vid] = ensemble_prob(b, df)
        except Exception as e:  # e.g. an old bundle that cannot read new feature rows
            log.warning("shadow v%d failed to score: %s", vid, e)
    return res


def store_shadows(conn, prediction_id: int, probs: dict[int, float]) -> None:
    for vid, p in probs.items():
        conn.execute(insert(schema.shadow_predictions).values(
            prediction_id=prediction_id, model_version_id=vid, prob_p1=float(p)))


def _ll(y, p) -> np.ndarray:
    p = np.clip(np.asarray(p, float), 1e-4, 1 - 1e-4)
    return -(y * np.log(p) + (1 - y) * np.log(1 - p))


def report(tour: str | None = None, seed: int = 0) -> list[dict]:
    """Live head-to-head of each shadow version against the champion that published the same forecasts."""
    d = read_sql("""SELECT p.tour, p.model_version_id AS champ_id, s.model_version_id AS shadow_id,
                           p.prob_p1 AS p_champ, s.prob_p1 AS p_shadow, p.outcome
                    FROM shadow_predictions s JOIN predictions p ON p.id = s.prediction_id
                    WHERE p.outcome IS NOT NULL""" + (" AND p.tour = :t" if tour else ""),
                 {"t": tour} if tour else None)
    rng = np.random.default_rng(seed)
    out = []
    for (t, c, s), g in d.groupby(["tour", "champ_id", "shadow_id"]):
        y = g["outcome"].to_numpy(float)
        diff = _ll(y, g["p_shadow"]) - _ll(y, g["p_champ"])  # < 0: shadow better
        n = len(diff)
        if n >= 30:
            boots = [diff[rng.integers(0, n, n)].mean() for _ in range(1000)]
            ci = [float(np.percentile(boots, 2.5)), float(np.percentile(boots, 97.5))]
        else:
            ci = [None, None]
        out.append({"tour": t, "champion_id": int(c), "shadow_id": int(s), "n": int(n),
                    "champion_ll": float(_ll(y, g["p_champ"]).mean()), "shadow_ll": float(_ll(y, g["p_shadow"]).mean()),
                    "diff": float(diff.mean()), "ci95": ci,
                    "champion_acc": float(((g["p_champ"] >= 0.5) == (y == 1)).mean()),
                    "shadow_acc": float(((g["p_shadow"] >= 0.5) == (y == 1)).mean())})
    return out


def run_gate() -> list[dict]:
    """Promote a shadow version that clearly beats the current champion on live matches."""
    actions = []
    eng = get_engine()
    for r in report():
        if r["n"] < MIN_LIVE_N or r["ci95"][1] is None:
            continue
        if not (r["diff"] < -LIVE_MARGIN and r["ci95"][1] < 0):
            continue
        with eng.begin() as conn:
            cur = conn.execute(select(schema.model_versions.c.id).where(
                (schema.model_versions.c.tour == r["tour"]) & (schema.model_versions.c.status == "champion"))).scalar()
            if cur != r["champion_id"]:
                continue  # champion already changed since these forecasts
            note = (f"live gate: v{r['shadow_id']} beat v{cur} on {r['n']} live matches "
                    f"(log loss {r['shadow_ll']:.4f} vs {r['champion_ll']:.4f}, CI {r['ci95'][0]:+.4f}..{r['ci95'][1]:+.4f})")
            conn.execute(update(schema.model_versions).where(schema.model_versions.c.id == cur)
                         .values(status="demoted_live"))
            conn.execute(update(schema.model_versions).where(schema.model_versions.c.id == r["shadow_id"])
                         .values(status="champion", notes=note))
        log_event("registry", "live_gate", {**r, "note": note})
        log.info(note)
        actions.append({**r, "note": note})
    return actions
