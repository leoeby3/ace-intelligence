"""Model registry: versioned production bundles, champion / challenger, rollback.

A bundle = all fitted base models + stacking meta-model for one tour, trained on all
seasons up to the data cut-off, plus the walk-forward metrics that justified it.
Promotion rule (like-for-like): the current champion is scored on every match played
after its training cut-off (genuinely out-of-sample for it), and the challenger's
walk-forward ensemble predictions for exactly the same matches are compared with it.
The challenger is promoted unless its log loss there is worse by more than 0.001.
With fewer than MIN_GATE_N such matches, the comparison falls back to the two
versions' full walk-forward log loss (flagged in the version notes). Every version is kept on disk; rollback re-promotes the
previous champion.
"""
from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
from sqlalchemy import insert, select, update

from ace.backtest.walkforward import ENSEMBLE_EXCLUDE, TRAIN_START, prepare
from ace.config import get_logger
from ace.db import schema
from ace.db.session import get_engine, init_db, jsonable, log_event
from ace.features.dataset import artifact_dir
from ace.models.ensemble import StackingEnsemble
from ace.models.features import context_flags
from ace.models.library import all_models

log = get_logger(__name__)
PROMOTION_TOLERANCE = 0.001
MIN_GATE_N = 300


def _gate(champ, f: pd.DataFrame, oof: pd.DataFrame) -> dict | None:
    """Champion vs challenger on the same matches the champion never saw."""
    try:
        old = joblib.load(champ["artifact_path"])
    except Exception as e:  # missing artifact: cannot run the gate
        log.warning("gate: cannot load champion artifact: %s", e)
        return None
    cut = pd.Timestamp(old["data_as_of"])
    new = oof.dropna(subset=["ensemble"]).merge(f[["match_id", "match_date"]], on="match_id")
    new = new[pd.to_datetime(new["match_date"]) > cut]
    if len(new) < MIN_GATE_N:
        return {"n": int(len(new))}
    df = f.set_index("match_id").loc[new["match_id"]].reset_index()
    P = pd.DataFrame({n: m.predict(df) for n, m in old["models"].items() if n != "random"})
    p_old = old["ensemble"].predict(P[old["ensemble"].base], context_flags(df))
    y = new["y"].to_numpy()

    def ll(p):
        p = np.clip(np.asarray(p, float), 1e-4, 1 - 1e-4)
        return float(-np.mean(y * np.log(p) + (1 - y) * np.log(1 - p)))
    return {"n": int(len(new)), "champion_ll": ll(p_old), "challenger_ll": ll(new["ensemble"]),
            "since": str(cut.date())}


def train_bundle(tour: str, backtest_summary: dict | None = None) -> dict:
    f = prepare(tour)
    train = f[f["year"] >= TRAIN_START[tour]]
    models = {}
    for m in all_models():
        if m.needs_fit:
            m.fit(train)
        models[m.name] = m
    oof = pd.read_parquet(artifact_dir() / f"oof_{tour}.parquet")
    base = [n for n in models if n not in ENSEMBLE_EXCLUDE]
    ctx = context_flags(f.set_index("match_id").loc[oof["match_id"]].reset_index())
    from ace.models.ensemble import SITUATIONS_BY_TOUR
    ens = StackingEnsemble(base, situations=SITUATIONS_BY_TOUR.get(tour, [])).fit(oof[base], ctx, oof["y"].to_numpy())
    cfg = {"models": list(models), "ensemble_base": base, "train_start": TRAIN_START[tour],
           "train_end": str(f["match_date"].max().date()), "n_train": int(len(train))}
    version = hashlib.sha1(json.dumps(cfg, sort_keys=True).encode()).hexdigest()[:10]
    d = artifact_dir() / "models" / tour
    d.mkdir(parents=True, exist_ok=True)
    path = d / f"bundle_{datetime.now(timezone.utc):%Y%m%dT%H%M%S}_{version}.joblib"
    bundle = {"tour": tour, "models": models, "ensemble": ens, "config": cfg,
              "data_as_of": cfg["train_end"]}
    joblib.dump(bundle, path, compress=3)
    metrics = {}
    if backtest_summary and tour in backtest_summary:
        lb = backtest_summary[tour]["leaderboard"]
        metrics = {"leaderboard": lb, "eval_years": backtest_summary[tour]["eval_years"],
                   "ensemble": next((r for r in lb if r["model"] == "ensemble"), None)}
    vid = register(tour, path, cfg, metrics, ens.weights(), f=f, oof=oof)
    return {"version_id": vid, "path": str(path)}


