"""Studies of external factors: injury/availability, travel & jet lag, playing conditions, news reports.

Each factor group is tested twice, out of sample (yearly walk-forward logistic regression):
  * on top of Elo alone (does the factor carry signal at all?), and
  * on top of every feature the production models already use (does it add anything new?).
The second test decides whether a factor group earns a place in the models. Descriptive
effects (win rate vs Elo expectation in a situation) are associations, not causal estimates.
"""
from __future__ import annotations

import numpy as np
import pandas as pd
from scipy import stats as st

from ace.config import get_logger
from ace.features.dataset import artifact_dir
from ace.research.studies import (
    START, Finding, _ll_change, _verdict, all_features, ll_vec, paired_bootstrap, walk_forward_lr,
)

log = get_logger(__name__)

GROUPS = {
    "availability": ["x_retwo_recent", "x_retwo_365", "x_returning", "x_injury_return"],
    "travel": ["x_travel", "x_jetlag"],
    "conditions": ["x_heat_skill", "x_wind_skill", "x_alt_skill", "x_serve_x_alt", "x_serve_x_wind", "x_serve_x_heat"],
}
_EXT: dict[str, pd.DataFrame] = {}


def external(tour: str) -> pd.DataFrame:
    """Tour feature rows joined with external features (cached as artifacts/external_{tour}.parquet)."""
    if tour not in _EXT:
        p = artifact_dir() / f"external_{tour}.parquet"
        if not p.exists():
            build_artifacts()
        e = pd.read_parquet(p)
        f = all_features(tour)
        _EXT[tour] = f.merge(e, on="match_id", how="left", suffixes=("", "_ext"))
    return _EXT[tour]


def build_artifacts() -> dict:
    from ace.external.features import _availability, _long_form, _travel, build
    from ace.features.dataset import load_features
    L = _long_form()
    A, T = _availability(L), _travel(L)
    out = {}
    for tour in ("atp", "wta"):
        e = build(tour, load_features(tour), L, A, T)
        e.to_parquet(artifact_dir() / f"external_{tour}.parquet")
        out[tour] = int(len(e))
        _EXT.pop(tour, None)
    return out


def _increment(f: pd.DataFrame, base: list[str], extra: list[str], start: int) -> dict:
    years = [y for y in sorted(f["year"].unique()) if y >= start]
    pa = walk_forward_lr(f, base, years)
    pb = walk_forward_lr(f, base + extra, years)
    m = ~np.isnan(pa) & ~np.isnan(pb)
    y = f["y"].to_numpy()[m]
    r = paired_bootstrap(y, pa[m], pb[m])
    r.update({"base_log_loss": float(ll_vec(y, pa[m]).mean()), "with_feature_log_loss": float(ll_vec(y, pb[m]).mean()),
              "years": [int(years[0]), int(years[-1])]})
    return r


def _both_tests(tour: str, group: str) -> tuple[dict, dict, pd.DataFrame]:
    f = external(tour).copy()
    f["x_elo_logit"] = (f["x_d_blend"] / 400) * np.log(10)
    full = [c for c in f.columns if c.startswith("x_") and c not in sum(GROUPS.values(), []) and c != "x_elo_logit"]
    vs_elo = _increment(f, ["x_elo_logit"], GROUPS[group], START[tour])
    vs_all = _increment(f, full, GROUPS[group], START[tour])
    return vs_elo, vs_all, f


def _resid(f: pd.DataFrame, mask: pd.Series, side: str = "p1") -> dict:
    """Wins minus Elo expectation for the side in `mask` (p1 perspective; p2 rows are flipped)."""
    pe = 1 / (1 + 10 ** (-f["x_d_blend"] / 400))
    r = (f["y"] - pe)[mask]
    if side == "p2":
        r = -r
    if len(r) < 30:
        return {"n": int(len(r)), "effect": None, "p_value": None}
    t = st.ttest_1samp(r, 0)
    return {"n": int(len(r)), "effect": float(r.mean()), "p_value": float(t.pvalue)}


def _pooled(f, m1, m2):
    """Combine 'p1 in situation' and 'p2 in situation' rows into one estimate from the situation player's view."""
    pe = 1 / (1 + 10 ** (-f["x_d_blend"] / 400))
    r = pd.concat([(f["y"] - pe)[m1], -(f["y"] - pe)[m2]])
    if len(r) < 30:
        return {"n": int(len(r)), "effect": None, "p_value": None}
    return {"n": int(len(r)), "effect": float(r.mean()), "p_value": float(st.ttest_1samp(r, 0).pvalue)}


def _fmt(d: dict) -> str:
    if d["effect"] is None:
        return f"too few cases (n={d['n']})"
    return f"{d['effect']:+.1%} vs Elo expectation (n={d['n']:,}, p={d['p_value']:.3g})"


