"""Research studies. Each study tests a hypothesis on point-in-time data and returns a
structured finding. Effects are measured out-of-sample (walk-forward) where the
question is about predictive value; associations are labelled as such — none of
these analyses establishes causation.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass, field

import numpy as np
import pandas as pd
from scipy import stats as st
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import roc_auc_score

from ace.backtest.metrics import ece, metrics
from ace.config import get_logger
from ace.features.dataset import artifact_dir, load_features
from ace.models.features import build_matrix
from ace.models.library import logit

log = get_logger(__name__)

EPS = 1e-4


@dataclass
class Finding:
    study: str
    question: str
    hypothesis: str
    method: str
    result: dict
    conclusion: str
    significant: bool | None
    recommendation: str
    limitations: str
    tour: str | None = None
    tags: list[str] = field(default_factory=list)

    def dict(self):
        return asdict(self)


# ------------------------------------------------------------------ helpers
_CACHE: dict = {}


def data(tour: str) -> pd.DataFrame:
    """Features + walk-forward OOF predictions, evaluation seasons only."""
    if tour not in _CACHE:
        f = load_features(tour)
        f = f[f["outcome_type"] != "wo"]
        o = pd.read_parquet(artifact_dir() / f"oof_{tour}.parquet")
        d = o.merge(f.drop(columns=["y", "year"]), on="match_id", how="left")
        X = build_matrix(d)
        for c in X.columns:
            d["x_" + c] = X[c]
        _CACHE[tour] = d
    return _CACHE[tour]


def all_features(tour: str) -> pd.DataFrame:
    key = ("all", tour)
    if key not in _CACHE:
        f = load_features(tour)
        f = f[f["outcome_type"] != "wo"].reset_index(drop=True)
        X = build_matrix(f)
        for c in X.columns:
            f["x_" + c] = X[c]
        _CACHE[key] = f
    return _CACHE[key]


def ll_vec(y, p):
    p = np.clip(np.asarray(p, float), EPS, 1 - EPS)
    y = np.asarray(y, float)
    return -(y * np.log(p) + (1 - y) * np.log(1 - p))


def paired_bootstrap(y, pa, pb, n=1000, seed=0) -> dict:
    """Log-loss improvement of B over A with bootstrap CI (positive = B better)."""
    rng = np.random.default_rng(seed)
    diff = ll_vec(y, pa) - ll_vec(y, pb)
    idx = rng.integers(0, len(diff), (n, len(diff)))
    boots = diff[idx].mean(axis=1)
    lo, hi = np.percentile(boots, [2.5, 97.5])
    return {"improvement": float(diff.mean()), "ci95": [float(lo), float(hi)],
            "p_value_one_sided": float((boots <= 0).mean()), "n": int(len(diff))}


def walk_forward_lr(df: pd.DataFrame, feats: list[str], years: list[int], C: float = 1.0) -> np.ndarray:
    """Yearly-refit logistic regression on given (antisymmetric) columns, no intercept."""
    pred = np.full(len(df), np.nan)
    for Y in years:
        tr = (df["year"] < Y) & (df["year"] >= Y - 12)
        te = df["year"] == Y
        if te.sum() == 0 or tr.sum() < 500:
            continue
        X = df.loc[tr, feats].fillna(0).to_numpy()
        # drop columns that are (almost) never populated in the training window: a data-coverage
        # change (e.g. WTA match durations only exist from 2016) would otherwise be extrapolated
        keep = (X != 0).mean(axis=0) >= 0.05
        keep[0] = True
        X = X * keep
        # scale (no centring: features are antisymmetric differences, so the sign must be preserved)
        sd = np.sqrt((X ** 2).mean(axis=0))
        sd[sd == 0] = 1.0
        X = X / sd
        y = df.loc[tr, "y"].to_numpy()
        lr = LogisticRegression(alpha=1 / C, fit_intercept=False, max_iter=2000).fit(np.vstack([X, -X]), np.concatenate([y, 1 - y]))
        Xt = df.loc[te, feats].fillna(0).to_numpy() * keep
        pred[te.to_numpy()] = lr.predict_proba(Xt / sd)[:, 1]
    return pred


def increment_study(tour: str, base: list[str], extra: list[str], start: int) -> dict:
    f = all_features(tour)
    f = f.copy()
    f["x_elo_logit"] = (f["x_d_blend"] / 400) * np.log(10)
    years = [y for y in sorted(f["year"].unique()) if y >= start]
    pa = walk_forward_lr(f, base, years)
    pb = walk_forward_lr(f, base + extra, years)
    m = ~np.isnan(pa) & ~np.isnan(pb)
    y = f["y"].to_numpy()[m]
    res = paired_bootstrap(y, pa[m], pb[m])
    res["base_log_loss"] = float(ll_vec(y, pa[m]).mean())
    res["with_feature_log_loss"] = float(ll_vec(y, pb[m]).mean())
    res["base_accuracy"] = float(((pa[m] > 0.5) == (y == 1)).mean())
    res["with_feature_accuracy"] = float(((pb[m] > 0.5) == (y == 1)).mean())
    res["years"] = [int(years[0]), int(years[-1])]
    return res


START = {"atp": 2012, "wta": 2014}


def _ll_change(res: dict) -> str:
    """Plain-language log-loss change (res['improvement'] > 0 means the extra features help)."""
    imp, lo, hi = res["improvement"], res["ci95"][0], res["ci95"][1]
    verb = "reduces" if imp >= 0 else "increases"
    return (f"{verb} out-of-sample log loss by {abs(imp):.5f} (95% CI for the reduction {lo:+.5f} to {hi:+.5f}; "
            f"n={res['n']:,})")


def _verdict(res: dict, thresh: float = 0.0005) -> tuple[bool, str]:
    sig = res["ci95"][0] > 0
    if res["ci95"][0] >= thresh:  # even the conservative end of the CI clears the threshold
        return True, "material"
    if sig:
        return True, "statistically detectable but tiny"
    return False, "not detectable"


# ------------------------------------------------------------------ studies
def study_h2h(tour: str) -> Finding:
    res = increment_study(tour, ["x_elo_logit"], ["x_h2h_net", "x_h2h_resid", "x_h2h_shrunk"], START[tour])
    sig, size = _verdict(res)
    f = all_features(tour)
    has = f[f["h2h_n"] >= 3]
    raw_acc = float(((has["h2h_a_wins"] * 2 > has["h2h_n"]) == (has["y"] == 1))[has["h2h_a_wins"] * 2 != has["h2h_n"]].mean())
    elo_acc = float(((has["x_d_blend"] > 0) == (has["y"] == 1)).mean())
    res.update({"pairs_with_3plus_meetings": int(len(has)), "h2h_leader_accuracy": raw_acc,
                "elo_accuracy_same_matches": elo_acc})
    return Finding(
        "h2h_value", "How predictive is head-to-head history beyond player ratings?",
        "Adding head-to-head features to a surface-blended Elo model improves out-of-sample log loss.",
        "Walk-forward yearly-refit logistic regression; Elo-only vs Elo + H2H (net wins, wins vs rating "
        "expectation, shrunk H2H rate); paired bootstrap of per-match log-loss differences.",
        res, f"Adding head-to-head {_ll_change(res)}: {size}. In matches with ≥3 prior meetings, simply backing the H2H leader was right {raw_acc:.1%} of the "
             f"time vs {elo_acc:.1%} for the Elo favourite.",
        sig, "Keep H2H as a weak, shrunk feature (already in ML models); do not weight raw H2H records."
        if not sig or size != "material" else "H2H carries independent signal; keep the H2H features in production.",
        "H2H is confounded with ratings at the time of the meeting; small samples per pair.", tour, ["h2h"])


def study_form(tour: str) -> Finding:
    res = increment_study(tour, ["x_elo_logit"], ["x_d_poe90", "x_d_form10", "x_d_elo_delta90", "x_d_poe365"], START[tour])
    sig, size = _verdict(res)
    return Finding(
        "form_value", "How much does recent form matter once ratings are known?",
        "Recent results relative to expectation (90-day and 365-day), last-10 win rate and 90-day Elo change "
        "improve predictions beyond current Elo.",
        "Walk-forward logistic regression, Elo-only vs Elo + form features; paired bootstrap.",
        res, f"Adding form {_ll_change(res)}: {size}. "
             "Elo already updates on every result, so most 'form' is priced into the rating.",
        sig, "Keep form features; they are included in the ML models." if sig else
        "Form adds nothing measurable beyond Elo; keep only as descriptive context.",
        "Form windows are fixed (90/365 days); injuries partially masquerade as poor form.", tour, ["form"])


def study_fatigue(tour: str) -> Finding:
    res = increment_study(tour, ["x_elo_logit"], ["x_d_m7", "x_d_min3", "x_d_min7", "x_d_prev_min_same_event",
                                                   "x_dl_days_since", "x_d_ret_recent"], START[tour])
    sig, size = _verdict(res)
    f = all_features(tour)
    long_prev = f[(f["p1_prev_min_same_event"] >= 180) & (f["p2_prev_min_same_event"] < 120)]
    pe = 1 / (1 + 10 ** (-f.loc[long_prev.index, "x_d_blend"] / 400))
    resid = float((long_prev["y"] - pe).mean()) if len(long_prev) else float("nan")
    tt = st.ttest_1samp(long_prev["y"] - pe, 0) if len(long_prev) > 30 else None
    res.update({"n_after_3h_match": int(len(long_prev)), "win_rate_minus_elo_expectation": resid,
                "p_value": float(tt.pvalue) if tt else None})
    return Finding(
        "fatigue", "Does fatigue (recent workload, long previous match, inactivity) predict performance beyond Elo?",
        "Players coming off heavy workloads underperform their rating; long layoffs add uncertainty.",
        "Walk-forward logistic increment test plus a residual test: players whose previous match at the same event "
        "lasted ≥3h vs opponents whose previous match was <2h.",
        res, f"Adding fatigue/schedule features {_ll_change(res)}: {size}. After a ≥3h match, players won "
             f"{resid:+.1%} vs their Elo expectation (n={len(long_prev)}).",
        sig, "Keep fatigue/schedule features in the ML models." if sig else "Fatigue effects are not detectable in this data; keep as context only.",
        "Match durations are missing for some events (WTA durations only from 2016; features that are almost never "
        "populated in a training window are excluded for that year); travel and time zones are not available.",
        tour, ["fatigue"])


def study_surface_predictors(tour: str) -> Finding:
    f = all_features(tour)
    f = f[f["year"] >= START[tour] - 6]
    feats = ["x_d_sv_rel", "x_d_rt_rel", "x_d_ace_rate", "x_d_df_rate", "x_d_first_won", "x_d_second_won",
             "x_d_bp_saved", "x_d_bp_conv", "x_d_tb_rate", "x_d_height", "x_d_age", "x_d_form10", "x_d_elo"]
    out = {}
    for s, g in f.groupby("surface"):
        g = g.dropna(subset=feats)
        rows = []
        for c in feats:
            x = g[c].to_numpy()
            if np.std(x) == 0:
                continue
            auc = roc_auc_score(g["y"], x)
            rows.append({"feature": c[4:], "auc": float(auc), "n": int(len(g))})
        rows.sort(key=lambda r: -abs(r["auc"] - 0.5))
        out[s] = rows
    top = {s: [r["feature"] for r in v[:4]] for s, v in out.items()}
    return Finding(
        "surface_predictors", "Which player statistics best predict winning on each surface?",
        "The relative importance of serve vs return statistics differs by surface (serve more on grass, return more on clay).",
        "Univariate ROC-AUC of each pre-match difference feature by surface (point-in-time features, all seasons with "
        "stats). AUC 0.5 = no information.",
        {"by_surface": out}, "Top single predictors — " + "; ".join(f"{s}: {', '.join(v)}" for s, v in top.items()),
        None, "Surface-specific serve/return ratings are already in the engine; this study guides which "
              "interactions to test next.",
        "Univariate associations; correlated features share credit. Not causal.", tour, ["surface"])


def study_limited_data(tour: str) -> Finding:
    d = data(tour).dropna(subset=["ensemble"])
    mn = np.minimum(d["p1_elo_n"], d["p2_elo_n"])
    buckets = pd.cut(mn, [-1, 15, 40, 100, 250, 10_000], labels=["<15", "15-40", "40-100", "100-250", "250+"])
    rows = []
    for b, g in d.groupby(buckets, observed=True):
        mm = metrics(g["y"], g["ensemble"])
        mm["bucket"] = str(b)
        rows.append(mm)
    lo = d[mn < 40]
    hi = d[mn >= 100]
    e_lo, e_hi = ece(lo["y"].to_numpy(), lo["ensemble"].to_numpy()), ece(hi["y"].to_numpy(), hi["ensemble"].to_numpy())
    rng = np.random.default_rng(2)
    ylo, plo, yhi, phi = lo["y"].to_numpy(), lo["ensemble"].to_numpy(), hi["y"].to_numpy(), hi["ensemble"].to_numpy()
    diffs = []
    for _ in range(300):
        a = rng.integers(0, len(ylo), len(ylo))
        b = rng.integers(0, len(yhi), len(yhi))
        diffs.append(ece(ylo[a], plo[a]) - ece(yhi[b], phi[b]))
    ci = [float(np.percentile(diffs, 2.5)), float(np.percentile(diffs, 97.5))]
    sig = ci[0] > 0
    return Finding(
        "limited_data", "Are predictions less reliable when a player has limited match history?",
        "Calibration error and log loss are worse when either player has few rated matches.",
        "Walk-forward ensemble predictions bucketed by the smaller of the two players' rated-match counts; bootstrap CI "
        "for the difference in expected calibration error.",
        {"buckets": rows, "ece_low_data": e_lo, "ece_high_data": e_hi, "ece_difference_ci95": ci,
         "n_low_data": int(len(lo)), "n_high_data": int(len(hi))},
        f"Calibration error is {e_lo:.3f} when either player has <40 rated matches (n={len(lo):,}) vs {e_hi:.3f} when "
        f"both have ≥100 (n={len(hi):,}); difference CI {ci[0]:+.3f} to {ci[1]:+.3f}. " +
        ("Low-data predictions are measurably less calibrated." if sig else "No calibration penalty is distinguishable."),
        sig, "Confidence labels already downgrade low-data matches; the ensemble has a low-data context weight.",
        "Players with few matches are mostly qualifiers/young players — population differs, not just sample size.",
        tour, ["calibration", "data"])


def study_calibration_tours() -> Finding:
    res = {}
    for t in ("atp", "wta"):
        d = data(t).dropna(subset=["ensemble"])
        y, p = d["y"].to_numpy(), d["ensemble"].to_numpy()
        rng = np.random.default_rng(1)
        boots = [ece(y[i], p[i]) for i in (rng.integers(0, len(y), len(y)) for _ in range(200))]
        res[t] = {**metrics(y, p), "ece_ci95": [float(np.percentile(boots, 2.5)), float(np.percentile(boots, 97.5))]}
    worse = "wta" if res["wta"]["ece"] > res["atp"]["ece"] else "atp"
    overlap = not (res["wta"]["ece_ci95"][0] > res["atp"]["ece_ci95"][1] or res["atp"]["ece_ci95"][0] > res["wta"]["ece_ci95"][1])
    return Finding(
        "tour_calibration", "Are WTA predictions less calibrated (and less accurate) than ATP predictions?",
        "WTA matches are harder to predict (higher log loss) and the WTA model is less calibrated.",
        "Walk-forward ensemble metrics per tour; bootstrap CI for expected calibration error.",
        res, f"Log loss ATP {res['atp']['log_loss']:.4f} vs WTA {res['wta']['log_loss']:.4f}; ECE ATP "
             f"{res['atp']['ece']:.3f} vs WTA {res['wta']['ece']:.3f} ({'overlapping' if overlap else 'non-overlapping'} CIs). "
             f"{worse.upper()} is {'not distinguishably' if overlap else 'measurably'} worse calibrated.",
        not overlap, "Separate models per tour are retained (already the case).",
        "WTA history in this dataset starts in 2010 (ATP 1985) and has fewer matches with stats.", None, ["calibration"])


def study_ranking_vs_elo(tour: str) -> Finding:
    d = data(tour).dropna(subset=["p1_rank", "p2_rank"])
    rank_pick = d["p1_rank"] < d["p2_rank"]
    elo_pick = d["p1_elo"] > d["p2_elo"]
    dis = d[rank_pick != elo_pick]
    elo_right = float(((dis["p1_elo"] > dis["p2_elo"]) == (dis["y"] == 1)).mean()) if len(dis) else float("nan")
    k = int(((dis["p1_elo"] > dis["p2_elo"]) == (dis["y"] == 1)).sum())
    bt = st.binomtest(k, len(dis), 0.5) if len(dis) else None
    return Finding(
        "ranking_vs_ability", "Are official rankings systematically wrong about player ability?",
        "When the official ranking and Elo disagree about the favourite, Elo is right more than half the time.",
        "All walk-forward evaluation matches where the higher-ranked player is not the Elo favourite; binomial test.",
        {"disagreements": int(len(dis)), "elo_correct_rate": elo_right, "p_value": float(bt.pvalue) if bt else None,
         "share_of_matches": float(len(dis) / len(d))},
        f"Rankings and Elo disagree in {len(dis) / len(d):.1%} of matches; Elo's pick won {elo_right:.1%} of those "
        f"(n={len(dis)}).", bool(bt and bt.pvalue < 0.05 and elo_right > 0.5),
        "Rankings (52-week points, protected/injury rankings) lag ability; ratings remain the primary signal.",
        "Ranking points also reward schedule volume; association not causation.", tour, ["ranking"])


def study_lefty(tour: str) -> Finding:
    f = all_features(tour)
    f = f[(f["p1_hand_known"] == 1) & (f["p2_hand_known"] == 1) & (f["p1_lefty"] != f["p2_lefty"])]
    pe = 1 / (1 + 10 ** (-f["x_d_blend"] / 400))
    lefty_won = np.where(f["p1_lefty"] == 1, f["y"], 1 - f["y"])
    lefty_exp = np.where(f["p1_lefty"] == 1, pe, 1 - pe)
    resid = lefty_won - lefty_exp
    tt = st.ttest_1samp(resid, 0)
    by_surf = {s: float(resid[(f["surface"] == s).to_numpy()].mean()) for s in ("Hard", "Clay", "Grass")}
    return Finding(
        "lefty_advantage", "Do left-handers outperform their rating against right-handers?",
        "Left-handed players win more often against right-handers than ratings predict.",
        "All lefty-vs-righty tour-level matches; residual = result − Elo-blend expectation; one-sample t-test.",
        {"n": int(len(f)), "mean_residual": float(resid.mean()), "p_value": float(tt.pvalue), "by_surface": by_surf},
        f"Left-handers won {resid.mean():+.2%} relative to rating expectation (p={tt.pvalue:.3f}, n={len(f)}).",
        bool(tt.pvalue < 0.05), "A lefty-vs-righty interaction feature is included; keep it if ML importance stays non-zero.",
        "Ratings already absorb a lefty's average advantage, so this measures residual matchup effects only.",
        tour, ["matchup"])


def study_uncertain_matchups(tour: str) -> Finding:
    d = data(tour).dropna(subset=["ensemble"]).copy()

    def style(sv, rt):
        return np.where((sv > 0.10) & (rt < 0.06), "big server", np.where((rt > 0.09) & (sv < 0.08), "returner", "balanced"))
    s1 = style(d["p1_sv_rel"], d["p1_rt_rel"])
    s2 = style(d["p2_sv_rel"], d["p2_rt_rel"])
    pair = np.where(s1 < s2, np.char.add(np.char.add(s1.astype(str), " vs "), s2.astype(str)),
                    np.char.add(np.char.add(s2.astype(str), " vs "), s1.astype(str)))
    d["pair"] = pair
    rows = []
    for k, g in d.groupby("pair"):
        mm = metrics(g["y"], g["ensemble"])
        p = np.clip(g["ensemble"], EPS, 1 - EPS)
        mm["mean_entropy"] = float((-(p * np.log(p) + (1 - p) * np.log(1 - p))).mean())
        mm["pairing"] = k
        rows.append(mm)
    rows.sort(key=lambda r: -r["log_loss"])
    big = [r for r in rows if r["n"] >= 100]
    if not big:
        big = rows
    return Finding(
        "uncertain_matchups", "Which player-style matchups produce the greatest prediction uncertainty?",
        "Matchups between big servers produce the least predictable outcomes (tiebreak-heavy).",
        "Players classified from opponent-adjusted serve/return ratings (thresholds on points above expectation); "
        "walk-forward ensemble log loss and mean predictive entropy by style pairing.",
        {"pairings": rows}, f"Among pairings with ≥100 matches, least predictable: {big[0]['pairing']} (log loss "
                            f"{big[0]['log_loss']:.3f}, accuracy {big[0]['accuracy']:.1%}, n={big[0]['n']:,}); most predictable: "
                            f"{big[-1]['pairing']} (log loss {big[-1]['log_loss']:.3f}, accuracy {big[-1]['accuracy']:.1%}, "
                            f"n={big[-1]['n']:,}).",
        None, "Use pairing-level uncertainty when communicating confidence.",
        "Style labels are coarse (serve/return points only — no shot-level charting data).", tour, ["matchup"])


def study_improvers(tour: str) -> Finding:
    from ace.predict.service import engine
    eng = engine(tour)
    rows = []
    for pid, s in eng.players.items():
        if s.tour_main_n < 10 or not s.recent or eng.last_day - s.recent[-1][0] > 60:
            continue
        old = next((r[3] for r in reversed(s.recent) if eng.last_day - r[0] > 90), None)
        if old is None:
            continue
        n90 = sum(1 for r in s.recent if eng.last_day - r[0] <= 90)
        poe = sum(r[1] - r[2] for r in s.recent if eng.last_day - r[0] <= 90)
        rows.append({"player_id": pid, "elo_now": s.elo, "elo_change_90d": s.elo - old, "matches_90d": n90,
                     "wins_above_expectation_90d": poe})
    df = pd.DataFrame(rows)
    from ace.features.dataset import load_players
    names = load_players().set_index("id")["full_name"]
    up = df.sort_values("elo_change_90d", ascending=False).head(15)
    down = df.sort_values("elo_change_90d").head(10)
    up["name"] = up["player_id"].map(names)
    down["name"] = down["player_id"].map(names)
    asof = str(pd.Timestamp.fromordinal(eng.last_day).date())
    return Finding(
        "improvers_90d", "Which players have improved (or declined) most over the past 90 days?",
        "Descriptive: largest Elo changes among active tour-level players.",
        f"Elo change over the 90 days to {asof} for players with ≥10 tour-level matches and a match in the last 60 days.",
        {"as_of": asof, "improvers": up.to_dict(orient="records"), "decliners": down.to_dict(orient="records")},
        "Top improvers: " + ", ".join(f"{r['name']} ({r['elo_change_90d']:+.0f})" for r in up.head(5).to_dict(orient="records")),
        None, "Descriptive only; Elo already reflects these changes.",
        "Off-season periods compress the window; Elo changes depend on opponents faced.", tour, ["players"])


def study_market(tour: str) -> Finding:
    d = data(tour).dropna(subset=["ensemble", "market_p1"])
    if len(d) < 200:
        return Finding("market_benchmark", "How do our forecasts compare with bookmaker closing prices?", "", "",
                       {"n": int(len(d))}, "Not enough matches with odds.", None, "", "", tour, ["market"])
    res = paired_bootstrap(d["y"], d["market_p1"], d["ensemble"])
    blend = 1 / (1 + np.exp(-(0.5 * logit(d["ensemble"]) + 0.5 * logit(d["market_p1"]))))
    res_blend = paired_bootstrap(d["y"], d["market_p1"], blend)
    return Finding(
        "market_benchmark", "How do our forecasts compare with bookmaker closing prices?",
        "The ensemble is as accurate as the de-vigged closing market (it almost certainly is not — closing lines "
        "aggregate information we do not have, e.g. injury news).",
        "Paired bootstrap of per-match log loss, ensemble vs de-vigged closing consensus, on 2025+ matches with odds.",
        {"ensemble_vs_market": res, "ensemble": metrics(d["y"], d["ensemble"]), "market": metrics(d["y"], d["market_p1"]),
         "50_50_blend_vs_market": res_blend},
        f"Ensemble minus market log loss: {-res['improvement']:+.4f} (positive = market better; CI "
        f"{-res['ci95'][1]:+.4f} to {-res['ci95'][0]:+.4f}), n={res['n']}.",
        bool(res["ci95"][1] < 0), "Treat the market as the benchmark to beat; the gap quantifies missing information "
                                  "(injuries, conditions, motivation). No wagering functionality is built.",
        "Closing odds only for 2025-2026; the market sees late information unavailable at our prediction time.",
        tour, ["market"])


def study_weakness_scan(tour: str) -> Finding:
    """Systematic segment scan: where does the ensemble mis-estimate the winner probability?"""
    d = data(tour).dropna(subset=["ensemble"]).copy()
    p = d["ensemble"].to_numpy()
    y = d["y"].to_numpy()
    # orient every match toward "player A" definitions per segment
    segs = []

    def seg(name, mask_p1, mask_p2, desc):
        """Segment where one side has property X (and the other does not)."""
        m1 = mask_p1 & ~mask_p2
        m2 = mask_p2 & ~mask_p1
        won = np.concatenate([y[m1], 1 - y[m2]])
        pred = np.concatenate([p[m1], 1 - p[m2]])
        if len(won) < 150:
            return
        resid = won - pred
        tt = st.ttest_1samp(resid, 0)
        segs.append({"segment": name, "description": desc, "n": int(len(won)), "actual_win_rate": float(won.mean()),
                     "predicted_win_rate": float(pred.mean()), "residual": float(resid.mean()), "p_value": float(tt.pvalue)})

    q_rt = d[["p1_rt_rel_s", "p2_rt_rel_s"]].stack().quantile(0.8)
    q_sv = d[["p1_sv_rel_s", "p2_sv_rel_s"]].stack().quantile(0.8)
    clay = (d["surface"] == "Clay").to_numpy()
    grass = (d["surface"] == "Grass").to_numpy()
    for s_name, sm in (("all surfaces", np.ones(len(d), bool)), ("clay", clay), ("grass", grass)):
        seg(f"strong returners ({s_name})", (d["p1_rt_rel_s"] >= q_rt).to_numpy() & sm, (d["p2_rt_rel_s"] >= q_rt).to_numpy() & sm,
            f"Player in the top 20% of surface return rating, on {s_name}")
        seg(f"big servers ({s_name})", (d["p1_sv_rel_s"] >= q_sv).to_numpy() & sm, (d["p2_sv_rel_s"] >= q_sv).to_numpy() & sm,
            f"Player in the top 20% of surface serve rating, on {s_name}")
    seg("left-handers", (d["p1_lefty"] == 1).to_numpy(), (d["p2_lefty"] == 1).to_numpy(), "Left-handed player vs right-hander")
    seg("teenagers", (d["p1_age"] < 20).to_numpy(), (d["p2_age"] < 20).to_numpy(), "Player younger than 20")
    seg("veterans 33+", (d["p1_age"] >= 33).to_numpy(), (d["p2_age"] >= 33).to_numpy(), "Player aged 33 or older")
    seg("returning from 45+ day layoff", ((d["p1_days_since"] >= 45) & (d["p1_days_since"] < 999)).to_numpy(),
        ((d["p2_days_since"] >= 45) & (d["p2_days_since"] < 999)).to_numpy(), "First match after ≥45 days out")
    seg("retired from last match", (d["p1_ret_recent"] == 1).to_numpy(), (d["p2_ret_recent"] == 1).to_numpy(),
        "Retired in their previous match (≤30 days ago)")
    seg("heavy week (4+ matches in 7d)", (d["p1_m7"] >= 4).to_numpy(), (d["p2_m7"] >= 4).to_numpy(), "Played ≥4 matches in 7 days")
    seg("tall players 195cm+", (d["p1_height"] >= 195).to_numpy(), (d["p2_height"] >= 195).to_numpy(), "Height ≥ 195 cm")
    seg("hot form (+2 wins above exp., 90d)", (d["p1_poe90"] >= 2).to_numpy(), (d["p2_poe90"] >= 2).to_numpy(), "≥2 wins above Elo expectation in 90 days")
    seg("ranking favourite", (d["p1_rank"] < d["p2_rank"]).to_numpy(), (d["p2_rank"] < d["p1_rank"]).to_numpy(), "Better official ranking")
    seg("low-data player (<40 matches)", (d["p1_elo_n"] < 40).to_numpy(), (d["p2_elo_n"] < 40).to_numpy(), "Fewer than 40 rated matches")
    try:  # situations from the external data (availability, travel, conditions); skipped if not built yet
        from ace.research.external_studies import external
        e = d[["match_id"]].merge(external(tour), on="match_id", how="left", suffixes=("_x", ""))
        g = lambda c, default=np.nan: pd.to_numeric(e[c], errors="coerce").fillna(default).to_numpy() if c in e else np.full(len(e), default)
        inj = lambda sd: (g(f"{sd}_layoff_after_retwo", 0) == 1) & (g(f"{sd}_days_played_since_return", 1e4) <= 3)
        lay = lambda sd: (g(f"{sd}_layoff_days", 0) >= 120) & (g(f"{sd}_days_played_since_return", 1e4) <= 3)
        jet = lambda sd: (g(f"{sd}_tz_shift_h", 0) >= 6) & (g(f"{sd}_days_at_event", 99) <= 1)
        far = lambda sd: (g(f"{sd}_travel_km", 0) >= 5000) & (g(f"{sd}_days_at_event", 99) <= 1)
        rw = lambda sd: (g(f"{sd}_retwo_365", 0) >= 3)
        seg("back from injury (first 3 match-days)", inj("p1"), inj("p2"), "First matches after a layoff that followed a retirement/walkover")
        seg("back from 4+ month layoff", lay("p1"), lay("p2"), "First matches after ≥120 days out (off-season discounted)")
        seg("jet lag 6h+ (first day at event)", jet("p1"), jet("p2"), "Time-zone shift ≥6h from the previous event, first day")
        seg("long trip 5000km+ (first day)", far("p1"), far("p2"), "≥5,000 km from the previous event, first day")
        seg("injury-prone (3+ ret/w.o. in 365d)", rw("p1"), rw("p2"), "≥3 retirements or walkovers in the past year")
        hot = g("tmax") >= 32
        if np.isfinite(g("tmax")).mean() >= 0.2:
            heat = lambda sd: hot & (g(f"{sd}_heat_skill", 0) > 0.03)
            seg("heat-tolerant player in 32°C+", heat("p1"), heat("p2"), "Positive past record in heat, on a ≥32°C day")
    except Exception as ex:  # the scan must still run on the core segments
        log.warning("weakness scan: external segments skipped (%s)", ex)
    # Benjamini-Hochberg
    pv = np.array([s["p_value"] for s in segs])
    order = np.argsort(pv)
    m = len(pv)
    bh = np.zeros(m, bool)
    thresh = 0.05 * (np.arange(1, m + 1) / m)
    passed = pv[order] <= thresh
    if passed.any():
        k = np.max(np.where(passed)[0])
        bh[order[: k + 1]] = True
    for s, b in zip(segs, bh):
        s["significant_fdr5"] = bool(b)
        if b:
            s["statement"] = (f"The model {'underestimates' if s['residual'] > 0 else 'overestimates'} "
                              f"{s['segment']}: they won {s['actual_win_rate']:.1%} vs {s['predicted_win_rate']:.1%} predicted "
                              f"(n={s['n']}, p={s['p_value']:.4f}).")
    segs.sort(key=lambda s: s["p_value"])
    disc = [s["statement"] for s in segs if s.get("statement")]
    return Finding(
        "weakness_scan", "Where does the production ensemble systematically mis-estimate players?",
        "Some player segments have systematic residuals (actual − predicted win rate) that the model has not learned.",
        f"Walk-forward ensemble predictions ({tour.upper()}), {m} pre-registered segments; residual t-tests with "
        "Benjamini–Hochberg false-discovery control at 5%.",
        {"segments": segs}, " ".join(disc) if disc else "No segment shows a systematic bias after FDR correction.",
        bool(disc), "Candidate features for the next model version: " + (", ".join(s["segment"] for s in segs if s.get("statement")) or "none"),
        "Segments overlap; residuals are associations. A fix must be validated walk-forward before adoption.",
        tour, ["weakness", "calibration"])


def study_ensemble(tour: str) -> Finding:
    """Is the stacking ensemble justified over its best single component and a simple average?"""
    d = data(tour).dropna(subset=["ensemble"])
    y = d["y"].to_numpy()
    singles = [c for c in ("logreg", "bayes_lr", "lightgbm", "xgboost", "catboost", "random_forest",
                           "neural_net", "elo_blend", "glicko", "markov") if c in d]
    lls = {c: float(ll_vec(y, d[c]).mean()) for c in singles + ["ensemble", "simple_average"]}
    best = min(singles, key=lambda c: lls[c])
    vs_best = paired_bootstrap(y, d[best].to_numpy(), d["ensemble"].to_numpy())
    vs_avg = paired_bootstrap(y, d["simple_average"].to_numpy(), d["ensemble"].to_numpy())
    years = sorted(d["year"].unique())
    wins = sum(1 for yr in years
               if ll_vec(y[d["year"] == yr], d.loc[d["year"] == yr, "ensemble"]).mean()
               <= ll_vec(y[d["year"] == yr], d.loc[d["year"] == yr, best]).mean())

    def verdict(r):
        if r["ci95"][0] > 0:
            return "ensemble better"
        if r["ci95"][1] < 0:
            return "ensemble worse"
        return "not distinguishable"
    return Finding(
        "ensemble_justification", "Is the stacking ensemble justified over the best single model?",
        "The context-aware stacking ensemble has lower out-of-sample log loss than its best single component "
        "and than an unweighted average.",
        "Walk-forward out-of-sample predictions on the ensemble's evaluation seasons; paired bootstrap of per-match "
        "log-loss differences (positive = ensemble better).",
        {"log_loss": lls, "best_single": best, "vs_best_single": vs_best, "vs_simple_average": vs_avg,
         "seasons_ensemble_at_least_as_good": int(wins), "seasons": int(len(years))},
        f"Ensemble {lls['ensemble']:.4f} vs best single model ({best}) {lls[best]:.4f}: {verdict(vs_best)} "
        f"(CI {vs_best['ci95'][0]:+.4f} to {vs_best['ci95'][1]:+.4f}); vs simple average {lls['simple_average']:.4f}: "
        f"{verdict(vs_avg)}. Ensemble at least as good as {best} in {wins}/{len(years)} seasons.",
        vs_best["ci95"][0] > 0,
        "Keep the ensemble while it is not worse than the best single model; revisit if it is measurably worse.",
        "The best single model is chosen after the fact on the same data, which favours it.", tour, ["ensemble"])


STUDIES = {
    "h2h_value": (study_h2h, ["head-to-head", "h2h", "head to head", "meetings"]),
    "form_value": (study_form, ["form", "momentum", "recent"]),
    "fatigue": (study_fatigue, ["fatigue", "tired", "rest", "workload", "layoff"]),
    "surface_predictors": (study_surface_predictors, ["surface", "grass", "clay", "hard court", "statistics", "predict success"]),
    "limited_data": (study_limited_data, ["limited", "few matches", "reliab", "data"]),
    "tour_calibration": (lambda tour=None: study_calibration_tours(), ["calibrat", "wta", "atp vs", "women", "men"]),
    "ranking_vs_ability": (study_ranking_vs_elo, ["ranking", "underrated", "overrated"]),
    "lefty_advantage": (study_lefty, ["left", "lefty", "hand"]),
    "uncertain_matchups": (study_uncertain_matchups, ["uncertain", "matchup", "style", "unpredictable"]),
    "improvers_90d": (study_improvers, ["improv", "declin", "90 days", "rising"]),
    "market_benchmark": (study_market, ["market", "odds", "bookmaker"]),
    "ensemble_justification": (study_ensemble, ["ensemble", "stacking", "justif", "best model", "single model"]),
    "weakness_scan": (study_weakness_scan, ["weak", "underestimat", "overestimat", "bias", "systematic"]),
}
