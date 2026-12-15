import numpy as np
import pandas as pd

from ace.learning import live_gate


def test_shadow_scoring_reproduces_champion(db):
    """Scoring the champion's own bundle through the shadow path gives the published probability."""
    from ace.learning.registry import load_champion
    from ace.predict.service import build_rows, score
    from ace.db.session import read_sql
    m = read_sql("""SELECT winner_id, loser_id FROM matches WHERE tour='atp'
                    ORDER BY match_date DESC LIMIT 3""")
    fx = [{"p1_id": int(r.winner_id), "p2_id": int(r.loser_id), "surface": "Hard", "best_of": 3,
           "level_group": "masters", "indoor": False, "tournament": "Miami Masters", "round": "R32",
           "date": pd.Timestamp.today().date()} for r in m.itertuples()]
    df = build_rows("atp", fx)
    vid, sc = score("atp", df)
    _, bundle = load_champion("atp")
    np.testing.assert_allclose(live_gate.ensemble_prob(bundle, sc["df"]), sc["ensemble"], atol=1e-12)


def _fake(n, p_champ, p_shadow, seed=1):
    rng = np.random.default_rng(seed)
    y = (rng.random(n) < 0.6).astype(int)
    return pd.DataFrame({"tour": "atp", "champ_id": 1, "shadow_id": 9, "p_champ": p_champ, "p_shadow": p_shadow,
                         "outcome": y})


def test_gate_needs_clear_evidence(monkeypatch):
    # identical forecasts: never a promotion
    monkeypatch.setattr(live_gate, "read_sql", lambda *a, **k: _fake(1000, 0.6, 0.6))
    r = live_gate.report()[0]
    assert r["n"] == 1000 and abs(r["diff"]) < 1e-12
    # better shadow (true rate 0.6, shadow says 0.6, champion says 0.4) on few matches: reported, not enough n
    monkeypatch.setattr(live_gate, "read_sql", lambda *a, **k: _fake(100, 0.4, 0.6))
    r = live_gate.report()[0]
    assert r["diff"] < 0 and r["n"] < live_gate.MIN_LIVE_N
    # clearly better on many matches: CI excludes zero
    monkeypatch.setattr(live_gate, "read_sql", lambda *a, **k: _fake(2000, 0.4, 0.6))
    r = live_gate.report()[0]
    assert r["diff"] < -live_gate.LIVE_MARGIN and r["ci95"][1] < 0