def _conclusion(name: str, vs_elo: dict, vs_all: dict) -> tuple[bool, str, str]:
    s1, size1 = _verdict(vs_elo)
    s2, size2 = _verdict(vs_all)
    text = (f"On top of Elo alone, adding {name} {_ll_change(vs_elo)}: {size1}. On top of all current model "
            f"features it {_ll_change(vs_all).replace('reduces', 'reduces').replace('increases', 'increases')}: {size2}.")
    rec = (f"Add the {name} features to the production models." if s2 and size2 == "material" else
           f"Add the {name} features to the models; the gain is small but measurable." if s2 else
           f"Do not add {name} features to the models: no out-of-sample gain beyond current features. "
           f"Show them as context only.")
    return s2, text, rec


def study_availability(tour: str) -> Finding:
    vs_elo, vs_all, f = _both_tests(tour, "availability")
    inj1 = (f["p1_layoff_after_retwo"] == 1) & (f["p1_days_played_since_return"] <= 3)
    inj2 = (f["p2_layoff_after_retwo"] == 1) & (f["p2_days_played_since_return"] <= 3)
    rt1, rt2 = f["p1_days_since_retwo"] <= 30, f["p2_days_since_retwo"] <= 30
    lay1 = (f["p1_layoff_days"] >= 120) & (f["p1_days_played_since_return"] <= 3)
    lay2 = (f["p2_layoff_days"] >= 120) & (f["p2_days_played_since_return"] <= 3)
    d_inj, d_rt, d_lay = _pooled(f, inj1, inj2), _pooled(f, rt1, rt2), _pooled(f, lay1, lay2)
    sig, text, rec = _conclusion("injury/availability history", vs_elo, vs_all)
    text += (f" First matches back from a layoff that followed a retirement/walkover: {_fmt(d_inj)}. "
             f"Within 30 days of retiring or giving a walkover: {_fmt(d_rt)}. "
             f"First matches back after a 4+ month absence: {_fmt(d_lay)}.")
    return Finding(
        "injury_availability", "Do injuries and absences (retirements, walkovers, layoffs) predict results beyond ratings?",
        "Players returning from injury, or who recently retired hurt, underperform their rating.",
        "Retirements, walkovers and layoffs (off-season discounted) reconstructed from every recorded match at all "
        "levels, strictly before each match. Walk-forward logistic increment test (vs Elo; vs all model features) "
        "with paired bootstrap; residual tests vs Elo expectation for three situations.",
        {"vs_elo": vs_elo, "vs_all_features": vs_all, "injury_return": d_inj, "recent_retirement": d_rt,
         "long_layoff_return": d_lay}, text, sig, rec,
        "A retirement or walkover is a proxy: some are illness, schedule or other reasons, and many injuries never "
        "show in match records. A layoff may be injury, suspension or choice. News-based injury reports are "
        "collected from now on but have no history to test yet.", tour, ["injury", "availability"])


def study_travel(tour: str) -> Finding:
    vs_elo, vs_all, f = _both_tests(tour, "travel")
    fresh1 = (f["p1_days_at_event"] <= 1) & (f["p1_days_between_events"] <= 7)
    fresh2 = (f["p2_days_at_event"] <= 1) & (f["p2_days_between_events"] <= 7)
    jl1 = fresh1 & (f["p1_tz_shift_h"] >= 6) & (f["p2_tz_shift_h"].fillna(0) <= 1)
    jl2 = fresh2 & (f["p2_tz_shift_h"] >= 6) & (f["p1_tz_shift_h"].fillna(0) <= 1)
    far1 = fresh1 & (f["p1_travel_km"] >= 5000) & (f["p2_travel_km"].fillna(0) <= 1000)
    far2 = fresh2 & (f["p2_travel_km"] >= 5000) & (f["p1_travel_km"].fillna(0) <= 1000)
    d_jl, d_far = _pooled(f, jl1, jl2), _pooled(f, far1, far2)
    sig, text, rec = _conclusion("travel/jet-lag", vs_elo, vs_all)
    text += (f" Playing within a day of arrival after a 6+ hour time-zone shift, against a player who did not change "
             f"time zone: {_fmt(d_jl)}. After 5,000+ km of travel vs an opponent who travelled under 1,000 km: {_fmt(d_far)}.")
    return Finding(
        "travel_jetlag", "Do long travel and time-zone changes between tournaments affect results?",
        "Players who just crossed many time zones underperform their rating in their first matches.",
        "Venue of every event geocoded (GeoNames); distance and time-zone shift from the player's previous event, "
        "applied in the first days at the new event. Walk-forward increment test and residual tests.",
        {"vs_elo": vs_elo, "vs_all_features": vs_all, "jetlag_6h": d_jl, "travel_5000km": d_far}, text, sig, rec,
        "Arrival dates are not known: travel is inferred from where the player last played, so players who arrived "
        "early or played an exhibition in between are misclassified. Venues for ~2% of events are unresolved.",
        tour, ["travel", "jet lag"])


