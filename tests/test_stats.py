"""Johansen : la trace égale un calcul indépendant, y compris quand le VAR est d'ordre 1."""
import numpy as np
import pandas as pd
import pytest
from scipy.linalg import eigvalsh

from src import stats as S


def reference_trace(x: np.ndarray, k: int) -> np.ndarray:
    """Valeurs propres généralisées : Δx_t sur x_{t−1}, constante et k différences retardées éliminées."""
    dx = np.diff(x, axis=0)
    n = len(dx) - k
    controls = np.column_stack([np.ones(n)] + [dx[k - i:len(dx) - i] for i in range(1, k + 1)])
    a = np.column_stack([x[k:-1], dx[k:]])
    z, y = np.hsplit(a - controls @ np.linalg.lstsq(controls, a, rcond=None)[0], 2)
    roots = eigvalsh(z.T @ y @ np.linalg.solve(y.T @ y, y.T @ z), z.T @ z)
    return -n * np.log1p(-roots).cumsum()[::-1]


@pytest.mark.parametrize(("ar", "cols", "order", "rank"), [(0.0, 2, 1, 1), (0.0, 3, 1, 0), (0.5, 2, 2, 1)])
def test_johansen_trace_matches_independent_calculation(ar, cols, order, rank):
    dx = np.random.default_rng(2).normal(size=(520, cols))
    for t in range(1, len(dx)):
        dx[t] += ar * dx[t - 1]
    x = dx.cumsum(axis=0)
    j = S.johansen_test(pd.DataFrame(x), maxlags=10)
    assert j["lags_var"] == order
    np.testing.assert_allclose(j["trace"], reference_trace(x, order - 1), rtol=1e-9)
    assert j["rank95"] == rank
