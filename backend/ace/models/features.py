"""Model matrix construction from engine snapshots (p1 / p2 layout).

All player features enter as p1 - p2 differences, so swapping the players negates them;
GBMs are trained on both orientations and predictions are symmetrised:
    P(p1) = ( f(x) + 1 - f(swap(x)) ) / 2
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from ace.models.markov import match_prob

DIFF_FEATURES = [
    "elo", "selo", "welo", "g_r", "sv_rel", "rt_rel", "sv_rel_s", "rt_rel_s", "ace_rate", "df_rate",
    "first_in", "first_won", "second_won", "bp_saved", "bp_conv", "tpw", "tb_rate", "dec_rate",
    "fav_poe", "dog_poe", "form10", "poe90", "poe365", "elo_delta90", "m7", "m14", "m30",
    "min3", "min7", "prev_min_same_event", "ret_recent", "age", "height", "lefty", "g_rd",
]
LOG_DIFF = ["days_since", "tour_main_n", "elo_n", "selo_n", "rank", "rank_points", "sv_pts"]

LEVEL_CODE = {"qual": 0, "challenger": 1, "team": 1.5, "tour": 2, "masters": 3, "finals": 3.5, "slam": 4}


def swap(df: pd.DataFrame) -> pd.DataFrame:
    """Return the same matches seen from the other player's side."""
    ren = {}
    for c in df.columns:
        if c.startswith("p1_"):
            ren[c] = "p2_" + c[3:]
        elif c.startswith("p2_"):
            ren[c] = "p1_" + c[3:]
    s = df.rename(columns=ren).copy()
    if "y" in s:
        s["y"] = 1 - s["y"]
    if "market_p1" in s:
        s["market_p1"] = 1 - s["market_p1"]
    if "markov_p1" in s:  # exact model: P(B beats A) = 1 - P(A beats B)
        s["markov_p1"] = 1 - s["markov_p1"]
    if "h2h_n" in s:
        s["h2h_a_wins"] = s["h2h_n"] - s["h2h_a_wins"]
        s["h2h_resid"] = -s["h2h_resid"]
        s["h2h_s_a_wins"] = s["h2h_s_n"] - s["h2h_s_a_wins"]
    for c in [c for c in s.columns if c.startswith("model_")]:
        s[c] = 1 - s[c]
    return s


def markov_probs(df: pd.DataFrame) -> np.ndarray:
    return match_prob(df["p1_serve_prob"].to_numpy(), df["p2_serve_prob"].to_numpy(),
                      df["best_of"].to_numpy())


def build_matrix(df: pd.DataFrame) -> pd.DataFrame:
    X = pd.DataFrame(index=df.index)
    for f in DIFF_FEATURES:
        X[f"d_{f}"] = df[f"p1_{f}"] - df[f"p2_{f}"]
    for f in LOG_DIFF:
        X[f"dl_{f}"] = np.log1p(df[f"p1_{f}"].clip(lower=0)) - np.log1p(df[f"p2_{f}"].clip(lower=0))
    X["d_blend"] = (df["p1_elo"] + df["p1_selo"]) / 2 - (df["p2_elo"] + df["p2_selo"]) / 2
    X["d_serve_prob"] = df["p1_serve_prob"] - df["p2_serve_prob"]
    if "markov_p1" in df:
        X["markov_logit"] = np.log(df["markov_p1"].clip(1e-4, 1 - 1e-4) / (1 - df["markov_p1"].clip(1e-4, 1 - 1e-4)))
    # data sufficiency (symmetric)
    X["min_elo_n"] = np.log1p(np.minimum(df["p1_elo_n"], df["p2_elo_n"]))
    X["min_stat_w"] = np.log1p(np.minimum(df["p1_stat_w"], df["p2_stat_w"]))
    X["sum_g_rd"] = df["p1_g_rd"] + df["p2_g_rd"]
    # head-to-head (antisymmetric)
    X["h2h_net"] = 2 * df["h2h_a_wins"] - df["h2h_n"]
    X["h2h_shrunk"] = (df["h2h_a_wins"] + 1) / (df["h2h_n"] + 2) - 0.5
    X["h2h_resid"] = df["h2h_resid"]
    X["h2h_s_net"] = 2 * df["h2h_s_a_wins"] - df["h2h_s_n"]
    # matchup / style interactions (antisymmetric by construction)
    X["serve_vs_return"] = (df["p1_sv_rel_s"] - df["p2_rt_rel_s"]) - (df["p2_sv_rel_s"] - df["p1_rt_rel_s"])
    X["big_serve_x_speed"] = (df["p1_ace_rate"] - df["p2_ace_rate"]) * df["speed_idx"] * 10
    X["lefty_vs_righty"] = df["p1_lefty"] * (1 - df["p2_lefty"]) - df["p2_lefty"] * (1 - df["p1_lefty"])
    X["height_x_grass"] = X["d_height"] * (df["surface"] == "Grass")
    # external factors: injury/availability history and travel (antisymmetric; zeros when unavailable)
    from ace.external.features import derive
    for k, v in derive(df).items():
        X[f"ext_{k}"] = v
    # context (symmetric)
    X["surf_clay"] = (df["surface"] == "Clay").astype(float)
    X["surf_grass"] = (df["surface"] == "Grass").astype(float)
    X["indoor"] = df["indoor"].astype(float)
    X["bo5"] = (df["best_of"] == 5).astype(float)
    X["level"] = df["level_group"].map(LEVEL_CODE).fillna(2.0)
    X["round_order"] = df["round_order"]
    X["speed_idx"] = df["speed_idx"]
    X["surf_spw"] = df["surf_spw"]
    return X.astype(float)


def context_flags(df: pd.DataFrame) -> pd.DataFrame:
    """Context descriptors used by the ensemble (symmetric)."""
    c = pd.DataFrame(index=df.index)
    c["clay"] = (df["surface"] == "Clay").astype(float)
    c["grass"] = (df["surface"] == "Grass").astype(float)
    c["bo5"] = (df["best_of"] == 5).astype(float)
    c["low_data"] = (np.minimum(df["p1_elo_n"], df["p2_elo_n"]) < 40).astype(float)
    c["slam_or_masters"] = df["level_group"].isin(["slam", "masters"]).astype(float)
    try:  # situation signals from the external features (zeros when the raw columns are absent)
        from ace.external.features import derive
        dv = derive(df)
        for k in ("injury_return", "returning", "jetlag"):
            c[f"sit_{k}"] = np.asarray(dv[k], float)

        def early(side, injury):  # first 3 match-days back from a >=120-day (or injury) layoff
            g = lambda n, d: pd.to_numeric(df.get(f"{side}_{n}", d), errors="coerce").fillna(d).to_numpy(float)
            back = g("days_played_since_return", 1e4) <= 3
            return (back & (g("layoff_after_retwo", 0) == 1)) if injury else (back & (g("layoff_days", 0) >= 120))
        c["sit_injury_early"] = early("p1", True).astype(float) - early("p2", True)
        c["sit_layoff_early"] = early("p1", False).astype(float) - early("p2", False)
    except Exception:
        for k in ("injury_return", "returning", "jetlag", "injury_early", "layoff_early"):
            c[f"sit_{k}"] = 0.0
    return c
