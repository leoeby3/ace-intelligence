"""Generate predictions (with full analysis) for discovered fixtures or ad-hoc matchups."""
from __future__ import annotations

import math
from datetime import date, datetime, timedelta, timezone

import numpy as np
import pandas as pd
from sqlalchemy import insert, select, text

from ace.config import get_logger
from ace.db import schema
from ace.db.session import get_engine, jsonable, log_event, read_sql
from ace.features.dataset import add_bio, load_engine, load_players
from ace.features.engine import FeatureEngine, SURFACES
from ace.learning.registry import load_champion
from ace.models.ensemble import model_agreement
from ace.models.features import build_matrix, context_flags, markov_probs
from ace.models.library import logit
from ace.models.markov import match_summary
from ace.predict.context import resolve_tournament
from ace.predict.explain import confidence, group_contributions, percentile, style_profile
from ace.processing.canonical import ROUND_ORDER, tourney_key

log = get_logger(__name__)

_ENGINES: dict[str, FeatureEngine] = {}
_REFS: dict[str, dict] = {}
_PLAYERS: pd.DataFrame | None = None


def engine(tour: str) -> FeatureEngine:
    if tour not in _ENGINES:
        _ENGINES[tour] = load_engine(tour)
    return _ENGINES[tour]


def players() -> pd.DataFrame:
    global _PLAYERS
    if _PLAYERS is None:
        _PLAYERS = load_players()
    return _PLAYERS


def refresh_caches() -> None:
    _ENGINES.clear()
    _REFS.clear()
    global _PLAYERS
    _PLAYERS = None


def style_refs(tour: str) -> dict:
    """Reference distributions of active tour-level players for style percentiles."""
    if tour in _REFS:
        return _REFS[tour]
    eng = engine(tour)
    sv, rt, ace = [], [], []
    for pid, s in eng.players.items():
        if s.tour_main_n < 20 or not s.recent or eng.last_day - s.recent[-1][0] > 365:
            continue
        f = eng.player_features(pid, "Hard", eng.last_day, "")
        sv.append(f["sv_rel"])
        rt.append(f["rt_rel"])
        ace.append(f["ace_rate"])
    _REFS[tour] = {"sv": np.array(sv), "rt": np.array(rt), "ace": np.array(ace)}
    return _REFS[tour]


def build_rows(tour: str, fixtures: list[dict]) -> pd.DataFrame:
    eng = engine(tour)
    rows = []
    for fx in fixtures:
        d = fx.get("date") or date.today()
        day = pd.Timestamp(d).toordinal()
        day = max(day, eng.last_day)  # never "before" the data we have
        surface = fx["surface"] if fx["surface"] in SURFACES else "Hard"
        tkey = fx.get("tkey") or tourney_key(fx.get("tournament") or "")
        rnd = fx.get("round") or "R32"
        row = eng.match_row(int(fx["p1_id"]), int(fx["p2_id"]), surface=surface, day=day, tkey=tkey,
                            best_of=int(fx.get("best_of") or 3), level_group=fx.get("level_group") or "tour",
                            round_=rnd, round_order=ROUND_ORDER.get(rnd, 12.0), indoor=bool(fx.get("indoor")))
        s1, s2 = eng.ps(int(fx["p1_id"])), eng.ps(int(fx["p2_id"]))
        row.update({"match_date": pd.Timestamp(d), "year": pd.Timestamp(d).year, "tour": tour,
                    "tourney_name": fx.get("tournament"), "p1_rank": s1.rank, "p2_rank": s2.rank,
                    "p1_rank_points": s1.rank_points, "p2_rank_points": s2.rank_points,
                    "p1_age": np.nan, "p2_age": np.nan, "y": np.nan})
        rows.append(row)
    df = pd.DataFrame(rows)
    if len(df):
        df = add_bio(df, players())
        try:
            from ace.external.features import serving_values
            ext = serving_values([{**fx, "tour": tour} for fx in fixtures])
            for c in ext.columns:
                df[c] = ext[c].to_numpy()
        except Exception as e:  # missing external data must never block a forecast (features become 0)
            log.warning("external serving values failed: %s", e)
    return df


