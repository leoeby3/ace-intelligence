"""Turn model internals into an honest, data-backed explanation of a prediction."""
from __future__ import annotations

import numpy as np
import pandas as pd

GROUPS = {
    "Overall rating": ["d_elo", "d_welo", "d_g_r", "d_blend"],
    "Surface strength": ["d_selo", "dl_selo_n", "surf_clay", "surf_grass"],
    "Serve": ["d_sv_rel", "d_sv_rel_s", "d_ace_rate", "d_df_rate", "d_first_in", "d_first_won",
              "d_second_won", "d_bp_saved", "d_serve_prob"],
    "Return": ["d_rt_rel", "d_rt_rel_s", "d_bp_conv"],
    "Recent form": ["d_form10", "d_poe90", "d_poe365", "d_elo_delta90", "d_tpw"],
    "Fatigue & schedule": ["d_m7", "d_m14", "d_m30", "d_min3", "d_min7", "d_prev_min_same_event",
                           "dl_days_since", "d_ret_recent"],
    "Head-to-head": ["h2h_net", "h2h_shrunk", "h2h_resid", "h2h_s_net"],
    "Pressure & clutch": ["d_tb_rate", "d_dec_rate", "d_fav_poe", "d_dog_poe"],
    "Experience & ranking": ["dl_tour_main_n", "dl_elo_n", "dl_rank", "dl_rank_points", "d_g_rd", "dl_sv_pts"],
    "Physical": ["d_age", "d_height", "height_x_grass", "d_lefty", "lefty_vs_righty"],
    "Matchup & style": ["serve_vs_return", "big_serve_x_speed", "markov_logit"],
}


def group_contributions(contrib: pd.Series) -> list[dict]:
    used = set()
    out = []
    for g, cols in GROUPS.items():
        cs = [c for c in cols if c in contrib.index]
        used.update(cs)
        out.append({"group": g, "log_odds": float(contrib[cs].sum())})
    rest = [c for c in contrib.index if c not in used]
    out.append({"group": "Context (round, level, conditions)", "log_odds": float(contrib[rest].sum())})
    out.sort(key=lambda d: -abs(d["log_odds"]))
    return out


STYLE_RULES = [
    ("Serve-dominant all-courter", lambda s, r: s >= 0.65 and r >= 0.65),
    ("Big server", lambda s, r: s >= 0.75 and r < 0.5),
    ("Elite returner / counter-puncher", lambda s, r: r >= 0.75 and s < 0.5),
    ("Serve-first", lambda s, r: s >= 0.6),
    ("Return-first baseliner", lambda s, r: r >= 0.6),
    ("Balanced baseliner", lambda s, r: True),
]


def style_profile(sv_pct: float, rt_pct: float, ace_pct: float, n_stats: float) -> dict:
    if n_stats < 8:
        return {"label": "Insufficient match-stat data", "serve_pct": sv_pct, "return_pct": rt_pct,
                "ace_pct": ace_pct, "reliable": False}
    for label, rule in STYLE_RULES:
        if rule(sv_pct, rt_pct):
            return {"label": label, "serve_pct": sv_pct, "return_pct": rt_pct, "ace_pct": ace_pct,
                    "reliable": n_stats >= 20}
    return {}


def percentile(ref: np.ndarray, v: float) -> float:
    if v != v or len(ref) == 0:
        return float("nan")
    return float((ref < v).mean())


def confidence(p: float, agreement: float, min_n: int, bayes_sd: float, inferred: bool,
               spread: float, off_tour: bool = False,
               external_flags: list[str] | None = None) -> tuple[str, list[str], float]:
    """Return label, reasons and an uncertainty score in [0,1] (higher = less certain)."""
    reasons = []
    edge = abs(p - 0.5)
    unc = 0.0
    if min_n < 15:
        reasons.append(f"very limited history for one player ({min_n} rated matches)")
        unc += 0.35
    elif min_n < 40:
        reasons.append(f"limited history for one player ({min_n} rated matches)")
        unc += 0.15
    if agreement < 0.7:
        reasons.append(f"models disagree on the winner ({agreement:.0%} agreement)")
        unc += 0.25
    if spread > 0.45:
        reasons.append("wide spread between model probabilities")
        unc += 0.15
    if bayes_sd > 0.25:
        reasons.append("high posterior uncertainty in the Bayesian model")
        unc += 0.1
    if inferred:
        reasons.append("tournament surface inferred from the calendar (not matched to history)")
        unc += 0.15
    if off_tour:
        reasons.append("lower-tier event: the models are trained and validated on tour-level matches only")
        unc += 0.2
    for fl in dict.fromkeys(external_flags or []):  # e.g. a fresh injury/withdrawal report
        reasons.append(fl + " (not yet reflected in the probability)")
        unc += 0.2
    unc = min(1.0, unc)
    if edge < 0.08:
        reasons.append("near coin-flip probability")
    if edge >= 0.2 and unc <= 0.15 and agreement >= 0.85:
        label = "high"
    elif edge < 0.08 or unc >= 0.35:
        label = "low"
    else:
        label = "medium"
    return label, reasons, unc
