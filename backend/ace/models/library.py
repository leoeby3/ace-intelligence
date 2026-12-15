"""Base prediction models. Every model maps a feature frame (p1/p2 layout) to P(p1 wins).

Rating models need no fitting (they are online systems run by the feature engine);
statistical / ML models are re-fit in each walk-forward step on past seasons only.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field

import numpy as np
import pandas as pd
from scipy.special import expit
from sklearn.ensemble import RandomForestClassifier
from sklearn.impute import SimpleImputer
from sklearn.linear_model import LogisticRegression
from sklearn.neural_network import MLPClassifier
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

from ace.features.engine import glicko_prob
from ace.models.features import build_matrix, swap

EPS = 1e-4


def clip(p):
    return np.clip(np.asarray(p, dtype=float), EPS, 1 - EPS)


def logit(p):
    p = clip(p)
    return np.log(p / (1 - p))


class Model:
    name: str = "model"
    kind: str = "rating"         # rating / statistical / ml / baseline
    description: str = ""
    needs_fit: bool = False

    def fit(self, df: pd.DataFrame) -> "Model":
        return self

    def predict(self, df: pd.DataFrame) -> np.ndarray:
        raise NotImplementedError

    def importance(self) -> dict | None:
        return None


# ---------------------------------------------------------------- baselines
class RandomBaseline(Model):
    name, kind = "random", "baseline"
    description = "Coin flip: P = 0.5 for every match"

    def predict(self, df):
        return np.full(len(df), 0.5)


class RankModel(Model):
    name, kind, needs_fit = "rank", "baseline", True
    description = "Logistic regression on log ATP/WTA ranking ratio (official ranking baseline)"

    def fit(self, df):
        x = self._x(df)
        both = np.concatenate([x, -x])
        y = np.concatenate([df["y"].to_numpy(), 1 - df["y"].to_numpy()])
        self.lr = LogisticRegression(fit_intercept=False, alpha=0.1).fit(both.reshape(-1, 1), y)
        return self

    @staticmethod
    def _x(df):
        r1 = df["p1_rank"].fillna(1500).clip(lower=1)
        r2 = df["p2_rank"].fillna(1500).clip(lower=1)
        return (np.log(r2) - np.log(r1)).to_numpy()

    def predict(self, df):
        return self.lr.predict_proba(self._x(df).reshape(-1, 1))[:, 1]


# ---------------------------------------------------------------- ratings
def _elo(d):
    return 1.0 / (1.0 + 10 ** (-d / 400.0))


class EloModel(Model):
    name = "elo"
    description = "Standard Elo, K = 250/(n+5)^0.4 (FiveThirtyEight style), all levels"

    def predict(self, df):
        return _elo(df["p1_elo"] - df["p2_elo"]).to_numpy()


class SurfaceEloModel(Model):
    name = "surface_elo"
    description = "Surface-only Elo (Hard / Clay / Grass ratings)"

    def predict(self, df):
        return _elo(df["p1_selo"] - df["p2_selo"]).to_numpy()


class BlendEloModel(Model):
    name = "elo_blend"
    description = "Mean of overall and surface Elo ratings (Sackmann-style surface blend)"

    def predict(self, df):
        return _elo((df["p1_elo"] + df["p1_selo"]) / 2 - (df["p2_elo"] + df["p2_selo"]) / 2).to_numpy()


class WEloModel(Model):
    name = "welo"
    description = "Weighted Elo: updates scaled by game share (Angelini et al. 2022)"

    def predict(self, df):
        return _elo(df["p1_welo"] - df["p2_welo"]).to_numpy()


class GlickoModel(Model):
    name = "glicko"
    description = "Glicko-1 Bayesian rating with time-inflating rating deviation"

    def predict(self, df):
        return np.array([glicko_prob(a, b, c, d) for a, b, c, d in
                         zip(df["p1_g_r"], df["p1_g_rd"], df["p2_g_r"], df["p2_g_rd"])])


class MarkovModel(Model):
    name, kind = "markov", "statistical"
    description = ("Point-level hierarchical Markov model from opponent-adjusted serve/return "
                   "point ratings + tournament speed index")

    def predict(self, df):
        return df["markov_p1"].to_numpy()


# ---------------------------------------------------------------- ML
@dataclass
class _Sym:
    """Fit on both orientations; symmetrised prediction."""
    features: list[str] | None = None
    cols: list[str] = field(default_factory=list)


class MLModel(Model):
    kind, needs_fit = "ml", True

    def make(self):
        raise NotImplementedError

    MIN_ACTIVE_SHARE = 0.01

    def _X(self, df):
        X = build_matrix(df)
        if not hasattr(self, "cols"):
            self.cols = list(X.columns)
        X = X[self.cols]
        inactive = getattr(self, "inactive", [])
        if inactive:
            X = X.copy()
            X[inactive] = 0.0
        return X

    def _set_inactive(self, df) -> None:
        """Neutralise features that are (almost) never populated in the training data.

        Guards against data-coverage shifts: e.g. WTA match durations exist only from 2016, so
        a model trained on 2011-2015 would otherwise extrapolate a near-constant column.
        """
        self.inactive = []
        X = self._X(df)
        share = (X.fillna(0) != 0).mean()
        self.inactive = [c for c in self.cols if share[c] < self.MIN_ACTIVE_SHARE]

    def fit(self, df):
        self._set_inactive(df)
        sw = swap(df)
        X = pd.concat([self._X(df), self._X(sw)], ignore_index=True)
        y = np.concatenate([df["y"].to_numpy(), sw["y"].to_numpy()])
        self.est = self.make()
        self.est.fit(X, y)
        return self

    def _raw(self, X):
        return self.est.predict_proba(X)[:, 1]

    def predict(self, df):
        a = self._raw(self._X(df))
        b = self._raw(self._X(swap(df)))
        return (a + 1 - b) / 2


class LogisticModel(MLModel):
    name = "logreg"
    description = "L2 logistic regression on ~60 engineered difference features"

    def make(self):
        return make_pipeline(SimpleImputer(strategy="median"), StandardScaler(),
                             LogisticRegression(alpha=20.0, max_iter=2000))

    def importance(self):
        lr = self.est[-1]
        return dict(sorted(zip(self.cols, np.abs(lr.coef_[0]).round(4).tolist()), key=lambda t: -t[1]))


class BayesianLogisticModel(MLModel):
    """Gaussian-prior logistic regression with a Laplace posterior.

    Predictive probability integrates over posterior uncertainty (MacKay probit
    approximation); the posterior logit s.d. is reported as epistemic uncertainty.
    """
    name = "bayes_lr"
    description = "Bayesian logistic regression (Gaussian prior, Laplace posterior, predictive uncertainty)"
    prior_var = 0.05

    def fit(self, df):
        self._set_inactive(df)
        sw = swap(df)
        X = pd.concat([self._X(df), self._X(sw)], ignore_index=True)
        y = np.concatenate([df["y"].to_numpy(), sw["y"].to_numpy()])
        self.prep = make_pipeline(SimpleImputer(strategy="median"), StandardScaler()).fit(X)
        Z = self.prep.transform(X)
        lr = LogisticRegression(alpha=1 / self.prior_var, fit_intercept=False, max_iter=3000).fit(Z, y)
        self.w = lr.coef_[0]
        p = expit(Z @ self.w)
        H = (Z * (p * (1 - p))[:, None]).T @ Z + np.eye(Z.shape[1]) / self.prior_var
        self.cov = np.linalg.inv(H)
        return self

    def _mu_s(self, df):
        Z = self.prep.transform(self._X(df))
        mu = Z @ self.w
        s2 = np.einsum("ij,jk,ik->i", Z, self.cov, Z)
        return mu, np.sqrt(s2)

    def _predictive(self, df):
        mu, s = self._mu_s(df)
        return expit(mu / np.sqrt(1 + math.pi * s * s / 8))

    def predict(self, df):
        # symmetrised like every other ML model: P(A beats B) = 1 - P(B beats A) exactly
        return (self._predictive(df) + 1 - self._predictive(swap(df))) / 2

    def uncertainty(self, df):
        return self._mu_s(df)[1]

    def importance(self):
        return dict(sorted(zip(self.cols, np.abs(self.w).round(4).tolist()), key=lambda t: -t[1]))


class LGBMModel(MLModel):
    name = "lightgbm"
    description = "LightGBM gradient-boosted trees (symmetrised)"

    def make(self):
        import lightgbm as lgb
        return lgb.LGBMClassifier(n_estimators=400, learning_rate=0.03, num_leaves=31,
                                  min_child_samples=200, subsample=0.8, subsample_freq=1,
                                  colsample_bytree=0.7, reg_lambda=2.0, verbose=-1, n_jobs=8)

    def importance(self):
        b = self.est.booster_
        g = b.feature_importance("gain")
        g = g / g.sum()
        return dict(sorted(zip(self.cols, np.round(g, 4).tolist()), key=lambda t: -t[1]))

    def contributions(self, df) -> pd.DataFrame:
        """Per-feature contributions (SHAP values, log-odds) for explanations."""
        X = self._X(df)
        c = self.est.booster_.predict(X, pred_contrib=True)
        return pd.DataFrame(c[:, :-1], columns=self.cols, index=df.index)


class XGBModel(MLModel):
    name = "xgboost"
    description = "XGBoost histogram trees (symmetrised)"

    def make(self):
        import xgboost as xgb
        return xgb.XGBClassifier(n_estimators=400, learning_rate=0.03, max_depth=4, subsample=0.8,
                                 colsample_bytree=0.7, min_child_weight=20, reg_lambda=2.0,
                                 tree_method="hist", n_jobs=8, eval_metric="logloss")


class CatBoostModel(MLModel):
    name = "catboost"
    description = "CatBoost ordered boosting (symmetrised)"

    def make(self):
        from catboost import CatBoostClassifier
        return CatBoostClassifier(iterations=400, depth=6, learning_rate=0.05, l2_leaf_reg=5,
                                  verbose=0, thread_count=8, random_seed=7, allow_writing_files=False)


class RandomForestModel(MLModel):
    name = "random_forest"
    description = "Random forest (300 trees, min leaf 50)"

    def make(self):
        return make_pipeline(SimpleImputer(strategy="median"),
                             RandomForestClassifier(n_estimators=300, min_samples_leaf=50, max_features=0.3,
                                                    n_jobs=12, random_state=7))


class MLPModel(MLModel):
    name = "neural_net"
    description = "Feed-forward neural network (64-32, early stopping)"

    def make(self):
        return make_pipeline(SimpleImputer(strategy="median"), StandardScaler(),
                             MLPClassifier(hidden_layer_sizes=(64, 32), alpha=1e-2, early_stopping=True,
                                           max_iter=200, random_state=7, learning_rate_init=1e-3))


def all_models() -> list[Model]:
    return [RandomBaseline(), RankModel(), EloModel(), SurfaceEloModel(), BlendEloModel(), WEloModel(),
            GlickoModel(), MarkovModel(), LogisticModel(), BayesianLogisticModel(), LGBMModel(),
            XGBModel(), CatBoostModel(), RandomForestModel(), MLPModel()]


MODEL_INFO = {m.name: {"kind": m.kind, "description": m.description} for m in all_models()}
MODEL_INFO["ensemble"] = {"kind": "ensemble", "description":
                          "Context-aware stacking: L2 logistic meta-model on base-model logits with "
                          "surface / format / data-sufficiency interactions, trained only on earlier "
                          "seasons' out-of-sample predictions"}
MODEL_INFO["market"] = {"kind": "reference", "description":
                        "Bookmaker closing consensus, de-vigged (only 2025+; reference, not a model)"}
