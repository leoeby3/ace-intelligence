"""Forecast evaluation metrics and slicing."""
from __future__ import annotations

import numpy as np
import pandas as pd
from sklearn.metrics import brier_score_loss, log_loss, roc_auc_score

EPS = 1e-4


def metrics(y, p) -> dict:
    y = np.asarray(y, dtype=float)
    p = np.clip(np.asarray(p, dtype=float), EPS, 1 - EPS)
    if len(y) == 0:
        return {"n": 0}
    out = {
        "n": int(len(y)),
        "accuracy": float(((p > 0.5) == (y == 1)).mean()),
        "log_loss": float(log_loss(y, p, labels=[0, 1])),
        "brier": float(brier_score_loss(y, p)),
        "auc": float(roc_auc_score(y, p)) if len(np.unique(y)) > 1 else None,
        "ece": float(ece(y, p)),
    }
    return out


def ece(y, p, bins: int = 10) -> float:
    """Expected calibration error on 'confidence in the picked side'."""
    conf = np.maximum(p, 1 - p)
    correct = ((p > 0.5) == (y == 1)).astype(float)
    edges = np.linspace(0.5, 1.0, bins + 1)
    idx = np.clip(np.digitize(conf, edges) - 1, 0, bins - 1)
    e = 0.0
    for b in range(bins):
        m = idx == b
        if m.any():
            e += m.mean() * abs(correct[m].mean() - conf[m].mean())
    return e


def calibration_curve(y, p, bins: int = 10) -> list[dict]:
    y = np.asarray(y, dtype=float)
    p = np.asarray(p, dtype=float)
    edges = np.linspace(0, 1, bins + 1)
    idx = np.clip(np.digitize(p, edges) - 1, 0, bins - 1)
    out = []
    for b in range(bins):
        m = idx == b
        if m.sum() >= 1:
            k = int(m.sum())
            obs = float(y[m].mean())
            se = float(np.sqrt(max(obs * (1 - obs), 1e-6) / k))
            out.append({"bin": b, "lo": float(edges[b]), "hi": float(edges[b + 1]), "n": k,
                        "predicted": float(p[m].mean()), "observed": obs,
                        "ci_lo": max(0.0, obs - 1.96 * se), "ci_hi": min(1.0, obs + 1.96 * se)})
    return out


def rank_bucket(df: pd.DataFrame) -> pd.Series:
    r1 = df["p1_rank"].fillna(2000)
    r2 = df["p2_rank"].fillna(2000)
    best = np.minimum(r1, r2)
    ratio = np.maximum(r1, r2) / np.maximum(best, 1)
    return pd.cut(ratio, [0, 1.5, 3, 6, np.inf], labels=["<1.5x", "1.5-3x", "3-6x", ">6x"]).astype(str)


def slices(df: pd.DataFrame, pcol: str) -> dict:
    """Metric breakdowns. df needs y, pcol, surface, level_group, year, best_of, p1_rank, p2_rank."""
    out = {}
    d = df.dropna(subset=[pcol])

    def by(key, series):
        res = []
        for k, g in d.groupby(series):
            mm = metrics(g["y"], g[pcol])
            mm["key"] = str(k)
            res.append(mm)
        out[key] = res

    by("surface", d["surface"])
    by("level", d["level_group"])
    by("season", d["year"])
    by("best_of", d["best_of"])
    by("rank_gap", rank_bucket(d))
    conf = np.maximum(d[pcol], 1 - d[pcol])
    by("confidence", pd.cut(conf, [0.5, 0.6, 0.7, 0.8, 0.9, 1.0001], include_lowest=True,
                            labels=["50-60%", "60-70%", "70-80%", "80-90%", "90%+"]).astype(str))
    # favourites vs underdogs by official ranking
    r1, r2 = d["p1_rank"].fillna(2000), d["p2_rank"].fillna(2000)
    picks_p1 = d[pcol] > 0.5
    picked_higher_ranked = np.where(picks_p1, r1 < r2, r2 < r1)
    correct = (picks_p1 == (d["y"] == 1))
    out["picks"] = {
        "favourite_picks": {"n": int(picked_higher_ranked.sum()),
                            "accuracy": float(correct[picked_higher_ranked].mean()) if picked_higher_ranked.any() else None},
        "underdog_picks": {"n": int((~picked_higher_ranked).sum()),
                           "accuracy": float(correct[~picked_higher_ranked].mean()) if (~picked_higher_ranked).any() else None},
    }
    # upsets: matches the ranking favourite lost — how much probability did we give the winner?
    upset = np.where(d["y"] == 1, r1 > r2, r2 > r1)
    pw = np.where(d["y"] == 1, d[pcol], 1 - d[pcol])
    out["upsets"] = {"n": int(upset.sum()), "mean_prob_on_winner": float(pw[upset].mean()) if upset.any() else None}
    out["calibration"] = calibration_curve(d["y"], d[pcol])
    return out
