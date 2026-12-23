"""L9 — contrôles : pas de doublon, séries New York décalées d'un jour ouvré TARGET dans le panel."""
import numpy as np
import pandas as pd
import pytest
from conftest import need

from src import data_controls as C
from src import panel as P


@pytest.fixture(scope="module")
def ctrl() -> pd.DataFrame:
    need(C.OUT)
    return C.load_controls()


@pytest.fixture(scope="module")
def panel() -> pd.DataFrame:
    need(P.BE_PATH, P.REL_PATH, P.MKT_DIR)
    return P.build_panel()


def test_no_duplicates(ctrl):
    assert not ctrl.duplicated(["series", "date"]).any()
    assert ctrl["value"].notna().all()


def test_expected_series(ctrl):
    want = {c.key for c in C.FRED} | set(C.NOMINAL_TENORS)
    assert want <= set(ctrl["series"].unique())
    after = ctrl.groupby("series")["after_bbk"].agg(["min", "max"])
    assert (after["min"] == after["max"]).all()  # un seul horaire par série
    for c in C.FRED:
        assert after.loc[c.key, "min"]  # séries New York
    for k in C.NOMINAL_TENORS:
        assert not after.loc[k, "max"]


def test_nominal_plausible(ctrl):
    n10 = ctrl.loc[ctrl["series"] == "de_nom10y"].set_index("date")["value"]
    assert n10.between(-1.5, 6).all()
    # 10y Bund ZC : ~ -0,6 % en août 2019, ~ 2,5 % fin 2023
    assert n10.loc["2019-08-01":"2019-08-31"].mean() < -0.3
    assert 1.5 < n10.loc["2023-10-01":"2023-10-31"].mean() < 3.5


@pytest.mark.slow
@pytest.mark.parametrize("key", ["us_be10y", "us_be5y", "vix"])
def test_us_lagged_one_target_day(ctrl, panel, key):
    """x_l1(t) = dernière valeur New York datée ≤ jour TARGET précédent (ffill ≤ 3 jours)."""
    raw = ctrl.loc[ctrl["series"] == key].set_index("date")["value"].sort_index()
    col = panel[f"{key}_l1"]
    idx = panel.index
    rng = np.random.default_rng(0)
    for i in rng.choice(np.arange(1, len(idx)), size=300, replace=False):
        prev = idx[i - 1]
        # prev = jour TARGET précédent (dans le calendrier complet, pas seulement le panel)
        assert prev == P.target_days(idx[i] - pd.Timedelta(days=10), idx[i])[-2]
        obs = raw.loc[:prev]
        expected = obs.iloc[-1] if len(obs) else np.nan
        if len(obs) and len(P.target_days(obs.index[-1], prev)) - 1 > P.FFILL_LIMIT:
            expected = np.nan
        if np.isnan(expected):
            assert np.isnan(col.iloc[i])
        else:
            assert col.iloc[i] == pytest.approx(expected)
    # jamais la valeur du jour même quand elle diffère de la veille
    same = raw.reindex(idx)
    diff = same.notna() & col.notna() & (same != raw.reindex(idx).shift(1))
    assert (col[diff] != same[diff]).mean() > 0.9


@pytest.mark.slow
def test_lagged_change_is_lagged(panel):
    d = panel["d_us_be10y"]  # contemporain (v1)
    dl = panel["d_us_be10y_l1"]
    ok = d.notna() & dl.notna()
    # d_l1(t) = d(t−1) en l'absence de trous
    np.testing.assert_allclose(dl[ok].iloc[1:].values[:500], d.shift(1)[ok].iloc[1:].values[:500], atol=1e-9)


@pytest.mark.slow
def test_nominal_not_forward_filled(ctrl, panel):
    n = ctrl.loc[ctrl["series"] == "de_nom10y"].set_index("date")["value"]
    p = panel["de_nom10y"].dropna()
    assert set(p.index) <= set(n.index)
    np.testing.assert_allclose(p.values, n.reindex(p.index).values)


@pytest.mark.slow
def test_panel_has_controls(panel):
    for c in ("us_be10y_l1", "d_us_be10y_l1", "us_be5y_l1", "d_us_be5y_l1", "vix_l1", "d_vix_l1",
              "lp_eurusd_ny_l1", "r_eurusd_ny_l1", "lp_wti_l1", "r_wti_l1", "de_nom10y", "d_de_nom10y",
              "de_nom5y", "d_de_nom5y"):
        assert c in panel, c
        assert panel[c].notna().mean() > 0.9, c


def test_nominal_de_is_continuous(tmp_path, monkeypatch):
    """La Bundesbank publie un taux annuel : 3 % annuel vaut ln(1,03) en continu."""
    sv = pd.DataFrame({"date": [pd.Timestamp("2026-12-21")], "B0": 3.0, "B1": 0.0, "B2": 0.0, "B3": 0.0, "T1": 1.0, "T2": 2.0})
    sv.to_parquet(tmp_path / "sv.parquet")
    monkeypatch.setattr(C, "NOMINAL", tmp_path / "sv.parquet")
    assert C.nominal_de()["value"].tolist() == pytest.approx([100 * np.log(1.03)] * 2, abs=1e-12)


def test_fetch_reports_conflicting_duplicates(tmp_path, monkeypatch, capsys):
    """Même (series, date) avec deux valeurs : on garde la dernière, mais on le signale."""
    d = pd.Timestamp("2020-01-02")
    pd.DataFrame({"date": [d], "value": [1.0]}).to_parquet(tmp_path / "us_be5y.parquet")
    monkeypatch.setattr(C, "RAW_DIR", tmp_path)
    monkeypatch.setattr(C, "OUT", tmp_path / "controls.parquet")
    monkeypatch.setattr(C, "ROOT", tmp_path)
    monkeypatch.setattr(C, "FRED", [C.Ctrl("us_be5y", "T5YIE", "%", True, "")])
    monkeypatch.setattr(C, "nominal_de", lambda: pd.DataFrame(
        {"date": [d], "series": ["us_be5y"], "value": [2.0], "unit": "%", "source": "x", "after_bbk": True}))
    out = C.fetch()
    assert len(out) == 1 and out["value"].iloc[0] == 2.0
    assert "1 (series, date)" in capsys.readouterr().err
