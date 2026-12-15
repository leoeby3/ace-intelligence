"""Walk-forward (expanding window, yearly refit) backtest of every model + the ensemble.

For test season Y:
  * features are point-in-time by construction (engine snapshots before each match)
  * fitted models are trained on seasons [train_start, Y-1] only
  * the stacking ensemble is trained on base models' *out-of-sample* predictions for
    seasons [first_test_year, Y-1] (so it starts two seasons after first_test_year)
Nothing from season Y (or later) is used to predict season Y.
"""
from __future__ import annotations

import json
import time

import numpy as np
import pandas as pd
from sqlalchemy import insert, select, text, update

from ace.backtest.metrics import metrics, slices
from ace.config import get_logger, settings
from ace.db import schema
from ace.db.session import copy_dataframe, get_engine, init_db, jsonable, log_event
from ace.features.dataset import artifact_dir, load_features
from ace.models.ensemble import StackingEnsemble
from ace.models.features import context_flags, markov_probs
from ace.models.library import MODEL_INFO, all_models

log = get_logger(__name__)

TRAIN_START = {"atp": 1995, "wta": 2011}
FIRST_TEST = {"atp": 2012, "wta": 2014}
ENSEMBLE_EXCLUDE = {"random"}


def prepare(tour: str) -> pd.DataFrame:
    f = load_features(tour)
    f = f[f["outcome_type"] != "wo"].copy()
    f["markov_p1"] = markov_probs(f)
    f = attach_external(f)
    return f.reset_index(drop=True)


def attach_external(f: pd.DataFrame) -> pd.DataFrame:
    """Join point-in-time injury/availability and travel columns (cached per build of the match table)."""
    from ace.external.features import attach, per_player
    path = artifact_dir() / "external_per_player.parquet"
    if not path.exists():
        per_player().to_parquet(path)
    return attach(f, pd.read_parquet(path))


def run_tour(tour: str, models_filter: list[str] | None = None, last_year: int | None = None) -> dict:
    f = prepare(tour)
    years = sorted(y for y in f["year"].unique() if y >= FIRST_TEST[tour])
    if last_year:
        years = [y for y in years if y <= last_year]
    models = [m for m in all_models() if not models_filter or m.name in models_filter]
    oof_parts = []
    importances: dict = {}
    timing: dict = {}
    for Y in years:
        train = f[(f["year"] >= TRAIN_START[tour]) & (f["year"] < Y)]
        test = f[f["year"] == Y]
        part = test[["match_id", "year", "y"]].copy()
        for m in models:
            t0 = time.time()
            if m.needs_fit:
                m.fit(train)
            part[m.name] = m.predict(test)
            timing[m.name] = timing.get(m.name, 0) + time.time() - t0
            if Y == years[-1]:
                imp = m.importance()
                if imp:
                    importances[m.name] = dict(list(imp.items())[:25])
        log.info("[%s] %d: %d test matches, trained on %d", tour, Y, len(test), len(train))
        oof_parts.append(part)
    oof = pd.concat(oof_parts, ignore_index=True)

    base = [m.name for m in models if m.name not in ENSEMBLE_EXCLUDE]
    ens_weights = stack(tour, oof, f, base)
    oof.to_parquet(artifact_dir() / f"oof_{tour}.parquet")
    return {"oof": oof, "importances": importances, "ensemble_weights": ens_weights,
            "timing_s": {k: round(v, 1) for k, v in timing.items()}, "years": years,
            "base_models": base}


def stack(tour: str, oof: pd.DataFrame, f: pd.DataFrame, base: list[str]) -> dict:
    """Ensemble walk-forward over the base models' OOF predictions (in place); returns the last weights."""
    from scipy.special import expit
    from ace.models.ensemble import SITUATIONS_BY_TOUR
    from ace.models.library import logit
    ctx_all = context_flags(f.set_index("match_id").loc[oof["match_id"]].reset_index())
    ctx_all.index = oof.index
    years = sorted(oof["year"].unique())
    oof["ensemble"] = np.nan
    ens_weights = {}
    for Y in years[2:]:
        tr = oof["year"] < Y
        te = oof["year"] == Y
        ens = StackingEnsemble(base, situations=SITUATIONS_BY_TOUR.get(tour, [])).fit(
            oof.loc[tr, base], ctx_all[tr], oof.loc[tr, "y"].to_numpy())
        oof.loc[te, "ensemble"] = ens.predict(oof.loc[te, base], ctx_all[te])
        ens_weights = ens.weights()
    # simple average of logits (for comparison: is stacking justified?)
    oof["simple_average"] = expit(np.mean([logit(oof[b]) for b in base], axis=0))
    return ens_weights