def score(tour: str, df: pd.DataFrame) -> tuple[int, dict]:
    vid, bundle = load_champion(tour)
    df = df.copy()
    df["markov_p1"] = markov_probs(df)
    out = {"markov_p1": df["markov_p1"].to_numpy()}
    probs = {}
    for name, m in bundle["models"].items():
        if name == "random":
            continue
        probs[name] = m.predict(df)
    P = pd.DataFrame(probs, index=df.index)
    ens = bundle["ensemble"]
    out["ensemble"] = ens.predict(P[ens.base], context_flags(df))
    out["components"] = P
    out["bayes_sd"] = bundle["models"]["bayes_lr"].uncertainty(df)
    out["contrib"] = bundle["models"]["lightgbm"].contributions(df)
    out["df"] = df
    out["data_as_of"] = bundle["data_as_of"]
    return vid, out


def _name(pid: int) -> str:
    p = players()
    r = p.loc[p["id"] == pid, "full_name"]
    return str(r.iloc[0]) if len(r) else f"#{pid}"


def analyse(i: int, scored: dict, names: tuple[str, str], fx: dict | None = None) -> dict:
    df = scored["df"]
    r = df.iloc[i]
    P = scored["components"].iloc[i]
    p = float(scored["ensemble"][i])
    tour = r["tour"]
    base = list(scored["components"].columns)
    agreement = float(model_agreement(scored["components"].iloc[[i]], base)[0])
    spread = float(np.std([logit(P[m]) for m in base]))
    min_n = int(min(r["p1_elo_n"], r["p2_elo_n"]))
    ext = None
    if fx and fx.get("p1_id") is not None:
        try:
            from ace.external.live import context as ext_context
            ext = ext_context(fx, names)
        except Exception as e:  # external context must never block a forecast
            log.warning("external context failed: %s", e)
    label, reasons, unc = confidence(p, agreement, min_n, float(scored["bayes_sd"][i]),
                                     bool((fx or {}).get("inferred", False)), spread,
                                     off_tour=r["level_group"] not in ("slam", "masters", "tour", "finals"),
                                     external_flags=(ext or {}).get("confidence_flags"))
    ms = match_summary(r["p1_serve_prob"], r["p2_serve_prob"], int(r["best_of"]))
    contrib = scored["contrib"].iloc[i]
    groups = group_contributions(contrib)
    refs = style_refs(tour)
    styles = {}
    for side in ("p1", "p2"):
        styles[side] = style_profile(percentile(refs["sv"], r[f"{side}_sv_rel"]),
                                     percentile(refs["rt"], r[f"{side}_rt_rel"]),
                                     percentile(refs["ace"], r[f"{side}_ace_rate"]), r[f"{side}_stat_w"])
    n1, n2 = names

    def fmt_pts(x):
        return f"{x * 100:+.1f}"

    stats = []
    def add(label_, k, fmt=lambda v: f"{v:.0f}", higher_better=True):
        a, b = r[f"p1_{k}"], r[f"p2_{k}"]
        if a != a or b != b:
            return
        stats.append({"stat": label_, "p1": fmt(a), "p2": fmt(b),
                      "edge": None if a == b else ("p1" if (a > b) == higher_better else "p2")})
    add("Elo (overall)", "elo")
    add(f"Elo ({r['surface']})", "selo")
    add("Glicko rating", "g_r")
    add("Serve pts vs expectation /100", "sv_rel", lambda v: fmt_pts(v))
    add(f"Serve pts vs expectation on {r['surface']} /100", "sv_rel_s", lambda v: fmt_pts(v))
    add("Return pts vs expectation /100", "rt_rel", lambda v: fmt_pts(v))
    add(f"Return pts vs expectation on {r['surface']} /100", "rt_rel_s", lambda v: fmt_pts(v))
    add("Ace rate", "ace_rate", lambda v: f"{v:.1%}")
    add("Double-fault rate", "df_rate", lambda v: f"{v:.1%}", higher_better=False)
    add("1st-serve in", "first_in", lambda v: f"{v:.1%}")
    add("1st-serve points won", "first_won", lambda v: f"{v:.1%}")
    add("2nd-serve points won", "second_won", lambda v: f"{v:.1%}")
    add("Break points saved", "bp_saved", lambda v: f"{v:.1%}")
    add("Break points converted", "bp_conv", lambda v: f"{v:.1%}")
    add("Tiebreaks won (shrunk)", "tb_rate", lambda v: f"{v:.0%}")
    add("Deciding sets won (shrunk)", "dec_rate", lambda v: f"{v:.0%}")
    add("Win rate, last 10", "form10", lambda v: f"{v:.0%}")
    add("Wins above Elo expectation, 90d", "poe90", lambda v: f"{v:+.1f}")
    add("Elo change, 90d", "elo_delta90", lambda v: f"{v:+.0f}")
    add("Matches, last 14 days", "m14", lambda v: f"{v:.0f}", higher_better=False)
    add("Days since last match", "days_since", lambda v: f"{v:.0f}")
    add("Ranking", "rank", lambda v: f"{v:.0f}", higher_better=False)

    factors = []
    for side, nm, other in (("p1", n1, n2), ("p2", n2, n1)):
        if r[f"{side}_ret_recent"] > 0:
            factors.append(f"{nm} retired from their most recent match (within 30 days) — possible fitness issue.")
        if r[f"{side}_m7"] >= 4:
            mins = r[f"{side}_min7"]
            on_court = f" ({mins / 60:.1f} h on court)" if mins == mins else " (match durations not recorded)"
            factors.append(f"{nm} has played {int(r[f'{side}_m7'])} matches in the last 7 days{on_court}.")
        if r[f"{side}_days_since"] >= 45 and r[f"{side}_days_since"] < 999:
            factors.append(f"{nm} has not played for {int(r[f'{side}_days_since'])} days (rust / possible injury layoff).")
        if r[f"{side}_prev_min_same_event"] >= 180:
            factors.append(f"{nm}'s previous match here lasted {int(r[f'{side}_prev_min_same_event'])} minutes.")
        if r[f"{side}_elo_n"] < 25:
            factors.append(f"{nm} has only {int(r[f'{side}_elo_n'])} rated matches — rating still uncertain.")
    if r["speed_n"] > 3000:
        sp = r["speed_idx"] * 100
        if abs(sp) >= 1.0:
            factors.append(f"Historically {'fast' if sp > 0 else 'slow'} conditions at this event: servers win "
                           f"{abs(sp):.1f} more/fewer points per 100 than the {r['surface'].lower()}-court average.")
    if r["indoor"]:
        factors.append("Indoor event (no wind or sun).")
    if (fx or {}).get("inferred"):
        factors.append("Surface could not be matched to a known tournament and was inferred from the calendar.")
    if ext:
        factors.extend(ext["notes"])
        if not ext["notes"]:
            factors.append("No injury/withdrawal reports, recent retirements or major travel found for either player.")
    else:
        factors.append("External context (news, travel, conditions) unavailable for this forecast.")

    # head-to-head
    h2h = {"meetings": int(r["h2h_n"]), "p1_wins": int(r["h2h_a_wins"]), "p2_wins": int(r["h2h_n"] - r["h2h_a_wins"]),
           "surface_meetings": int(r["h2h_s_n"]), "p1_surface_wins": int(r["h2h_s_a_wins"]),
           "vs_expectation": float(r["h2h_resid"]),
           "note": ("Small sample (<5 meetings): treat with caution. " if r["h2h_n"] < 5 else "")
                   + "vs_expectation = wins minus the rating-implied expected wins in past meetings; "
                     "the measured predictive value of H2H is reported in the Research Center."}
    rank1, rank2 = r["p1_rank"], r["p2_rank"]
    if rank1 == rank1 and rank2 == rank2:
        fav_side = "p1" if rank1 < rank2 else "p2"
    else:
        fav_side = "p1" if r["p1_elo"] >= r["p2_elo"] else "p2"
    upset = 1 - p if fav_side == "p1" else p
    adv = []
    top_groups = [g for g in groups if abs(g["log_odds"]) >= 0.03][:5]
    for g in top_groups:
        who = n1 if g["log_odds"] > 0 else n2
        adv.append({"factor": g["group"], "favours": "p1" if g["log_odds"] > 0 else "p2",
                    "text": f"{g['group']} favours {who} ({abs(g['log_odds']):.2f} log-odds in the gradient-boosting model)"})
    sv_edge = (r["p1_sv_rel_s"] - r["p2_rt_rel_s"]) - (r["p2_sv_rel_s"] - r["p1_rt_rel_s"])
    summary = {
        "surface_adjusted_elo_diff": float((r["p1_elo"] + r["p1_selo"]) / 2 - (r["p2_elo"] + r["p2_selo"]) / 2),
        "elo_diff": float(r["p1_elo"] - r["p2_elo"]),
        "serve_advantage_p1": float(r["p1_serve_prob"] - (1 - r["p2_serve_prob"])),
        "p1_serve_point_prob": float(r["p1_serve_prob"]), "p2_serve_point_prob": float(r["p2_serve_prob"]),
        "matchup_serve_return_edge_p1": float(sv_edge),
        "form_edge_p1": float(r["p1_poe90"] - r["p2_poe90"]),
    }
    return {
        "probability": p, "confidence": label, "confidence_reasons": reasons, "uncertainty": unc,
        "model_agreement": agreement, "model_spread_logit": spread, "bayes_logit_sd": float(scored["bayes_sd"][i]),
        "upset_probability": float(upset), "favourite_side": fav_side,
        "summary": summary, "factor_groups": groups, "advantages": adv, "stats": stats,
        "styles": styles, "h2h": h2h, "external_factors": factors, "external": ext,
        "sets": {"expected_sets": ms["expected_sets"], "p_straight_sets": ms["p_straight_sets"],
                 "p_decider": ms["p_decider"], "expected_games": ms["expected_games"],
                 "p_tiebreak_in_set": ms["p_tiebreak_in_set"], "sets_dist": ms["sets_dist"],
                 "p1_hold": ms["p_hold_a"], "p2_hold": ms["p_hold_b"], "p1_set": ms["p_set_a"]},
        "competitiveness": float(1 - abs(p - 0.5) * 2) * 0.6 + float(ms["p_decider"]) * 0.4,
        "context": {"surface": r["surface"], "best_of": int(r["best_of"]), "level": r["level_group"],
                    "indoor": bool(r["indoor"]), "round": r["round"], **({k: (fx or {}).get(k) for k in ("matched", "method", "inferred")})},
    }


