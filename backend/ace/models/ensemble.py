"""Context-aware stacking ensemble.

Meta-features: logit(p_m) for each base model m, plus logit(p_m) * context_k for
context flags (clay, grass, best-of-5, low-data, slam/masters). An L2 logistic
regression without intercept learns how much to trust each model *in each context*
(the effective weight of model m in context c is w_m + sum_k w_mk * c_k).

Trained only on out-of-sample (walk-forward) base predictions from earlier seasons,
so the ensemble never sees a season's outcomes before predicting it.
Symmetry: augmentation with negated logits / flipped labels, no intercept.
"""
from __future__ import annotations

import numpy as np
import pandas as pd
from sklearn.linear_model import LogisticRegression

from ace.models.library import logit

CONTEXTS = ["clay", "grass", "bo5", "low_data", "slam_or_masters"]
# Situation offsets: antisymmetric signals the base models under-react to (found by the weakness scan).
# They enter the meta-model as additive logit terms, learned walk-forward from prior seasons only.
SITUATIONS = ["sit_injury_early", "sit_layoff_early"]
# Per tour, on walk-forward evidence (DECISIONS E10): ATP gains significantly; WTA is neutral, so it stays off.
SITUATIONS_BY_TOUR = {"atp": SITUATIONS, "wta": []}


class StackingEnsemble:
    def __init__(self, base_models: list[str], C: float = 0.3, situations: list[str] | None = None):
        self.base = base_models
        self.C = C
        self.situations = SITUATIONS if situations is None else situations

    def _meta(self, P: pd.DataFrame, ctx: pd.DataFrame, flip: bool = False) -> np.ndarray:
        L = np.column_stack([logit(P[m]) for m in self.base])
        if flip:
            L = -L
        cols = [L]
        for k in CONTEXTS:
            cols.append(L * ctx[k].to_numpy()[:, None])
        for k in getattr(self, "situations", []):  # bundles saved before situations existed have none
            v = ctx[k].to_numpy(float)[:, None] if k in ctx else np.zeros((len(L), 1))
            cols.append(-v if flip else v)
        return np.hstack(cols)

    def fit(self, P: pd.DataFrame, ctx: pd.DataFrame, y: np.ndarray) -> "StackingEnsemble":
        X = np.vstack([self._meta(P, ctx), self._meta(P, ctx, flip=True)])
        yy = np.concatenate([y, 1 - y])
        self.lr = LogisticRegression(alpha=1 / self.C, fit_intercept=False, max_iter=5000).fit(X, yy)
        return self

    def predict(self, P: pd.DataFrame, ctx: pd.DataFrame) -> np.ndarray:
        a = self.lr.predict_proba(self._meta(P, ctx))[:, 1]
        b = self.lr.predict_proba(self._meta(P, ctx, flip=True))[:, 1]
        return (a + 1 - b) / 2

    def weights(self) -> dict:
        """Effective per-model weights in each context (for the Model Lab)."""
        w = self.lr.coef_[0]
        nb = len(self.base)
        base_w = w[:nb]
        out = {"base": dict(zip(self.base, np.round(base_w, 4).tolist()))}
        for i, k in enumerate(CONTEXTS):
            wk = w[nb * (i + 1): nb * (i + 2)]
            out[k] = dict(zip(self.base, np.round(base_w + wk, 4).tolist()))
        return out


def model_agreement(P: pd.DataFrame, models: list[str]) -> np.ndarray:
    """Fraction of base models agreeing with the majority side (0.5..1)."""
    picks = np.column_stack([(P[m] > 0.5).astype(float) for m in models])
    frac = picks.mean(axis=1)
    return np.maximum(frac, 1 - frac)