def restack(tour: str, run_id: int) -> dict:
    """Re-run only the ensemble stage of a stored backtest (e.g. after changing the meta-model)."""
    eng = get_engine()
    p = artifact_dir() / f"oof_{tour}.parquet"
    oof = pd.read_parquet(p)
    f = prepare(tour)
    base = [m for m in oof.columns if m not in ENSEMBLE_EXCLUDE and m not in ("match_id", "year", "y", "ensemble",
                                                                              "simple_average")]
    weights = stack(tour, oof, f, base)
    oof.to_parquet(p)
    with eng.begin() as conn:
        conn.execute(text("""DELETE FROM backtest_predictions WHERE run_id = :r AND model IN ('ensemble', 'simple_average')
                             AND match_id = ANY(:ids)"""), {"r": run_id, "ids": [int(i) for i in oof["match_id"]]})
        summary = dict(conn.execute(select(schema.backtest_runs.c.summary).where(
            schema.backtest_runs.c.id == run_id)).scalar_one() or {})
    long = oof.melt(id_vars=["match_id", "year", "y"], value_vars=["ensemble", "simple_average"], var_name="model",
                    value_name="prob_p1").dropna(subset=["prob_p1"])
    long["prob_winner"] = np.where(long["y"] == 1, long["prob_p1"], 1 - long["prob_p1"])
    long["run_id"] = run_id
    copy_dataframe(long[["run_id", "match_id", "model", "prob_winner"]], "backtest_predictions", eng)
    lb = leaderboard(tour, oof, f)
    old = summary.get(tour, {})
    lb.update({k: old[k] for k in ("importances", "timing_s", "base_models") if k in old})
    lb["ensemble_weights"] = weights
    summary[tour] = lb
    with eng.begin() as conn:
        conn.execute(update(schema.backtest_runs).where(schema.backtest_runs.c.id == run_id).values(
            summary=jsonable(summary)))
    with open(artifact_dir() / "backtest_summary.json", "w") as fh:
        json.dump(jsonable({k: v for k, v in summary.items() if k != "run_id"}), fh, indent=1)
    log_event("backtest", "restack", {"run_id": run_id, "tour": tour})
    return lb


def leaderboard(tour: str, oof: pd.DataFrame, feats: pd.DataFrame) -> dict:
    d = oof.merge(feats.drop(columns=["y", "year"]), on="match_id", how="left")
    eval_years = sorted(d.loc[d["ensemble"].notna(), "year"].unique())
    w = d[d["year"].isin(eval_years)]
    models = [c for c in oof.columns if c not in ("match_id", "year", "y")]
    board = []
    for m in models:
        mm = metrics(w["y"], w[m])
        mm["model"] = m
        mm.update(MODEL_INFO.get(m, {"kind": "ensemble" if m == "simple_average" else "?",
                                     "description": "Unweighted mean of base-model logits"}))
        board.append(mm)
    board.sort(key=lambda r: r["log_loss"])
    # market comparison on matches with closing odds
    mk = w.dropna(subset=["market_p1"])
    market_cmp = []
    if len(mk) > 100:
        for m in models + ["market_p1"]:
            mm = metrics(mk["y"], mk[m])
            mm["model"] = "market" if m == "market_p1" else m
            market_cmp.append(mm)
        market_cmp.sort(key=lambda r: r["log_loss"])
    detail = {m: slices(w, m) for m in ["ensemble", "elo_blend", "markov", "lightgbm", "logreg", "rank"]
              if m in w}
    yearly = []
    for y_, g in d.groupby("year"):
        row = {"year": int(y_)}
        for m in models:
            if g[m].notna().all():
                row[m] = metrics(g["y"], g[m])["log_loss"]
        yearly.append(row)
    return {"eval_years": [int(y) for y in eval_years], "n_matches": int(len(w)), "leaderboard": board,
            "market_comparison": market_cmp,
            "market_n": int(len(mk)), "slices": detail, "yearly_log_loss": yearly}


def run(tours: tuple[str, ...] | None = None, label: str = "walkforward", persist: bool = True,
        update_run_id: int | None = None) -> dict:
    """Walk-forward backtest. With update_run_id, re-run only the given tours inside an
    existing run: that run's predictions for those tours are replaced and its summary merged."""
    init_db()
    eng = get_engine()
    summary = {}
    if update_run_id is not None:
        run_id = update_run_id
        with eng.connect() as conn:
            prev = conn.execute(select(schema.backtest_runs.c.summary).where(
                schema.backtest_runs.c.id == run_id)).scalar_one()
        summary = dict(prev or {})
    else:
        with eng.begin() as conn:
            run_id = conn.execute(insert(schema.backtest_runs).values(
                label=label, status="running",
                config=jsonable({"train_start": TRAIN_START, "first_test": FIRST_TEST,
                                 "refit": "yearly expanding window"})
            ).returning(schema.backtest_runs.c.id)).scalar_one()
    for tour in tours or settings.tours:
        res = run_tour(tour)
        if persist and update_run_id is not None:
            with eng.begin() as conn:
                conn.execute(text("DELETE FROM backtest_predictions WHERE run_id = :r AND match_id = ANY(:ids)"),
                             {"r": run_id, "ids": [int(i) for i in res["oof"]["match_id"].unique()]})
        feats = prepare(tour)
        lb = leaderboard(tour, res["oof"], feats)
        lb.update({"importances": res["importances"], "ensemble_weights": res["ensemble_weights"],
                   "timing_s": res["timing_s"], "base_models": res["base_models"]})
        summary[tour] = lb
        if persist:
            long = res["oof"].melt(id_vars=["match_id", "year", "y"], var_name="model",
                                   value_name="prob_p1").dropna(subset=["prob_p1"])
            # store probability assigned to the actual winner
            long["prob_winner"] = np.where(long["y"] == 1, long["prob_p1"], 1 - long["prob_p1"])
            long["run_id"] = run_id
            copy_dataframe(long[["run_id", "match_id", "model", "prob_winner"]], "backtest_predictions", eng)
        best = lb["leaderboard"][0]
        log.info("[%s] best: %s log_loss=%.4f acc=%.4f", tour, best["model"], best["log_loss"], best["accuracy"])
    with eng.begin() as conn:
        conn.execute(update(schema.backtest_runs).where(schema.backtest_runs.c.id == run_id).values(
            status="ok", summary=jsonable(summary)))
    with open(artifact_dir() / "backtest_summary.json", "w") as fh:
        json.dump(jsonable(summary), fh, indent=1)
    log_event("backtest", "completed", {"run_id": run_id})
    summary["run_id"] = run_id
    return summary
