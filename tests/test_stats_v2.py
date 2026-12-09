"""L9 — stats v2 : cadres de régression, Dimson, MDE, Chow, sans look-ahead des contrôles."""
import numpy as np
import pandas as pd
import pytest
from conftest import need

from src import stats as S
from src import stats_v2 as V


@pytest.fixture(scope="module")
def panel() -> pd.DataFrame:
    need(S.P.PANEL_PATH)
    return S.load_panel()


def test_mde_constant():
    assert V.Z_MDE == pytest.approx(2.8016, abs=1e-3)


def test_frame_lags_and_units(panel):
    f = V.build_frame(panel, "jour")
    np.testing.assert_allclose(f["r_brent"].dropna().values, (panel["r_brent"] * 100).dropna().values)
    pd.testing.assert_series_equal(f["r_brent_l1"], f["r_brent"].shift(1), check_names=False)
    # contrôles US = Δ du niveau décalé (bp), jamais la valeur du jour même
    np.testing.assert_allclose(f["dus_10y"].dropna().values, panel["d_us_be10y_l1"].dropna().values)
    assert (f["r_brent_pos"] + f["r_brent_neg"] - f["r_brent"]).abs().max() < 1e-12


def test_weekly_frame_is_wfri(panel):
    w = V.build_frame(panel, "hebdo")
    assert (w.index.day_of_week == 4).all()
    lv = panel["be_10y"].resample("W-FRI").last()
    np.testing.assert_allclose(w["dbe_10y"].dropna().values, (lv.diff() * 100).dropna().values)


def test_dimson_sum_recovers_truth():
    rng = np.random.default_rng(1)
    n = 3000
    idx = pd.bdate_range("2015-01-01", periods=n)
    x = pd.Series(rng.normal(size=n), index=idx)
    y = 0.1 * x + 0.2 * x.shift(1) + rng.normal(scale=0.5, size=n)
    df = pd.DataFrame({"y": y, "x": x, "x_l1": x.shift(1)})
    m, _ = V.ols(df, "y", ["x", "x_l1"], 5)
    lc = V.lincomb(m, ["x", "x_l1"])
    assert lc["b"] == pytest.approx(0.3, abs=0.05)
    assert lc["se"] > 0


def test_chow_detects_break():
    rng = np.random.default_rng(2)
    idx = pd.bdate_range("2016-01-01", "2026-06-30")
    x = pd.Series(rng.normal(size=len(idx)), index=idx)
    beta = np.where((idx >= "2021-01-01") & (idx <= "2023-12-31"), 1.0, 0.2)
    y = beta * x + rng.normal(scale=0.5, size=len(idx))
    df = pd.DataFrame({"y": y, "x": x})
    assert V.chow(df, "y", ["x"], ["x"], 5)["p_brent"] < 0.001
    y0 = 0.2 * x + rng.normal(scale=0.5, size=len(idx))
    assert V.chow(pd.DataFrame({"y": y0, "x": x}), "y", ["x"], ["x"], 5)["p_brent"] > 0.01


def test_specs_report_all(panel):
    ids = [s["id"] for s in V.specs("10y", "jour")]
    for want in ("v1", "dimson", "ctl", "dimson_ctl", "h2", "dimson_ctl_w"):
        assert want in ids
    f = V.build_frame(panel, "hebdo")
    r = V.run_spec(f, "10y", V.specs("10y", "hebdo")[0], "hebdo")
    # réplication de la v1 (0,38 bp par % en hebdo, régression jointe depuis 2017-10-23)
    assert r["brent"]["b"] == pytest.approx(0.38, abs=0.02)
