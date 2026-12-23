"""Tests L8 — point mort `be_ns` tiré d'une courbe réelle Nelson-Siegel ajustée chaque jour."""

from __future__ import annotations

import json

import numpy as np
import pandas as pd
import pytest
from conftest import need

from src import breakeven as B

LAM = 3.0


def _synthetic_bonds(beta, lam, d=pd.Timestamp("2021-06-15"), lam2=None):
    """Titres construits à partir d'une courbe NS connue : prix sale = Σ CF exp(-r(t) t)."""
    lns = pd.Series(0.0, index=range(1, 13))  # pas de saisonnalité
    bonds = []
    for isin in B.BONDS:
        if (pd.Timestamp(B.BONDS[isin]["maturity"]) - B._settle(d)).days < 180:
            continue
        s = B._settle(d)
        t, cf, ai, _ = B._bond_cf(isin, s)
        dirty = float((cf * np.exp(-B.ns_zero(beta, t, lam, lam2) / 100 * t)).sum())
        bonds.append(B.real_bond_inputs(isin, d, dirty - ai, lns))
    return bonds


@pytest.mark.parametrize("weights", ["inv_dur", "equal"])
def test_recovers_known_ns_curve(weights):
    beta = np.array([1.5, -2.5, 1.0])
    bonds = _synthetic_bonds(beta, LAM)
    assert len(bonds) == 5
    fit = B.fit_ns_day(bonds, LAM, weights=weights)
    m = np.linspace(min(b["t"][-1] for b in bonds), max(b["t"][-1] for b in bonds), 50)
    err_bp = np.abs(B.ns_zero(fit["beta"], m, LAM) - B.ns_zero(beta, m, LAM)) * 100
    assert err_bp.max() < 1.0, err_bp.max()
    assert fit["rmse_bp"] < 0.01


def test_recovers_with_three_bonds():
    beta = np.array([0.5, -1.0, 2.0])
    bonds = _synthetic_bonds(beta, LAM)[-3:]
    fit = B.fit_ns_day(bonds, LAM)
    for b in bonds:
        assert abs(B.ns_zero(fit["beta"], b["t"][-1], LAM)[0] - B.ns_zero(beta, b["t"][-1], LAM)[0]) * 100 < 1.0


def test_fit_uses_only_that_days_quotes():
    """L'ajustement d'un jour est une fonction des seules cotations de ce jour : changer les
    cotations des autres jours (ou l'ordre de calcul) ne change rien."""
    beta = np.array([1.0, -1.5, 0.5])
    d1, d2 = pd.Timestamp("2021-06-15"), pd.Timestamp("2021-06-16")
    days = {d1: _synthetic_bonds(beta, LAM, d1), d2: _synthetic_bonds(beta, LAM, d2)}
    ref = B.ns_curves(days, LAM, None).set_index("date")
    shocked = {d1: days[d1], d2: _synthetic_bonds(beta + np.array([1.0, 0.5, -0.5]), LAM, d2)}
    alt = B.ns_curves({d2: shocked[d2], d1: shocked[d1]}, LAM, None).set_index("date")
    np.testing.assert_allclose(ref.loc[d1, "beta"], alt.loc[d1, "beta"], atol=1e-12)
    assert not np.allclose(ref.loc[d2, "beta"], alt.loc[d2, "beta"])
    alone = B.ns_curves({d1: days[d1]}, LAM, None).set_index("date")
    np.testing.assert_allclose(ref.loc[d1, "beta"], alone.loc[d1, "beta"], atol=1e-12)


def test_ns_prefix_stable(monkeypatch):
    """Ajouter des dates futures ne change aucune valeur passée : λ et λ2 ne lisent que le passé."""
    dates = pd.bdate_range("2021-06-01", periods=20)
    past = dates[:10]
    days = {d: _synthetic_bonds(np.array([1.0, -1.5, 0.5, 2.0]), 2.0, d, lam2=12.0) for d in past}
    days |= {d: _synthetic_bonds(np.array([1.0, -1.5, 3.0, -2.0]), 6.0, d, lam2=20.0) for d in dates[10:]}
    sv = pd.DataFrame([[2.0, -1.0, 0.0, 0.0, 1.5, 5.0]] * len(dates), columns=B.SV_COLS)
    raw = {k: sv.assign(date=dates) for k in ("bbk_sv", "ecb_sv")}

    def build(idx):
        monkeypatch.setattr(B, "_ns_day_inputs", lambda raw: {d: days[d] for d in idx})
        ns, fits, _ = B.build_ns(raw, idx, verbose=False)
        return ns[ns["date"].isin(past)], fits[fits["date"].isin(past)]

    (ns0, fits0), (ns1, fits1) = build(past), build(dates)
    assert ns0["be_ns"].notna().all() and (fits0["model"] == "NSS").any()  # λ2 est bien sollicité
    pd.testing.assert_frame_equal(ns0, ns1, check_exact=True)
    pd.testing.assert_frame_equal(fits0, fits1, check_exact=True)


