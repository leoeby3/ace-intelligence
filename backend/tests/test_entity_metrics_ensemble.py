import numpy as np
import pandas as pd

from ace.backtest.metrics import calibration_curve, metrics
from ace.models.ensemble import StackingEnsemble
from ace.models.ensemble import CONTEXTS
from ace.processing.entity import internal_id, norm, parse_abbrev, sackmann_keys


def test_name_normalisation_and_abbrev_keys():
    assert norm("Félix Auger-Aliassime") == "felixaugeraliassime"
    last, ini = parse_abbrev("Auger-Aliassime F.")
    assert (last, ini) == ("augeraliassime", "f")
    assert f"{last}|{ini}" in sackmann_keys("Felix", "Auger-Aliassime")
    # multi-part surnames resolve on their first token too
    assert "dellien|h" in sackmann_keys("Hugo", "Dellien Velasco")


def test_internal_ids_do_not_collide_across_tours():
    assert internal_id("atp", 104925) != internal_id("wta", 104925)


def test_metrics_reference_values():
    y = np.array([1, 0, 1, 0])
    m = metrics(y, np.array([0.5, 0.5, 0.5, 0.5]))
    assert abs(m["log_loss"] - np.log(2)) < 1e-9
    assert abs(m["brier"] - 0.25) < 1e-12
    perfect = metrics(y, np.array([0.9, 0.1, 0.9, 0.1]))
    assert perfect["accuracy"] == 1.0 and perfect["auc"] == 1.0
    cal = calibration_curve(np.array([1, 0] * 50), np.full(100, 0.55))
    assert sum(b["n"] for b in cal) == 100


def test_stacking_ensemble_is_orientation_symmetric():
    rng = np.random.default_rng(0)
    n = 4000
    skill = rng.normal(size=n)
    y = (rng.random(n) < 1 / (1 + np.exp(-skill))).astype(int)
    P = pd.DataFrame({"a": 1 / (1 + np.exp(-(skill + rng.normal(0, .5, n)))),
                      "b": 1 / (1 + np.exp(-(0.5 * skill + rng.normal(0, .8, n))))})
    ctx = pd.DataFrame({k: rng.integers(0, 2, n).astype(float) for k in CONTEXTS})
    ens = StackingEnsemble(["a", "b"]).fit(P, ctx, y)
    p = ens.predict(P, ctx)
    p_swapped = ens.predict(1 - P, ctx)
    assert np.allclose(p + p_swapped, 1, atol=1e-9)  # P(A beats B) = 1 - P(B beats A)
    w = ens.weights()["base"]
    assert w["a"] > w["b"]  # the more informative model gets more weight
    assert metrics(y, p)["log_loss"] < metrics(y, P["b"])["log_loss"]
