"""Every design-matrix column must be exactly symmetric or antisymmetric under swapping players."""
import numpy as np
import pandas as pd
import pytest

from ace.models.features import build_matrix, markov_probs, swap


@pytest.fixture(scope="module")
def sample():
    from ace.features.dataset import artifact_dir
    p = artifact_dir() / "features_atp.parquet"
    if not p.exists():
        pytest.skip("features not built")
    f = pd.read_parquet(p).sample(3000, random_state=0).reset_index(drop=True)
    f["markov_p1"] = markov_probs(f)
    return f


def test_design_matrix_symmetry(sample):
    X = build_matrix(sample)
    Xs = build_matrix(swap(sample))
    anti = {"markov_logit", "d_blend", "d_serve_prob"}
    for c in X.columns:
        a, b = X[c].to_numpy(float), Xs[c].to_numpy(float)
        ok = np.isfinite(a) & np.isfinite(b)
        is_sym = np.allclose(a[ok], b[ok], atol=1e-9)
        is_anti = np.allclose(a[ok], -b[ok], atol=1e-9)
        assert is_sym or is_anti, f"{c} is neither symmetric nor antisymmetric under swap"
        if c in anti:
            assert is_anti and np.abs(a[ok]).max() > 0, f"{c} must be antisymmetric"


def test_bayes_model_is_symmetric(sample):
    from ace.models.library import BayesianLogisticModel
    m = BayesianLogisticModel().fit(sample.iloc[:2000])
    te = sample.iloc[2000:]
    assert np.allclose(m.predict(te) + m.predict(swap(te)), 1, atol=1e-9)