def register(tour: str, path: Path, cfg: dict, metrics: dict, weights: dict,
             f: pd.DataFrame | None = None, oof: pd.DataFrame | None = None) -> int:
    init_db()
    eng = get_engine()
    with eng.begin() as conn:
        champ = conn.execute(select(schema.model_versions).where(
            (schema.model_versions.c.tour == tour) & (schema.model_versions.c.status == "champion"))).mappings().first()
        new_ll = (metrics.get("ensemble") or {}).get("log_loss")
        promote = True
        reason = "no champion"
        gate = _gate(champ, f, oof) if (champ is not None and f is not None and oof is not None) else None
        if gate and "champion_ll" in gate:
            promote = gate["challenger_ll"] <= gate["champion_ll"] + PROMOTION_TOLERANCE
            reason = (f"same {gate['n']} matches since {gate['since']}: challenger log loss "
                      f"{gate['challenger_ll']:.4f} vs champion {gate['champion_ll']:.4f}")
            metrics = {**metrics, "promotion_gate": gate}
        elif champ is not None:
            old_ll = ((champ["metrics"] or {}).get("ensemble") or {}).get("log_loss")
            if new_ll is not None and old_ll is not None:
                promote = new_ll <= old_ll + PROMOTION_TOLERANCE
                reason = (f"walk-forward log loss {new_ll:.4f} vs champion {old_ll:.4f} (different windows; "
                          f"only {gate['n'] if gate else 0} matches since champion cut-off)")
            else:
                reason = "metrics unavailable; promoted (newer data)"
        vid = conn.execute(insert(schema.model_versions).values(
            name="ace-ensemble", tour=tour, status="champion" if promote else "challenger",
            config=jsonable(cfg), train_window=jsonable({"start": cfg["train_start"], "end": cfg["train_end"]}),
            metrics=jsonable({**metrics, "ensemble_weights": weights}), artifact_path=str(path),
            parent_id=champ["id"] if champ else None, notes=reason).returning(schema.model_versions.c.id)).scalar_one()
        if promote and champ is not None:
            conn.execute(update(schema.model_versions).where(schema.model_versions.c.id == champ["id"])
                         .values(status="retired"))
    log_event("registry", "registered", {"tour": tour, "version_id": vid, "promoted": promote, "reason": reason})
    log.info("registered %s model v%d (%s): %s", tour, vid, "champion" if promote else "challenger", reason)
    return vid


def rollback(tour: str) -> int | None:
    """Retire the current champion and re-promote its parent."""
    eng = get_engine()
    with eng.begin() as conn:
        champ = conn.execute(select(schema.model_versions).where(
            (schema.model_versions.c.tour == tour) & (schema.model_versions.c.status == "champion"))).mappings().first()
        if champ is None or champ["parent_id"] is None:
            return None
        conn.execute(update(schema.model_versions).where(schema.model_versions.c.id == champ["id"])
                     .values(status="rolled_back"))
        conn.execute(update(schema.model_versions).where(schema.model_versions.c.id == champ["parent_id"])
                     .values(status="champion"))
    log_event("registry", "rollback", {"tour": tour, "from": champ["id"], "to": champ["parent_id"]})
    return champ["parent_id"]


_CACHE: dict = {}


def load_champion(tour: str) -> tuple[int, dict]:
    eng = get_engine()
    with eng.connect() as conn:
        row = conn.execute(select(schema.model_versions).where(
            (schema.model_versions.c.tour == tour) & (schema.model_versions.c.status == "champion"))
            .order_by(schema.model_versions.c.id.desc())).mappings().first()
    if row is None:
        raise RuntimeError(f"no champion model for {tour}; run `ace train`")
    if _CACHE.get(tour, (None,))[0] != row["id"]:
        _CACHE[tour] = (row["id"], joblib.load(row["artifact_path"]))
    return _CACHE[tour]
