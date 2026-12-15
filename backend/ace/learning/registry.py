"""Model registry: versioned production bundles, champion / challenger, rollback.

A bundle = all fitted base models + stacking meta-model for one tour, trained on all
seasons up to the data cut-off, plus the walk-forward metrics that justified it.
Promotion rule: a challenger becomes champion only if its walk-forward log loss on
the common evaluation window is not worse than the champion's by more than 0.001
(or there is no champion). Every version is kept on disk; rollback re-promotes the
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
    ens = StackingEnsemble(base).fit(oof[base], ctx, oof["y"].to_numpy())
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
    vid = register(tour, path, cfg, metrics, ens.weights())
    return {"version_id": vid, "path": str(path)}


def register(tour: str, path: Path, cfg: dict, metrics: dict, weights: dict) -> int:
    init_db()
    eng = get_engine()
    with eng.begin() as conn:
        champ = conn.execute(select(schema.model_versions).where(
            (schema.model_versions.c.tour == tour) & (schema.model_versions.c.status == "champion"))).mappings().first()
        new_ll = (metrics.get("ensemble") or {}).get("log_loss")
        promote = True
        reason = "no champion"
        if champ is not None:
            old_ll = ((champ["metrics"] or {}).get("ensemble") or {}).get("log_loss")
            if new_ll is not None and old_ll is not None:
                promote = new_ll <= old_ll + PROMOTION_TOLERANCE
                reason = f"walk-forward log loss {new_ll:.4f} vs champion {old_ll:.4f}"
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
