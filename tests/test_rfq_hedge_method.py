"""Méthode RFQ : un titre à moins d'un an (classe 0, sans borne basse) garde la couverture B3."""
import numpy as np
import pandas as pd

from src import rfq_hedge as H
from src import rfq_hedge_method as M


def _rows(dates, rng):
    n = len(dates)
    df = pd.DataFrame({"date": dates, "end1": dates, "years": 0.99, "dv01": 0.01, "dv01_p": 0.01,
                       "dprice1": rng.normal(0, 0.01, n), "fund1": 0.0})
    for k in H.K:
        df[f"w_B3_{k}"] = 0.25
        df[f"fdv01_{k}"] = 0.02
        df[f"dF1_{k}"] = rng.normal(0, 0.01, n)
    return df


def test_bond_under_one_year_keeps_b3_hedge():
    rng = np.random.default_rng(0)
    hist = _rows(pd.bdate_range("2020-01-02", periods=M.MIN_N + 10), rng)
    ev = _rows([pd.Timestamp("2020-06-30")], rng)
    w = M.hedge(ev, hist)
    assert np.allclose(w, H.weights(ev, "B3"))
