"""Point-in-time guarantees of the feature engine on real data.

A match's pre-match feature row must not change when
  (a) any later match is removed (no look-ahead), or
  (b) the match's own score, statistics and duration are blanked (no same-match leakage).
"""
import numpy as np
import pandas as pd
import pytest

from ace.db.session import read_sql
from ace.features.engine import run_engine

STAT_COLS = ["w_ace", "w_df", "w_svpt", "w_1stIn", "w_1stWon", "w_2ndWon", "w_SvGms", "w_bpSaved", "w_bpFaced",
             "l_ace", "l_df", "l_svpt", "l_1stIn", "l_1stWon", "l_2ndWon", "l_SvGms", "l_bpSaved", "l_bpFaced"]


def _feature_cols(row: pd.Series) -> list[str]:
    drop = {"y", "score", "outcome_type", "market_p1", "match_date"}
    return [c for c in row.index if c not in drop]


def _same(a: pd.Series, b: pd.Series) -> bool:
    for c in _feature_cols(a):
        x, y = a[c], b[c]
        if isinstance(x, (float, np.floating)) or isinstance(y, (float, np.floating)):
            if not (pd.isna(x) and pd.isna(y)) and not np.isclose(x, y, rtol=0, atol=1e-12):
                return False
        elif x != y:
            return False
    return True


@pytest.fixture(scope="module")
def matches(db):
    m = read_sql("SELECT * FROM matches WHERE tour = 'atp' AND match_date BETWEEN '2023-01-01' AND '2023-06-30' "
                 "ORDER BY seq")
    m["match_date"] = pd.to_datetime(m["match_date"])
    return m.reset_index(drop=True)


def test_no_lookahead_and_no_same_match_leakage(matches):
    _, full = run_engine(matches, "atp")
    full = full.set_index("match_id")
    main_idx = matches.index[matches["is_tour_main"] & (matches["outcome_type"] == "complete")
                             & matches["w_svpt"].notna()]
    rng = np.random.default_rng(3)
    for k in rng.choice(main_idx[main_idx > 200], size=4, replace=False):
        mid = int(matches.loc[k, "id"])
        # (a) truncate everything after match k
        _, trunc = run_engine(matches.iloc[: k + 1], "atp")
        assert _same(full.loc[mid], trunc.set_index("match_id").loc[mid]), f"look-ahead in match {mid}"
        # (b) blank match k's own score/stats/duration
        blank = matches.copy()
        blank.loc[k, STAT_COLS + ["minutes"]] = np.nan
        blank.loc[k, "score"] = None
        _, b = run_engine(blank.iloc[: k + 1], "atp")
        assert _same(full.loc[mid], b.set_index("match_id").loc[mid]), f"same-match leakage in {mid}"
    # and the result of match k *does* move the next ratings (sanity: engine is not inert)
    assert full["p1_elo"].nunique() > 50