FEATURE_KEEP = ["p1_elo", "p2_elo", "p1_selo", "p2_selo", "p1_welo", "p2_welo", "p1_g_r", "p2_g_r", "p1_g_rd",
                "p2_g_rd", "p1_serve_prob", "p2_serve_prob", "p1_sv_rel_s", "p2_sv_rel_s", "p1_rt_rel_s",
                "p2_rt_rel_s", "p1_form10", "p2_form10", "p1_poe90", "p2_poe90", "p1_m14", "p2_m14",
                "p1_days_since", "p2_days_since", "p1_elo_n", "p2_elo_n", "h2h_n", "h2h_a_wins", "p1_rank",
                "p2_rank", "speed_idx", "surface", "best_of", "level_group", "round", "markov_p1"]


def predict_upcoming(horizon_days: int = 10) -> int:
    """Predict every discovered, not-yet-started singles match with resolved players."""
    eng_db = get_engine()
    up = read_sql("""SELECT * FROM upcoming_matches
                     WHERE status IN ('STATUS_SCHEDULED') AND p1_id IS NOT NULL AND p2_id IS NOT NULL
                       AND start_time_utc > now() - interval '3 hours'
                       AND start_time_utc < now() + make_interval(days => :h)""", {"h": horizon_days})
    if up.empty:
        log.info("no predictable upcoming matches")
        return 0
    n = 0
    for tour, g in up.groupby("tour"):
        fixtures = []
        for r in g.itertuples():
            ctx = (r.raw or {}).get("context", {})
            fixtures.append({"p1_id": r.p1_id, "p2_id": r.p2_id, "date": pd.Timestamp(r.start_time_utc).date(),
                             "surface": r.surface, "best_of": r.best_of, "level_group": r.level,
                             "round": r.round, "indoor": ctx.get("indoor", False), "tournament": r.tournament,
                             "tkey": ctx.get("matched") or tourney_key(r.tournament), "venue": r.venue, **ctx})
        df = build_rows(tour, fixtures)
        vid, sc = score(tour, df)
        try:  # other model versions forecast the same matches in shadow (live competition)
            from ace.learning.live_gate import shadow_scores
            shadows = shadow_scores(tour, vid, sc["df"])
        except Exception as e:
            log.warning("shadow scoring skipped: %s", e)
            shadows = {}
        with eng_db.begin() as conn:
            for i, r in enumerate(g.itertuples()):
                exists = conn.execute(text("""SELECT 1 FROM predictions WHERE upcoming_id=:u AND model_version_id=:v
                                              AND data_as_of->>'data_cutoff' = :d LIMIT 1"""),
                                      {"u": r.id, "v": vid, "d": sc["data_as_of"]}).first()
                if exists:
                    continue
                a = analyse(i, sc, (r.p1_name, r.p2_name), fixtures[i])
                feats = {k: sc["df"].iloc[i].get(k) for k in FEATURE_KEEP if k in sc["df"].columns}
                feats["markov_p1"] = float(sc["markov_p1"][i])
                pred_id = conn.execute(insert(schema.predictions).values(
                    upcoming_id=r.id, model_version_id=vid, tour=tour, p1_id=r.p1_id, p2_id=r.p2_id,
                    p1_name=r.p1_name, p2_name=r.p2_name, prob_p1=a["probability"], confidence=a["confidence"],
                    uncertainty=a["uncertainty"],
                    components=jsonable(sc["components"].iloc[i].to_dict() | {"ensemble": a["probability"]}),
                    analysis=jsonable(a), features=jsonable(feats),
                    data_as_of=jsonable({"data_cutoff": sc["data_as_of"],
                                         "engine_last_match_day": str(pd.Timestamp.fromordinal(engine(tour).last_day).date()),
                                         "generated_at": datetime.now(timezone.utc).isoformat(),
                                         "fixture_source": "espn", "fixture_updated_at": str(r.updated_at)}))
                    .returning(schema.predictions.c.id)).scalar_one()
                if shadows:
                    from ace.learning.live_gate import store_shadows
                    store_shadows(conn, pred_id, {v: p[i] for v, p in shadows.items()})
                n += 1
    log_event("predict", "upcoming", {"new_predictions": n})
    log.info("stored %d new predictions", n)
    return n


def predict_matchup(tour: str, p1_id: int, p2_id: int, surface: str = "Hard", best_of: int = 3,
                    level_group: str = "tour", indoor: bool = False, tournament: str | None = None,
                    round_: str = "R32") -> dict:
    """Ad-hoc 'what if' prediction (not stored in the ledger)."""
    fx = {"p1_id": p1_id, "p2_id": p2_id, "surface": surface, "best_of": best_of, "level_group": level_group,
          "indoor": indoor, "tournament": tournament, "round": round_, "date": date.today()}
    df = build_rows(tour, [fx])
    vid, sc = score(tour, df)
    a = analyse(0, sc, (_name(p1_id), _name(p2_id)), fx)
    a["components"] = jsonable(sc["components"].iloc[0].to_dict() | {"ensemble": a["probability"]})
    a["model_version_id"] = vid
    a["data_as_of"] = sc["data_as_of"]
    a["p1"] = {"id": p1_id, "name": _name(p1_id)}
    a["p2"] = {"id": p2_id, "name": _name(p2_id)}
    a["generated_at"] = datetime.now(timezone.utc).isoformat()
    return jsonable(a)