MIN_WEATHER_COVERAGE = 0.2


def study_conditions(tour: str) -> Finding:
    cov0 = float(external(tour)["tmax"].notna().mean())
    if cov0 < MIN_WEATHER_COVERAGE:  # no verdict without data: "no effect" would be a fabricated finding
        return Finding(
            "weather_conditions", "Do heat, wind and altitude change outcomes, or favour particular players?", "",
            "", {"weather_coverage": cov0, "insufficient_data": True},
            f"Not tested yet: weather is available for only {cov0:.0%} of matches (the station download is still "
            f"running). The study runs once coverage reaches {MIN_WEATHER_COVERAGE:.0%}.",
            None, "Wait for the weather collector.", "", tour, ["weather", "insufficient-data"])
    vs_elo, vs_all, f = _both_tests(tour, "conditions")
    out = ~f["indoor"].astype(bool)
    pe = 1 / (1 + 10 ** (-f["x_d_blend"] / 400))
    fav_p1 = pe >= 0.5

    def fav_res(mask):  # favourites' wins minus expectation in a condition (negative = more upsets)
        r = pd.concat([(f["y"] - pe)[mask & fav_p1], -(f["y"] - pe)[mask & ~fav_p1]])
        if len(r) < 30:
            return {"n": int(len(r)), "effect": None, "p_value": None}
        return {"n": int(len(r)), "effect": float(r.mean()), "p_value": float(st.ttest_1samp(r, 0).pvalue)}
    hot, windy = out & (f["tmax"] >= 32), out & (f["wspd"] >= 25)
    high = f["elevation_m"] >= 1000
    d_hot, d_wind, d_high = fav_res(hot), fav_res(windy), fav_res(high)
    cov = float(f["tmax"].notna().mean())
    sig, text, rec = _conclusion("weather/altitude", vs_elo, vs_all)
    text += (f" Favourites in heat ≥32°C: {_fmt(d_hot)}; in wind ≥25 km/h: {_fmt(d_wind)}; at altitude ≥1,000 m: "
             f"{_fmt(d_high)}. Weather coverage: {cov:.0%} of matches.")
    return Finding(
        "weather_conditions", "Do heat, wind and altitude change outcomes, or favour particular players?",
        "Conditions shift outcomes through player-specific tolerance (heat/wind/altitude records) and serve strength.",
        "Daily station weather (Meteostat, nearest station ≤60 km) on the match date at the venue; venue elevation "
        "from GeoNames. Player-specific skill = shrunk past wins vs Elo expectation in that condition. Walk-forward "
        "increment test, and favourite performance by condition.",
        {"vs_elo": vs_elo, "vs_all_features": vs_all, "favourites_heat32": d_hot, "favourites_wind25": d_wind,
         "favourites_altitude1000": d_high, "weather_coverage": cov}, text, sig, rec,
        "Daily values (max temperature, mean wind) at a station up to 60 km away, not court conditions at match "
        "time; roofs closed for rain/heat are not recorded; indoor events excluded from weather effects.",
        tour, ["weather", "heat", "wind", "altitude"])


def study_news(tour: str | None = None) -> Finding:
    from ace.db.session import read_sql
    n = read_sql("""SELECT event_type, count(*) AS n, min(event_date) AS first FROM player_events
                    WHERE source <> 'match_records' GROUP BY 1""")
    total = int(n["n"].sum()) if len(n) else 0
    first = str(n["first"].min()) if len(n) else None
    return Finding(
        "news_injury_reports", "Do reported injuries in the news predict results?",
        "Players with a fresh injury/withdrawal report underperform their rating in their next matches.",
        "News articles (ESPN, BBC) are polled continuously; reports are linked to a player only when the full name and "
        "an injury/withdrawal/return term occur in the same sentence. This study will measure the effect once enough "
        "reported players have played graded matches.",
        {"reports": total, "by_type": n.to_dict("records"), "collecting_since": first}, (
            f"Not testable yet: {total} linked reports collected since {first}; the feeds only keep recent articles, so "
            f"history accumulates from now on. Reports are shown on forecasts and lower the confidence label, but do "
            f"not change probabilities until this study shows a measurable effect."),
        None, "Keep collecting; re-run this study at each weekly retrain.",
        "Headline-level reports; severity and timelines are not extracted; sources cover mostly top players.",
        tour, ["injury", "news"])


EXTERNAL_STUDIES = {
    "injury_availability": (study_availability, ["injur", "retire", "walkover", "absence", "layoff", "comeback", "return"]),
    "travel_jetlag": (study_travel, ["travel", "jet", "time zone", "timezone", "distance", "flight"]),
    "weather_conditions": (study_conditions, ["weather", "heat", "hot", "wind", "altitude", "elevation", "conditions", "temperature"]),
    "news_injury_reports": (study_news, ["news", "reported", "report"]),
}