def test_nan_before_first_lambda():
    """Avant le premier jour à 4 titres, λ n'existe pas : pas de courbe, donc pas de `be_ns`."""
    d1, d2 = pd.Timestamp("2021-06-15"), pd.Timestamp("2021-06-16")
    beta = np.array([1.0, -1.5, 0.5])
    days = {d1: _synthetic_bonds(beta, LAM, d1)[-3:], d2: _synthetic_bonds(beta, LAM, d2)}
    fits = B.ns_curves(days, B.prefit_lambda(days)["lam"], None).set_index("date")
    assert pd.isna(fits.loc[d1, "model"]) and np.isnan(fits.loc[d1, "lam"])
    assert fits.loc[d2, "model"] == "NS"


def test_no_lambda_yet_then_extended(monkeypatch):
    """Historique arrêté avant le premier jour à 4 titres : aucun λ, `be_ns` NaN, meta en JSON strict.
    Le prolonger, à 4 puis à 5 titres, ne change pas ce passé."""
    dates = pd.bdate_range("2021-06-01", periods=9)
    beta = np.array([1.0, -1.5, 0.5])
    days = {d: _synthetic_bonds(beta, LAM, d)[-n:] for d, n in zip(dates, [3] * 3 + [4] * 3 + [5] * 3)}
    sv = pd.DataFrame([[2.0, -1.0, 0.0, 0.0, 1.5, 5.0]] * len(dates), columns=B.SV_COLS)
    raw = {k: sv.assign(date=dates) for k in ("bbk_sv", "ecb_sv")}

    def build(n):
        monkeypatch.setattr(B, "_ns_day_inputs", lambda raw: {d: days[d] for d in dates[:n]})
        ns, fits, meta = B.build_ns(raw, dates[:n])
        return ns, fits, json.loads(json.dumps(meta, allow_nan=False))

    ns3, fits3, meta3 = build(3)
    assert fits3["lam"].isna().all() and ns3["be_ns"].isna().all() and ns3["be_ns_ecb"].isna().all()
    assert meta3["n_days"] == 0
    assert all(meta3[k] is None for k in ("lam", "lam2", "p10", "p90", "share_at_bounds"))
    ns4, _, meta4 = build(6)
    assert meta4["lam"] is not None and meta4["lam2"] is None
    ns5, _, meta5 = build(9)
    assert meta5["lam2"] is not None
    for ns in (ns4, ns5):
        assert ns.loc[~ns["date"].isin(dates[:3]), "be_ns"].notna().all()
        pd.testing.assert_frame_equal(ns[ns["date"].isin(dates[:3])], ns3, check_exact=True)


def _fits_row(d, m_min, m_max, n=3, rmse=0.5):
    return pd.DataFrame([{"date": d, "n": n, "model": "NS", "beta": [1.0, -1.0, 0.5], "lam": LAM,
                          "lam2": np.nan, "rmse_bp": rmse, "m_min": m_min, "m_max": m_max, "lag_y": 0.005,
                          "isins": ""}])


def _curves(d):
    sv = pd.DataFrame([[2.0, -1.0, 0.0, 0.0, 1.5, 5.0]], columns=B.SV_COLS, index=[d])
    return sv, sv


