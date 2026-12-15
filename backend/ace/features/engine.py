"""Point-in-time feature engine.

One chronological pass over every match of a tour. For each match we first SNAPSHOT
both players' state (this is all the model may see), then UPDATE the state with the
result. The same engine object, after the pass, produces features for future
fixtures — so historical and live features are computed by identical code.

Rating systems maintained online:
  * Elo (FiveThirtyEight-style decaying K), overall and per surface
  * WElo — Elo whose update is weighted by game share (Angelini, Candila & De Angelis 2022)
  * Glicko-1 with time-based rating-deviation inflation (Bayesian rating with uncertainty)
  * Opponent-adjusted serve / return point ratings (overall + surface, hierarchical
    shrinkage) feeding the point-level Markov model
"""
from __future__ import annotations

import math
from collections import deque
from dataclasses import dataclass, field
from datetime import date

import numpy as np
import pandas as pd

from ace.config import get_logger
from ace.processing.canonical import tourney_key
from ace.processing.score import parse_score

log = get_logger(__name__)

SURFACES = ("Hard", "Clay", "Grass")
HALF_LIFE_DAYS = 365.0
LAM = math.log(2) / HALF_LIFE_DAYS
Q = math.log(10) / 400

# indices into the decayed stat vector
ST = {k: i for i, k in enumerate([
    "w",            # weight of matches with stats
    "sv_pts", "sv_res",   # serve points, sum of (won - expected) on serve
    "rt_pts", "rt_res",   # return points, sum of (won - expected) on return
    "sv_won", "rt_won",
    "ace", "df", "first_in", "first_won", "second_pts", "second_won",
    "bp_faced", "bp_saved", "bp_chances", "bp_conv",
    "tpw", "tpw2",         # total-points-won fraction (and square) for volatility
])}
NST = len(ST)

PRIOR_PTS = 400.0      # pseudo serve points of shrinkage toward 0 (overall)
PRIOR_PTS_SURF = 250.0  # pseudo points shrinking surface estimate toward overall


@dataclass
class EloParams:
    k_num: float = 250.0
    k_offset: float = 5.0
    k_shape: float = 0.4
    surf_k_mult: float = 1.0
    ret_k_mult: float = 0.5
    slam_k_mult: float = 1.1
    low_level_k_mult: float = 1.0
    glicko_c: float = 35.0
    glicko_rd0: float = 300.0
    welo_scale: float = 1.0 / 0.55


@dataclass
class PlayerState:
    elo: float = 1500.0
    n: int = 0
    selo: dict = field(default_factory=lambda: {s: 1500.0 for s in SURFACES})
    sn: dict = field(default_factory=lambda: {s: 0 for s in SURFACES})
    welo: float = 1500.0
    g_r: float = 1500.0
    g_rd: float = 300.0
    g_last: int | None = None   # ordinal day
    st: np.ndarray = field(default_factory=lambda: np.zeros(NST))
    st_s: dict = field(default_factory=lambda: {s: np.zeros(NST) for s in SURFACES})
    st_last: int | None = None
    tb: list = field(default_factory=lambda: [0.0, 0.0])    # decayed won, played
    dec: list = field(default_factory=lambda: [0.0, 0.0])
    fav: list = field(default_factory=lambda: [0.0, 0.0])   # sum residual, n as favourite
    dog: list = field(default_factory=lambda: [0.0, 0.0])
    agg_last: int | None = None
    recent: deque = field(default_factory=lambda: deque(maxlen=80))  # (day, won, exp, elo_after, minutes, tkey, ret_by_me)
    tour_main_n: int = 0
    last_tkey: str | None = None
    rank: float = np.nan
    rank_points: float = np.nan


def _minutes_in(recent, day: int, window: int) -> float:
    ms = [r[4] for r in recent if day - r[0] <= window]
    if any(m != m for m in ms):
        return float("nan")
    return float(sum(ms))


def k_factor(n: int, p: EloParams) -> float:
    return p.k_num / ((n + p.k_offset) ** p.k_shape)


def elo_prob(ra: float, rb: float) -> float:
    return 1.0 / (1.0 + 10 ** ((rb - ra) / 400.0))


def _g(rd: float) -> float:
    return 1.0 / math.sqrt(1.0 + 3.0 * Q * Q * rd * rd / (math.pi ** 2))


def glicko_prob(ra: float, rda: float, rb: float, rdb: float) -> float:
    return 1.0 / (1.0 + 10 ** (-_g(math.sqrt(rda * rda + rdb * rdb)) * (ra - rb) / 400.0))


