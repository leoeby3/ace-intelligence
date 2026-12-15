import numpy as np

from ace.models.markov import game_prob, match_prob, match_summary, simulate_match


def test_game_prob_known_values():
    assert abs(float(game_prob(0.5)) - 0.5) < 1e-12
    # classic closed form value for p=0.6
    assert abs(float(game_prob(0.6)) - 0.735729) < 1e-5


def test_symmetry_and_monotonicity():
    assert abs(match_prob(0.62, 0.62, 3) - 0.5) < 1e-9
    a = match_prob(0.65, 0.62, 3)
    assert abs(a + match_prob(0.62, 0.65, 3) - 1) < 1e-9
    # best-of-5 amplifies the stronger player's edge
    assert match_prob(0.65, 0.62, 5) > a > 0.5


def test_vectorised_matches_scalar():
    pa, pb, bo = np.array([0.6, 0.7, 0.55]), np.array([0.62, 0.6, 0.66]), np.array([3, 5, 3])
    v = match_prob(pa, pb, bo)
    for i in range(3):
        assert abs(v[i] - match_prob(float(pa[i]), float(pb[i]), int(bo[i]))) < 1e-12


def test_exact_model_agrees_with_monte_carlo():
    exact = match_summary(0.66, 0.61, 3)
    mc = simulate_match(0.66, 0.61, 3, n=20000, seed=1)
    se = np.sqrt(exact["p_match_a"] * (1 - exact["p_match_a"]) / 20000)
    assert abs(mc["p_match_a"] - exact["p_match_a"]) < 4 * se
    assert abs(sum(exact["sets_dist"].values()) - 1) < 1e-9