def test_nan_outside_quoted_maturities():
    d = pd.Timestamp("2025-06-02")
    bbk, ecb = _curves(d)
    out = B.ns_breakeven(_fits_row(d, 4.9, 9.5), bbk, ecb, pd.DatetimeIndex([d])).set_index("tenor")
    assert np.isfinite(out.loc["5y", "be_ns"]) and np.isfinite(out.loc["5y", "be_ns_ecb"])
    assert np.isnan(out.loc["10y", "be_ns"]) and np.isnan(out.loc["10y", "be_ns_ecb"])  # 10 > m_max : pas d'extrapolation
    out = B.ns_breakeven(_fits_row(d, 5.2, 20.0), bbk, ecb, pd.DatetimeIndex([d])).set_index("tenor")
    assert np.isnan(out.loc["5y", "be_ns"]) and np.isfinite(out.loc["10y", "be_ns"])  # 5 < m_min


def test_nan_when_too_few_bonds_or_bad_fit():
    d = pd.Timestamp("2025-06-02")
    bbk, ecb = _curves(d)
    few = _fits_row(d, 4.0, 20.0, n=2)
    few["model"] = None
    out = B.ns_breakeven(few, bbk, ecb, pd.DatetimeIndex([d]))
    assert out["be_ns"].isna().all() and (out["ns_n_bonds"] == 2).all()
    bad = _fits_row(d, 4.0, 20.0, rmse=B.NS_RMSE_MAX_BP + 1)
    assert B.ns_breakeven(bad, bbk, ecb, pd.DatetimeIndex([d]))["be_ns"].isna().all()


def test_fisher_exact():
    d = pd.Timestamp("2025-06-02")
    bbk, ecb = _curves(d)
    fr = _fits_row(d, 4.0, 20.0)
    out = B.ns_breakeven(fr, bbk, ecb, pd.DatetimeIndex([d])).set_index("tenor")
    zn = 100 * np.log(1 + B.svensson(bbk.loc[d].to_numpy(), np.array([10.0]))[0] / 100)  # taux annuel -> continu
    zr = B.ns_zero(fr.loc[0, "beta"], 10.0 - 0.005, LAM)[0]
    assert abs(out.loc["10y", "be_ns"] - np.expm1((zn - zr) / 100) * 100) < 1e-12


def test_ns_breakeven_reads_bundesbank_as_annual_and_ecb_as_continuous():
    """Nominal de 3 % annuel (Bundesbank) ou ln(1,03) continu (BCE), réel continu de 1 % : même point mort annuel."""
    d = pd.Timestamp("2025-06-02")
    fits = _fits_row(d, 4.0, 20.0)
    fits.at[0, "beta"] = [1.0, 0.0, 0.0]
    bbk, ecb = (pd.DataFrame([[z, 0.0, 0.0, 0.0, 1.0, 2.0]], columns=B.SV_COLS, index=[d]) for z in (3.0, 100 * np.log(1.03)))
    out = B.ns_breakeven(fits, bbk, ecb, pd.DatetimeIndex([d])).set_index("tenor")
    assert out.loc["10y", ["be_ns", "be_ns_ecb"]].tolist() == pytest.approx([100 * (1.03 * np.exp(-0.01) - 1)] * 2, abs=1e-9)


# ---------------------------------------------------------------- sur le fichier produit
@pytest.fixture(scope="module")
def be() -> pd.DataFrame:
    need(B.PROCESSED)
    return pd.read_parquet(B.PROCESSED)


def test_ns_columns_present(be):
    assert set(B.NS_COLS) <= set(be.columns)
    assert be["be_ns"].notna().sum() > 3000


def test_ns_nan_rules_on_file(be):
    has = be.dropna(subset=["be_ns"])
    assert (has["ns_n_bonds"] >= B.NS_MIN_BONDS).all()
    assert (has["ns_rmse_bp"] <= B.NS_RMSE_MAX_BP).all()
    for T, start in B.L1_TENORS.items():
        assert (has.loc[has["tenor"] == f"{T}y", "date"] >= pd.Timestamp(start)).all()
    need(B.NS_FITS)
    fits = pd.read_parquet(B.NS_FITS).set_index("date")
    for r in has.itertuples(index=False):
        T = int(r.tenor[:-1])
        assert fits.loc[r.date, "m_min"] <= T <= fits.loc[r.date, "m_max"], (r.date, r.tenor)


def test_ns_level_close_to_be_zc(be):
    g = be[be["tenor"] == "10y"].dropna(subset=["be_ns", "be_zc"])
    assert abs((g["be_ns"] - g["be_zc"]).mean()) * 100 < 10
    assert g["be_ns"].corr(g["be_zc"]) > 0.95