class FeatureEngine:
    def __init__(self, tour: str, params: EloParams | None = None):
        self.tour = tour
        self.p = params or EloParams()
        self.players: dict[int, PlayerState] = {}
        self.h2h: dict[tuple[int, int], list] = {}   # (a<b) -> [a_wins, b_wins, resid_for_a, {surface: [aw, bw]}]
        self.surf_avg = {s: [0.62 * 2000, 2000.0] for s in SURFACES}  # decayed spw sum, pts
        self.surf_avg_last: dict[str, int] = {}
        self.tspeed: dict[str, list] = {}  # tourney key -> [sum spw residual, pts, last_day]
        self.last_day: int = 0
        self.n_processed = 0

    # ------------------------------------------------------------------ helpers
    def ps(self, pid: int) -> PlayerState:
        st = self.players.get(pid)
        if st is None:
            st = PlayerState(g_rd=self.p.glicko_rd0)
            self.players[pid] = st
        return st

    @staticmethod
    def _decay(days: float) -> float:
        return math.exp(-LAM * max(days, 0.0))

    def _decay_player(self, s: PlayerState, day: int) -> None:
        if s.st_last is not None and day > s.st_last:
            f = self._decay(day - s.st_last)
            s.st *= f
            for v in s.st_s.values():
                v *= f
        s.st_last = day if s.st_last is None else max(s.st_last, day)
        if s.agg_last is not None and day > s.agg_last:
            f = self._decay(day - s.agg_last)
            for lst in (s.tb, s.dec, s.fav, s.dog):
                lst[0] *= f
                lst[1] *= f
        s.agg_last = day if s.agg_last is None else max(s.agg_last, day)

    def surface_spw(self, surface: str, day: int) -> float:
        a = self.surf_avg[surface]
        return a[0] / a[1]

    def speed_index(self, tkey: str) -> tuple[float, float]:
        t = self.tspeed.get(tkey)
        if not t:
            return 0.0, 0.0
        return t[0] / (t[1] + 1500.0), t[1]

    def serve_return(self, s: PlayerState, surface: str, day: int) -> tuple[float, float, float, float]:
        """Opponent-adjusted serve/return point ratings (shrunk), overall and surface."""
        f = self._decay(day - s.st_last) if s.st_last is not None else 1.0
        o = s.st * f
        sv = o[ST["sv_res"]] / (o[ST["sv_pts"]] + PRIOR_PTS)
        rt = o[ST["rt_res"]] / (o[ST["rt_pts"]] + PRIOR_PTS)
        os_ = s.st_s[surface] * f
        sv_s = (os_[ST["sv_res"]] + PRIOR_PTS_SURF * sv) / (os_[ST["sv_pts"]] + PRIOR_PTS_SURF)
        rt_s = (os_[ST["rt_res"]] + PRIOR_PTS_SURF * rt) / (os_[ST["rt_pts"]] + PRIOR_PTS_SURF)
        return sv, rt, sv_s, rt_s

    def serve_prob(self, a: PlayerState, b: PlayerState, surface: str, tkey: str, day: int) -> float:
        _, _, sva, _ = self.serve_return(a, surface, day)
        _, _, _, rtb = self.serve_return(b, surface, day)
        sp, _ = self.speed_index(tkey)
        return float(min(0.93, max(0.30, self.surface_spw(surface, day) + sp + sva - rtb)))

    # ------------------------------------------------------------- snapshots
    def player_features(self, pid: int, surface: str, day: int, tkey: str,
                        opp_elo: float | None = None) -> dict:
        s = self.ps(pid)
        f = self._decay(day - s.st_last) if s.st_last is not None else 1.0
        o = s.st * f
        sv, rt, sv_s, rt_s = self.serve_return(s, surface, day)

        def rate(num: str, den: str, prior: float, k: float = 30.0) -> float:
            return float((o[ST[num]] + prior * k) / (o[ST[den]] + k))

        sv_pts = o[ST["sv_pts"]]
        w = o[ST["w"]]
        tpw_mean = o[ST["tpw"]] / w if w > 0.5 else 0.5
        tpw_var = (o[ST["tpw2"]] / w - tpw_mean ** 2) if w > 2 else np.nan
        recent = [r for r in s.recent if r[0] <= day]
        last10 = recent[-10:]
        d90 = [r for r in recent if day - r[0] <= 90]
        d365 = [r for r in recent if day - r[0] <= 365]
        elo_90_ago = next((r[3] for r in reversed(recent) if day - r[0] > 90), None)
        last = recent[-1] if recent else None
        fa = self._decay(day - s.agg_last) if s.agg_last is not None else 1.0
        tb_rate = (s.tb[0] * fa + 0.5 * 4) / (s.tb[1] * fa + 4)
        dec_rate = (s.dec[0] * fa + 0.5 * 4) / (s.dec[1] * fa + 4)
        return {
            "elo": s.elo, "elo_n": s.n, "selo": s.selo[surface], "selo_n": s.sn[surface],
            "welo": s.welo,
            "g_r": s.g_r, "g_rd": self._rd_now(s, day),
            "sv_rel": sv, "rt_rel": rt, "sv_rel_s": sv_s, "rt_rel_s": rt_s,
            "sv_pts": float(sv_pts), "stat_w": float(w),
            "ace_rate": rate("ace", "sv_pts", 0.07), "df_rate": rate("df", "sv_pts", 0.035),
            "first_in": rate("first_in", "sv_pts", 0.61), "first_won": rate("first_won", "first_in", 0.72),
            "second_won": rate("second_won", "second_pts", 0.51),
            "bp_saved": rate("bp_saved", "bp_faced", 0.60, 20), "bp_conv": rate("bp_conv", "bp_chances", 0.40, 20),
            "tpw": float(tpw_mean), "tpw_vol": float(math.sqrt(tpw_var)) if tpw_var == tpw_var and tpw_var > 0 else np.nan,
            "tb_rate": tb_rate, "tb_n": s.tb[1] * fa, "dec_rate": dec_rate, "dec_n": s.dec[1] * fa,
            "fav_poe": s.fav[0] * fa / (s.fav[1] * fa + 5), "dog_poe": s.dog[0] * fa / (s.dog[1] * fa + 5),
            "form10": float(np.mean([r[1] for r in last10])) if last10 else np.nan,
            "n10": len(last10),
            "poe90": float(sum(r[1] - r[2] for r in d90)), "n90": len(d90),
            "poe365": float(sum(r[1] - r[2] for r in d365)), "n365": len(d365),
            "elo_delta90": (s.elo - elo_90_ago) if elo_90_ago is not None else 0.0,
            "days_since": (day - last[0]) if last else 999,
            "m7": sum(1 for r in recent if day - r[0] <= 7),
            "m14": sum(1 for r in recent if day - r[0] <= 14),
            "m30": sum(1 for r in recent if day - r[0] <= 30),
            # minutes played: unknown (NaN) if any match in the window lacks a duration, so that a
            # change in data coverage (e.g. WTA durations only from 2016) is not read as "rested"
            "min3": _minutes_in(recent, day, 3),
            "min7": _minutes_in(recent, day, 7),
            "prev_min_same_event": (float(last[4]) if last[4] == last[4] else np.nan)
            if (last and last[5] == tkey) else 0.0,
            "ret_recent": 1.0 if (last and last[6] and day - last[0] <= 30) else 0.0,
            "tour_main_n": s.tour_main_n,
        }

    def _rd_now(self, s: PlayerState, day: int) -> float:
        if s.g_last is None:
            return s.g_rd
        t = max(day - s.g_last, 0) / 30.0
        return min(self.p.glicko_rd0, math.sqrt(s.g_rd ** 2 + self.p.glicko_c ** 2 * t))

    def pair_features(self, a: int, b: int, surface: str, day: int) -> dict:
        key = (a, b) if a < b else (b, a)
        h = self.h2h.get(key)
        if not h:
            return {"h2h_n": 0, "h2h_a_wins": 0, "h2h_resid": 0.0, "h2h_s_n": 0, "h2h_s_a_wins": 0}
        aw, bw, resid, surf = h
        if a != key[0]:
            aw, bw, resid = bw, aw, -resid
        sa, sb = surf.get(surface, [0, 0])
        if a != key[0]:
            sa, sb = sb, sa
        return {"h2h_n": aw + bw, "h2h_a_wins": aw, "h2h_resid": resid, "h2h_s_n": sa + sb, "h2h_s_a_wins": sa}

    def match_row(self, p1: int, p2: int, *, surface: str, day: int, tkey: str, best_of: int,
                  level_group: str, round_: str, round_order: float, indoor: bool) -> dict:
        """Pre-match feature snapshot for p1 vs p2 (identical for history and live use)."""
        f1 = self.player_features(p1, surface, day, tkey)
        f2 = self.player_features(p2, surface, day, tkey)
        pr = self.pair_features(p1, p2, surface, day)
        s1, s2 = self.ps(p1), self.ps(p2)
        sp, sp_n = self.speed_index(tkey)
        row = {
            "surface": surface, "indoor": bool(indoor), "level_group": level_group,
            "best_of": int(best_of), "round": round_, "round_order": float(round_order),
            "p1_id": int(p1), "p2_id": int(p2),
            "speed_idx": sp, "speed_n": sp_n, "surf_spw": self.surface_spw(surface, day),
            "p1_serve_prob": self.serve_prob(s1, s2, surface, tkey, day),
            "p2_serve_prob": self.serve_prob(s2, s1, surface, tkey, day),
        }
        row.update(flatten("p1_", f1))
        row.update(flatten("p2_", f2))
        row.update(pr)
        return row

    # ------------------------------------------------------------------ update
    def update(self, w: int, l: int, *, day: int, surface: str, level_group: str, best_of: int,
               score: str | None, outcome: str, minutes: float, tkey: str, is_tour_main: bool,
               stats: dict | None, w_rank: float = np.nan, l_rank: float = np.nan,
               w_rank_points: float = np.nan, l_rank_points: float = np.nan) -> dict:
        """Apply the result of a played match. Returns pre-match probabilities used."""
        if outcome == "wo":
            return {}
        sw, sl = self.ps(w), self.ps(l)
        p = self.p
        ps_ = parse_score(score)
        self._decay_player(sw, day)
        self._decay_player(sl, day)
        mult = p.ret_k_mult if outcome in ("ret", "def") else 1.0
        if level_group == "slam":
            mult *= p.slam_k_mult
        elif level_group in ("itf", "challenger", "qual"):
            mult *= p.low_level_k_mult

        # Elo overall
        e = elo_prob(sw.elo, sl.elo)
        kw, kl = k_factor(sw.n, p) * mult, k_factor(sl.n, p) * mult
        sw.elo += kw * (1 - e)
        sl.elo -= kl * (1 - e)
        # surface Elo
        es = elo_prob(sw.selo[surface], sl.selo[surface])
        sw.selo[surface] += k_factor(sw.sn[surface], p) * mult * p.surf_k_mult * (1 - es)
        sl.selo[surface] -= k_factor(sl.sn[surface], p) * mult * p.surf_k_mult * (1 - es)
        # WElo (game-share weighted)
        ew = elo_prob(sw.welo, sl.welo)
        gw, gl = ps_.games_w, ps_.games_l
        share = gw / (gw + gl) if (gw + gl) > 0 else 0.55
        sw.welo += kw * (1 - ew) * share * p.welo_scale
        sl.welo -= kl * (1 - ew) * share * p.welo_scale
        # Glicko-1
        for me, op, res in ((sw, sl, 1.0), (sl, sw, 0.0)):
            me._rd_tmp = self._rd_now(me, day)  # type: ignore[attr-defined]
        rw, rl = sw.g_r, sl.g_r
        for me, op, res, r_op in ((sw, sl, 1.0, rl), (sl, sw, 0.0, rw)):
            rd, rd_op = me._rd_tmp, op._rd_tmp  # type: ignore[attr-defined]
            gg = _g(rd_op)
            E = 1.0 / (1.0 + 10 ** (-gg * (me.g_r - r_op) / 400.0))
            d2 = 1.0 / (Q * Q * gg * gg * E * (1 - E) + 1e-12)
            denom = 1.0 / (rd * rd) + 1.0 / d2
            me.g_r = me.g_r + (Q / denom) * gg * (res - E) * (mult if mult < 1 else 1.0)
            me.g_rd = max(30.0, math.sqrt(1.0 / denom))
            me.g_last = day

        # serve / return stats (opponent adjusted)
        if stats is not None:
            self._update_stats(sw, sl, stats, surface, tkey, day, winner_side=True)
        # tiebreaks / deciding sets / fav-dog residuals
        for t in ps_.tiebreaks:
            sw.tb[1] += 1
            sl.tb[1] += 1
            if t > 0:
                sw.tb[0] += 1
            else:
                sl.tb[0] += 1
        if ps_.went_distance(best_of):
            for s_ in (sw, sl):
                s_.dec[1] += 1
            sw.dec[0] += 1
        fav_w = e >= 0.5
        (sw.fav if fav_w else sw.dog)[0] += 1 - e
        (sw.fav if fav_w else sw.dog)[1] += 1
        (sl.dog if fav_w else sl.fav)[0] += 0 - (1 - e)
        (sl.dog if fav_w else sl.fav)[1] += 1

        # h2h
        key = (w, l) if w < l else (l, w)
        h = self.h2h.setdefault(key, [0, 0, 0.0, {}])
        sh = h[3].setdefault(surface, [0, 0])
        if key[0] == w:
            h[0] += 1
            h[2] += 1 - e
            sh[0] += 1
        else:
            h[1] += 1
            h[2] -= 1 - e
            sh[1] += 1

        ret_by_loser = outcome in ("ret", "def")
        sw.recent.append((day, 1, e, sw.elo, minutes, tkey, False))
        sl.recent.append((day, 0, 1 - e, sl.elo, minutes, tkey, ret_by_loser))
        sw.n += 1
        sl.n += 1
        sw.sn[surface] += 1
        sl.sn[surface] += 1
        if is_tour_main:
            sw.tour_main_n += 1
            sl.tour_main_n += 1
        for s_, rk, rp in ((sw, w_rank, w_rank_points), (sl, l_rank, l_rank_points)):
            if rk == rk:
                s_.rank, s_.rank_points = rk, rp
        self.last_day = max(self.last_day, day)
        self.n_processed += 1
        return {"elo": e, "selo": es, "welo": ew}

    def _update_stats(self, sw: PlayerState, sl: PlayerState, st: dict, surface: str,
                      tkey: str, day: int, winner_side: bool) -> None:
        avg = self.surface_spw(surface, day)
        sp, _ = self.speed_index(tkey)
        base = avg + sp
        for me, op, m, o in ((sw, sl, "w", "l"), (sl, sw, "l", "w")):
            svpt, opt = st[f"{m}_svpt"], st[f"{o}_svpt"]
            sv_won = st[f"{m}_1stWon"] + st[f"{m}_2ndWon"]
            rt_won = opt - (st[f"{o}_1stWon"] + st[f"{o}_2ndWon"])
            _, _, _, op_rt = self.serve_return(op, surface, day)
            _, _, op_sv, _ = self.serve_return(op, surface, day)
            exp_sv = base - op_rt
            exp_rt = (1 - base) - op_sv
            v = np.zeros(NST)
            v[ST["w"]] = 1.0
            v[ST["sv_pts"]] = svpt
            v[ST["sv_res"]] = sv_won - exp_sv * svpt
            v[ST["rt_pts"]] = opt
            v[ST["rt_res"]] = rt_won - exp_rt * opt
            v[ST["sv_won"]] = sv_won
            v[ST["rt_won"]] = rt_won
            v[ST["ace"]] = st[f"{m}_ace"]
            v[ST["df"]] = st[f"{m}_df"]
            v[ST["first_in"]] = st[f"{m}_1stIn"]
            v[ST["first_won"]] = st[f"{m}_1stWon"]
            v[ST["second_pts"]] = svpt - st[f"{m}_1stIn"]
            v[ST["second_won"]] = st[f"{m}_2ndWon"]
            v[ST["bp_faced"]] = st[f"{m}_bpFaced"]
            v[ST["bp_saved"]] = st[f"{m}_bpSaved"]
            v[ST["bp_chances"]] = st[f"{o}_bpFaced"]
            v[ST["bp_conv"]] = st[f"{o}_bpFaced"] - st[f"{o}_bpSaved"]
            tpw = (sv_won + rt_won) / (svpt + opt)
            v[ST["tpw"]] = tpw
            v[ST["tpw2"]] = tpw * tpw
            me._pending = v  # type: ignore[attr-defined]
        for me in (sw, sl):
            me.st += me._pending  # type: ignore[attr-defined]
            me.st_s[surface] += me._pending  # type: ignore[attr-defined]
        # tour surface average & tournament speed index (serve dominance)
        tot_sv = st["w_svpt"] + st["l_svpt"]
        won_sv = st["w_1stWon"] + st["w_2ndWon"] + st["l_1stWon"] + st["l_2ndWon"]
        a = self.surf_avg[surface]
        last = self.surf_avg_last.get(surface, day)
        f = self._decay(day - last) if day > last else 1.0
        a[0] = a[0] * f + won_sv
        a[1] = a[1] * f + tot_sv
        self.surf_avg_last[surface] = day
        t = self.tspeed.setdefault(tkey, [0.0, 0.0, day])
        ft = math.exp(-math.log(2) / (3 * 365) * max(day - t[2], 0))  # 3-year half-life
        t[0] = t[0] * ft + (won_sv - avg * tot_sv)
        t[1] = t[1] * ft + tot_sv
        t[2] = day


