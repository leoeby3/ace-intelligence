"""Hierarchical Markov model of a tennis match (point -> game -> tiebreak -> set -> match).

Given p_a = P(A wins a point on A's serve) and p_b = P(B wins a point on B's serve)
we compute exact probabilities by dynamic programming (no simulation noise), plus a
vectorised Monte Carlo simulator used for validation and for distributions.
"""
from __future__ import annotations

import numpy as np


def game_prob(p):
    """P(server holds) with deuce, standard closed form (scalar or array)."""
    q = 1 - p
    deuce = p * p / (1 - 2 * p * q)
    return p ** 4 * (1 + 4 * q + 10 * q * q) + 20 * (p ** 3) * (q ** 3) * deuce


def tiebreak_prob(pa, pb, target: int = 7):
    """P(A wins a tiebreak) where A serves the first point. Vectorised.

    DP up to 6-6; from 6-6 each further pair of points has one serve by each
    player, so P(A wins from deuce) = u / (u + v), u = pa(1-pb), v = (1-pa)pb.
    """
    pa = np.asarray(pa, dtype=float)
    pb = np.asarray(pb, dtype=float)
    t = target - 1
    P = {(0, 0): np.ones_like(pa)}
    win = np.zeros_like(pa)
    for tot in range(0, 2 * t + 1):
        for a in range(0, tot + 1):
            b = tot - a
            pr = P.get((a, b))
            if pr is None:
                continue
            if a == t and b == t:
                u, v = pa * (1 - pb), (1 - pa) * pb
                win = win + pr * u / (u + v)
                continue
            server_a = ((tot + 1) // 2) % 2 == 0
            pw = pa if server_a else 1 - pb
            if a + 1 == target:
                win = win + pr * pw
            else:
                P[(a + 1, b)] = P.get((a + 1, b), 0) + pr * pw
            if b + 1 < target:
                P[(a, b + 1)] = P.get((a, b + 1), 0) + pr * (1 - pw)
    return win


def set_distribution(pa, pb, a_serves_first: bool = True) -> dict:
    """Distribution over final set scores (A's games, B's games) -> prob. Vectorised."""
    pa = np.asarray(pa, dtype=float)
    pb = np.asarray(pb, dtype=float)
    ha, hb = game_prob(pa), game_prob(pb)
    # tiebreak: the player who would serve game 13 serves first in the tiebreak (A if A served first)
    tb = tiebreak_prob(pa, pb) if a_serves_first else 1 - tiebreak_prob(pb, pa)
    dist: dict = {}
    P = {(0, 0): np.ones_like(pa)}
    for _ in range(13):
        nxt: dict = {}
        for (a, b), pr in P.items():
            if a == 6 and b == 6:
                dist[(7, 6)] = dist.get((7, 6), 0) + pr * tb
                dist[(6, 7)] = dist.get((6, 7), 0) + pr * (1 - tb)
                continue
            a_serving = ((a + b) % 2 == 0) == a_serves_first
            pw = ha if a_serving else 1 - hb
            for (na, nb), pp in (((a + 1, b), pw), ((a, b + 1), 1 - pw)):
                if (na >= 6 and na - nb >= 2) or (nb >= 6 and nb - na >= 2) or na == 7 or nb == 7:
                    dist[(na, nb)] = dist.get((na, nb), 0) + pr * pp
                else:
                    nxt[(na, nb)] = nxt.get((na, nb), 0) + pr * pp
        P = nxt
        if not P:
            break
    return dist


def _clip(x):
    return np.clip(np.asarray(x, dtype=float), 0.2, 0.97)


def match_arrays(pa, pb, best_of) -> dict:
    """Vectorised exact match quantities for arrays of serve probabilities."""
    from math import comb
    pa, pb = _clip(pa), _clip(pb)
    bo = np.broadcast_to(np.asarray(best_of), pa.shape)
    d1 = set_distribution(pa, pb, True)
    d2 = set_distribution(pa, pb, False)
    keys = set(d1) | set(d2)
    dist = {k: 0.5 * d1.get(k, 0) + 0.5 * d2.get(k, 0) for k in keys}
    s = sum(v for (a, b), v in dist.items() if a > b)
    exp_games_set = sum((a + b) * v for (a, b), v in dist.items())
    p_tb = dist.get((7, 6), 0) + dist.get((6, 7), 0)
    out = {"p_hold_a": game_prob(pa), "p_hold_b": game_prob(pb), "p_set_a": s,
           "p_tiebreak_in_set": p_tb, "exp_games_set": exp_games_set, "set_dist": dist}
    res = {}
    for b_ in (3, 5):
        need = (b_ + 1) // 2
        p_win = np.zeros_like(pa)
        sets = {}
        for k in range(need, b_ + 1):
            pak = comb(k - 1, need - 1) * s ** need * (1 - s) ** (k - need)
            pbk = comb(k - 1, need - 1) * (1 - s) ** need * s ** (k - need)
            p_win = p_win + pak
            sets[k] = pak + pbk
        res[b_] = (p_win, sets)
    out["p_match_a"] = np.where(bo == 5, res[5][0], res[3][0])
    out["expected_sets"] = np.where(bo == 5, sum(k * v for k, v in res[5][1].items()),
                                    sum(k * v for k, v in res[3][1].items()))
    out["p_straight_sets"] = np.where(bo == 5, res[5][1][3], res[3][1][2])
    out["p_decider"] = np.where(bo == 5, res[5][1][5], res[3][1][3])
    out["expected_games"] = out["expected_sets"] * exp_games_set
    out["_sets"] = res
    return out


def match_summary(pa: float, pb: float, best_of: int = 3) -> dict:
    """Exact match-level probabilities + derived quantities for one match."""
    o = match_arrays(np.array([pa]), np.array([pb]), np.array([best_of]))
    sets = o["_sets"][5 if best_of == 5 else 3][1]
    return {
        "p_hold_a": float(o["p_hold_a"][0]), "p_hold_b": float(o["p_hold_b"][0]),
        "p_set_a": float(o["p_set_a"][0]), "p_match_a": float(o["p_match_a"][0]),
        "sets_dist": {k: float(v[0]) for k, v in sets.items()},
        "expected_sets": float(o["expected_sets"][0]), "p_straight_sets": float(o["p_straight_sets"][0]),
        "p_decider": float(o["p_decider"][0]), "expected_games": float(o["expected_games"][0]),
        "p_tiebreak_in_set": float(o["p_tiebreak_in_set"][0]),
        "set_score_dist": {f"{a}-{b}": float(v[0]) for (a, b), v in sorted(o["set_dist"].items())},
    }


def match_prob(pa, pb, best_of=3):
    o = match_arrays(np.atleast_1d(pa), np.atleast_1d(pb), np.atleast_1d(best_of))
    r = o["p_match_a"]
    return float(r[0]) if np.ndim(pa) == 0 else r


def simulate_match(pa: float, pb: float, best_of: int = 3, n: int = 20000,
                   seed: int = 0) -> dict:
    """Monte Carlo point-level simulation (validation + distribution of total games)."""
    rng = np.random.default_rng(seed)
    need = (best_of + 1) // 2
    wins = 0
    games_total = np.zeros(n)
    sets_played = np.zeros(n)
    for i in range(n):
        sa = sb = 0
        a_first = True
        g_tot = 0
        while sa < need and sb < need:
            ga = gb = 0
            serving_a = a_first
            while True:
                if ga == 6 and gb == 6:
                    ta = tb_ = 0
                    k = 0
                    while not ((ta >= 7 or tb_ >= 7) and abs(ta - tb_) >= 2):
                        srv_a = (((k + 1) // 2) % 2 == 0) == serving_a
                        if rng.random() < (pa if srv_a else 1 - pb):
                            ta += 1
                        else:
                            tb_ += 1
                        k += 1
                    if ta > tb_:
                        ga += 1
                    else:
                        gb += 1
                    break
                p = pa if serving_a else pb
                x = y = 0
                while not ((x >= 4 or y >= 4) and abs(x - y) >= 2):
                    if rng.random() < p:
                        x += 1
                    else:
                        y += 1
                a_won = (x > y) == serving_a
                if a_won:
                    ga += 1
                else:
                    gb += 1
                serving_a = not serving_a
                if (ga >= 6 or gb >= 6) and abs(ga - gb) >= 2:
                    break
                if ga == 7 or gb == 7:
                    break
            g_tot += ga + gb
            if ga > gb:
                sa += 1
            else:
                sb += 1
            a_first = not a_first if (ga + gb) % 2 == 1 else a_first
        wins += sa > sb
        games_total[i] = g_tot
        sets_played[i] = sa + sb
    return {"p_match_a": wins / n, "expected_games": games_total.mean(),
            "expected_sets": sets_played.mean(), "games_p10_p90": np.percentile(games_total, [10, 90]).tolist()}