# --------------------------------------------------------------------------------
def _stats_dict(r) -> dict | None:
    keys = ("svpt", "1stIn", "1stWon", "2ndWon", "ace", "df", "bpSaved", "bpFaced")
    d = {}
    for side in ("w", "l"):
        for k in keys:
            v = getattr(r, f"{side}_{k}")
            if v != v:
                return None
            d[f"{side}_{k}"] = float(v)
    if d["w_svpt"] < 10 or d["l_svpt"] < 10:
        return None
    return d


def flatten(prefix: str, d: dict) -> dict:
    return {f"{prefix}{k}": v for k, v in d.items()}


def run_engine(matches: pd.DataFrame, tour: str, params: EloParams | None = None,
               emit_for=None, history: list | None = None) -> tuple[FeatureEngine, pd.DataFrame]:
    """Run the engine over a tour's matches (must be sorted by seq).

    emit_for: boolean Series aligned with `matches`; snapshot rows are produced for True rows
    (default: tour-level main-draw matches).
    history: optional list collecting (match_id, player_id, day, surface, elo, selo, g_r, g_rd, won).
    """
    eng = FeatureEngine(tour, params)
    m = matches[matches["tour"] == tour]
    if emit_for is None:
        emit = m["is_tour_main"].to_numpy()
    else:
        emit = emit_for.loc[m.index].to_numpy()
    rows = []
    days = (pd.to_datetime(m["match_date"]).map(lambda d: d.toordinal())).to_numpy()
    tkeys = m["tourney_name"].map(tourney_key).to_numpy()
    for i, r in enumerate(m.itertuples(index=False)):
        day = int(days[i])
        surface = r.surface if r.surface in SURFACES else "Hard"
        tkey = tkeys[i]
        if emit[i] and r.outcome_type != "wo":
            # deterministic side randomisation: p1 is the winner for even match ids
            if int(r.id) % 2 == 0:
                p1, p2, y = r.winner_id, r.loser_id, 1
                r1, r2, rp1, rp2, a1, a2 = r.winner_rank, r.loser_rank, r.winner_rank_points, r.loser_rank_points, r.winner_age, r.loser_age
                mk = r.winner_close_prob if pd.notna(r.winner_close_prob) else np.nan
            else:
                p1, p2, y = r.loser_id, r.winner_id, 0
                r1, r2, rp1, rp2, a1, a2 = r.loser_rank, r.winner_rank, r.loser_rank_points, r.winner_rank_points, r.loser_age, r.winner_age
                mk = 1 - r.winner_close_prob if pd.notna(r.winner_close_prob) else np.nan
            row = eng.match_row(p1, p2, surface=surface, day=day, tkey=tkey, best_of=int(r.best_of),
                                level_group=r.level_group, round_=r.round, round_order=r.round_order,
                                indoor=r.indoor)
            row.update({
                "match_id": int(r.id), "seq": int(r.seq), "tour": tour, "match_date": r.match_date,
                "year": r.match_date.year, "tourney_name": r.tourney_name, "y": y,
                "p1_rank": r1, "p2_rank": r2, "p1_rank_points": rp1, "p2_rank_points": rp2,
                "p1_age": a1, "p2_age": a2, "market_p1": mk,
                "outcome_type": r.outcome_type, "score": r.score,
            })
            rows.append(row)
        res = eng.update(
            r.winner_id, r.loser_id, day=day, surface=surface, level_group=r.level_group,
            best_of=int(r.best_of), score=r.score, outcome=r.outcome_type, minutes=r.minutes,
            tkey=tkey, is_tour_main=bool(r.is_tour_main), stats=_stats_dict(r),
            w_rank=r.winner_rank, l_rank=r.loser_rank, w_rank_points=r.winner_rank_points,
            l_rank_points=r.loser_rank_points)
        if history is not None and res:
            sw, sl = eng.players[r.winner_id], eng.players[r.loser_id]
            history.append((int(r.id), int(r.winner_id), r.match_date, surface, sw.elo, sw.selo[surface], sw.g_r, sw.g_rd, True))
            history.append((int(r.id), int(r.loser_id), r.match_date, surface, sl.elo, sl.selo[surface], sl.g_r, sl.g_rd, False))
    log.info("engine[%s]: processed %d matches, emitted %d feature rows", tour, eng.n_processed, len(rows))
    return eng, pd.DataFrame(rows)


def day_of(d: date | pd.Timestamp) -> int:
    return pd.Timestamp(d).toordinal()
