"""Tests L1 — point mort DE 5y/10y (`data/processed/breakeven.parquet`)."""

from __future__ import annotations

import json
from calendar import isleap
from datetime import date, timedelta
from fractions import Fraction

import numpy as np
import pandas as pd
import pytest
from conftest import need

from src import breakeven as B


@pytest.fixture(scope="module")
def be() -> pd.DataFrame:
    need(B.PROCESSED)
    return pd.read_parquet(B.PROCESSED)


@pytest.fixture(scope="module")
def quotes() -> pd.DataFrame:
    need(B.RAW_FILES["linkers"])
    lk = pd.read_parquet(B.RAW_FILES["linkers"])
    return lk[lk["item"] == "KCP"][["date", "isin"]]


def test_columns(be):
    required = {"date", "tenor", "be_zc", "n_bonds", "flag_interp", "issuer", "bracket_gap_y"}
    assert required <= set(be.columns)
    assert set(be["tenor"]) == {"5y", "10y"}
    assert set(be["issuer"]) == {"DE"}


def test_no_duplicates(be):
    assert not be.duplicated(["date", "tenor", "issuer"]).any()


def test_range(be):
    v = be["be_zc"].dropna()
    assert len(v) > 4000
    assert v.between(-1.0, 5.0).all(), (v.min(), v.max())


def test_2022_above_2019_10y(be):
    g = be[be["tenor"] == "10y"].set_index("date")["be_zc"]
    assert g.loc["2022"].mean() > g.loc["2019"].mean()


def test_values_only_on_bracketed_days(be, quotes):
    """Recalcul indépendant depuis les cotations brutes : chaque valeur a un titre coté de durée
    résiduelle < T et un > T ce jour-là ; aucune valeur avant le début de cible ; NaN => pas interpolé."""
    by_date = quotes.groupby("date")["isin"].apply(list).to_dict()
    has = be.dropna(subset=["be_zc"])
    for r in has.itertuples(index=False):
        T = int(r.tenor[:-1])
        assert r.date >= pd.Timestamp(B.L1_TENORS[T])
        resid = [(pd.Timestamp(B.BONDS[i]["maturity"]) - r.date).days / 365.25 for i in by_date.get(r.date, [])]
        assert any(x < T for x in resid) and any(x > T for x in resid), (r.date, r.tenor)
        assert r.flag_interp and r.n_bonds >= 2 and r.bracket_gap_y > 0
    assert not be.loc[be["be_zc"].isna(), "flag_interp"].any()


def test_coverage_since_target_start(be):
    for T, start in B.L1_TENORS.items():
        g = be[(be["tenor"] == f"{T}y") & (be["date"] >= start)]
        assert g["be_zc"].notna().mean() > 0.95, T


@pytest.mark.parametrize("tz", [None, "Europe/Berlin"], ids=["civil_dates", "berlin"])
def test_interpolate_tenors_is_prefix_stable_across_a_quote_gap(tz):
    dates = pd.bdate_range("2024-01-08", periods=3, tz=tz)
    bonds = [("DE0001030567", 2), ("DE0001030559", 6), ("DE0001030575", 22)]
    rows = [(d, isin, t) for d in dates for isin, t in bonds if d != dates[1] or t != 6]
    bl = pd.DataFrame(rows, columns=["date", "isin", "resid_y"])
    bl[["b_sa", "b_raw", "b_lag", "b_ecb_sa"]] = 2.0
    prefix = B.interpolate_tenors(bl[bl["date"] <= dates[1]], dates[:2])
    full = B.interpolate_tenors(bl, dates)
    pd.testing.assert_frame_equal(prefix, full[full["date"] <= dates[1]])
    assert full.loc[full["tenor"] == "5y", "flag_interp"].tolist() == [True, False, True]


@pytest.mark.parametrize("trade, settle", [("2022-04-13", "2022-04-19"),   # Vendredi saint et lundi de Pâques TARGET
                                           ("2014-10-02", "2014-10-07"),   # dernier T+3
                                           ("2014-10-06", "2014-10-08")])  # premier T+2
def test_settlement_uses_target_calendar(trade, settle):
    assert B._settle(pd.Timestamp(trade)) == pd.Timestamp(settle)


@pytest.mark.parametrize("trade, settle", [("2027-10-07", "2027-10-11"), ("2027-10-08", "2027-10-12"),  # derniers T+2
                                           ("2027-10-11", "2027-10-12"), ("2027-10-12", "2027-10-13"),  # premiers T+1
                                           ("2027-12-23", "2027-12-24"), ("2027-12-24", "2027-12-27")])
def test_settlement_is_one_target_day_from_october_2027(trade, settle):
    assert B._settle(pd.Timestamp(trade)) == pd.Timestamp(settle)


def test_settlement_calendar_covers_the_longest_bond():
    assert B._settle(pd.Timestamp("2035-12-31")) == pd.Timestamp("2036-01-02")
    last = max(pd.Timestamp(b["maturity"]) for b in B.BONDS.values())
    assert B._settle(pd.Timestamp(last.year, 12, 31)) == pd.Timestamp(last.year + 1, 1, 2)


# Coupon, jouissance, premier coupon, échéance, premier coupon pour 100 : fiches de la Finanzagentur, act/act ICMA.
LONG_FIRST = {
    "DE0001030542": (Fraction(1, 10), date(2012, 3, 23), date(2013, 4, 15), date(2023, 4, 15), Fraction(1, 10) * (1 + Fraction(23, 366))),
    "DE0001030559": (Fraction(1, 2), date(2014, 4, 10), date(2015, 4, 15), date(2030, 4, 15), Fraction(1, 2) * (1 + Fraction(5, 365))),
    "DE0001030567": (Fraction(1, 10), date(2015, 3, 12), date(2016, 4, 15), date(2026, 4, 15), Fraction(1, 10) * (1 + Fraction(34, 365))),
    "DE0001030583": (Fraction(1, 10), date(2021, 2, 11), date(2022, 4, 15), date(2033, 4, 15), Fraction(1, 10) * (1 + Fraction(63, 365))),
}


def periods(a: date, b: date) -> Fraction:
    """Périodes de coupon de a à b, comptées jour par jour : chaque jour vaut 1/365 ou 1/366 de son année au 15 avril."""
    days = (a + timedelta(k) for k in range((b - a).days))
    return sum((Fraction(1, 366 if isleap(d.year + ((d.month, d.day) >= (4, 15))) else 365) for d in days), Fraction(0))


def by_hand(isin: str, s: date) -> tuple[list[date], list[Fraction], Fraction, Fraction]:
    """(dates, montants, couru, périodes jusqu'au premier flux), sans `breakeven`."""
    c, dated, first, maturity, long = LONG_FIRST[isin]
    dates = [date(y, 4, 15) for y in range(first.year, maturity.year + 1) if date(y, 4, 15) > s]
    amounts = [(long if d == first else c) + (100 if d == maturity else 0) for d in dates]
    start = dated if s < first else date(dates[0].year - 1, 4, 15)
    return dates, amounts, c * periods(start, s), periods(s, dates[0])


FIRST_PERIOD = [(isin, s) for isin, (_, dated, first, _, _) in LONG_FIRST.items()
                for s in (dated, date(first.year - 1, 4, 14), date(first.year - 1, 4, 15), first - timedelta(1), first)]


@pytest.mark.parametrize("isin, s", FIRST_PERIOD)
def test_long_first_coupon_accrues_from_the_dated_date(isin, s):
    t, cf, accrued, frac = B._bond_cf(isin, pd.Timestamp(s))
    dates, amounts, ai, k = by_hand(isin, s)
    assert t.tolist() == [(d - s).days / 365.25 for d in dates]
    assert cf.tolist() == pytest.approx([float(a) for a in amounts], abs=1e-12)
    assert (accrued, frac) == pytest.approx((float(ai), float(k)), abs=1e-12)


@pytest.mark.parametrize("isin, s", FIRST_PERIOD)
def test_yield_is_recovered_from_a_price_built_by_hand(isin, s):
    _, amounts, ai, k = by_hand(isin, s)
    clean = sum(float(a) / 1.01 ** (float(k) + n) for n, a in enumerate(amounts)) - float(ai)
    assert B.isma_yield(isin, pd.Timestamp(s), clean) == pytest.approx(1.0, abs=1e-9)


def test_first_exponent_exceeds_one_before_the_anniversary():
    assert B._bond_cf("DE0001030567", pd.Timestamp("2015-03-12"))[3] == pytest.approx(399 / 365, abs=1e-12)


def test_short_first_coupon():
    # Jouissance 10/10/2014, premier coupon 15/04/2015 : 187 jours sur 365. Règlement 01/12/2014 : 52 courus, 135 restants.
    t, cf, accrued, frac = B.cashflows(0.5, pd.Timestamp("2014-10-10"), pd.Timestamp("2015-04-15"),
                                       pd.Timestamp("2030-04-15"), pd.Timestamp("2014-12-01"))
    assert len(t) == 16
    assert (cf[0], cf[1], accrued, frac) == pytest.approx((0.5 * 187 / 365, 0.5, 0.5 * 52 / 365, 135 / 365), abs=1e-12)


@pytest.mark.parametrize("s", ["2021-02-10", "2033-04-15"])
def test_settlement_outside_the_life_of_the_bond_is_an_error(s):
    with pytest.raises(ValueError, match=s):
        B._bond_cf("DE0001030583", pd.Timestamp(s))


def test_real_curve_inputs_use_the_first_coupon():
    isin, trade = "DE0001030583", pd.Timestamp("2021-04-12")  # règlement 14/04/2021, veille de l'anniversaire
    s = date(2021, 4, 14)
    dates, amounts, ai, _ = by_hand(isin, s)
    dirty = sum(float(a) * np.exp(-0.01 * (d - s).days / 365.25) for d, a in zip(dates, amounts))
    r = B.real_bond_inputs(isin, trade, dirty - float(ai), pd.Series(0.0, index=range(1, 13)))
    assert r["cf"].tolist() == pytest.approx([float(a) for a in amounts], abs=1e-12)
    assert (r["dirty"], r["y"]) == pytest.approx((dirty, 1.0), abs=1e-9)


def test_target_settlement_in_next_month_never_reads_an_unpublished_fixing():
    """2024-03-27 règle le 2024-04-02 (Pâques TARGET) : l'indice de référence réclamerait février, inconnu à L = janvier."""
    months = pd.date_range("2014-01-01", "2024-06-01", freq="MS")
    full = pd.Series(100 * np.exp(0.002 * np.arange(len(months)) + 0.01 * np.sin(np.arange(len(months)) * 2.1)), index=months)
    d, mat = pd.Timestamp("2024-03-27"), pd.Timestamp("2033-04-15")
    L = B.last_known_month(d)
    assert B._settle(d) == pd.Timestamp("2024-04-02") and L == pd.Timestamp("2024-01-01")
    known = full[full.index <= L]
    lns = B.seasonal_logs(known, L)
    b_sa, b_lag, _ = B.adjust(1.8, B._settle(d), mat, d, known, lns)  # KeyError 2024-02-01 avant le correctif
    bumped = full.copy()
    bumped[pd.Timestamp("2024-02-01")] *= 1.01
    again = B.adjust(1.8, B._settle(d), mat, d, bumped, lns)
    assert np.isnan(b_lag) and np.isnan(again[1]) and again[0] == b_sa


def test_seasonal_factors_need_the_twelve_calendar_months():
    months = pd.date_range("2020-01-01", "2021-01-01", freq="MS")
    hicp = pd.Series(100 * np.exp(0.002 * np.arange(13)), index=months)
    assert B.seasonal_logs(hicp, months[-1]).notna().all()  # 12 variations : une par mois calendaire
    with pytest.raises(ValueError, match=r"2020-12.*\[1\]"):
        B.seasonal_logs(hicp, months[-2])
    with pytest.raises(ValueError, match=r"\[6, 7\]"):  # juin absent : ni juin ni juillet n'ont de variation mensuelle
        B.seasonal_logs(hicp.drop(pd.Timestamp("2020-06-01")), months[-1])


def test_a_hole_is_not_read_as_a_one_month_change():
    months = pd.date_range("2014-01-01", "2021-01-01", freq="MS")
    hicp = pd.Series(100 * np.exp(0.002 * np.arange(len(months))), index=months)
    lns = B.seasonal_logs(hicp.drop(pd.Timestamp("2018-06-01")), months[-1])
    assert lns.abs().max() < 1e-12  # croissance constante : aucune saisonnalité


def test_reference_index_on_the_first_of_the_month_does_not_read_the_next_month():
    hicp = pd.Series([100.0], index=pd.to_datetime(["2024-02-01"]))
    assert B._ref_index(pd.Timestamp("2024-05-01"), hicp) == 100.0


def test_hicp_known_month_has_no_lookahead():
    """Le mois m n'est utilisé qu'à partir du 1er jour de m+2 (HICP final publié avant)."""
    for d in pd.bdate_range("2015-01-01", "2026-11-27", freq="7D"):
        m = B.last_known_month(d)
        assert m + pd.DateOffset(months=2) <= d


@pytest.mark.data
def test_coupons_match_bundesbank_yields():
    """Rendement ISMA recalculé depuis le prix clean ≈ rendement publié (REN) : valide coupons et convention."""
    need(B.RAW_FILES["linkers"])
    lk = pd.read_parquet(B.RAW_FILES["linkers"])
    qc = B.quote_consistency(lk)
    assert (qc.groupby("isin")["err_bp"].apply(lambda e: e.abs().median()) < 0.5).all()
    assert qc["ok"].mean() > 0.995


def test_no_value_built_from_inconsistent_quotes(be):
    need(B.REPORT_DIR / "quote_consistency.parquet")
    qc = pd.read_parquet(B.REPORT_DIR / "quote_consistency.parquet")
    bad = set(map(tuple, qc.loc[~qc["ok"], ["date", "isin"]].itertuples(index=False)))
    used = be.dropna(subset=["be_zc"])
    for col in ("isin_lo", "isin_hi"):
        assert not any((d, i) in bad for d, i in zip(used["date"], used[col]))


def test_svensson_zero_function():
    """Courbe plate : z(m) = B0 + B1 quand m -> 0 et B0 à l'infini."""
    p = np.array([2.0, -1.0, 0.0, 0.0, 1.5, 5.0])
    assert abs(B.svensson(p, np.array([1e-6]))[0] - 1.0) < 1e-4
    assert abs(B.svensson(p, np.array([500.0]))[0] - 2.0) < 1e-2


def _flat(rate: float, d: pd.Timestamp) -> pd.DataFrame:
    return pd.DataFrame({"date": [d], "B0": rate, "B1": 0.0, "B2": 0.0, "B3": 0.0, "T1": 1.0, "T2": 2.0})


def test_bond_level_reads_bundesbank_as_annual_and_ecb_as_continuous():
    """Nominal plat de 3 % annuel (Bundesbank), ln(1,03) en continu (BCE), point mort continu de 2 % : les deux le redonnent."""
    isin, d = "DE0001030583", pd.Timestamp("2026-12-21")
    s = B._settle(d)
    t, cf, accrued, _ = B._bond_cf(isin, s)
    clean = float((cf * 1.03 ** -t * np.exp(0.02 * t)).sum() - accrued)
    quotes = [(d, isin, "KCP", clean), (d, isin, "REN", B.isma_yield(isin, s, clean))]
    months = pd.date_range("2014-01-01", "2026-11-01", freq="MS")
    r = B.bond_level({"linkers": pd.DataFrame(quotes, columns=["date", "isin", "item", "value"]),
                      "hicpxt": pd.DataFrame({"month": months, "hicpxt": 100 * np.exp(0.002 * np.arange(len(months)))}),
                      "bbk_sv": _flat(3.0, d), "ecb_sv": _flat(100 * np.log(1.03), d)}).iloc[0]
    assert r["b_raw"] == pytest.approx(2.0, abs=1e-6)
    assert r["b_ecb_sa"] == pytest.approx(2.0, abs=1e-6)


def test_build_checks_contract_before_writing_ns_outputs(tmp_path, monkeypatch):
    """Un breakeven hors contrat échoue avant d'écrire ns_fits, ns_meta et breakeven.parquet."""
    d = pd.Timestamp("2020-01-02")
    be = pd.DataFrame({"date": [d], "tenor": ["10y"], "be_zc": [9.0], "n_bonds": [2],
                       "flag_interp": [True], "issuer": ["DE"]})  # be_zc hors [-1, 5]
    ns = pd.DataFrame({"date": [d], "tenor": ["10y"], "ns_n_bonds": [3]})
    qc = pd.DataFrame({"date": [d], "isin": ["X"], "err_bp": [0.1], "ok": [True]})
    monkeypatch.setattr(B, "_load_raw", lambda: {"linkers": None, "bbk_sv": pd.DataFrame({"date": [d]})})
    monkeypatch.setattr(B, "bond_level", lambda raw: pd.DataFrame({"x": [1]}))
    monkeypatch.setattr(B, "quote_consistency", lambda lk: qc)
    monkeypatch.setattr(B, "interpolate_tenors", lambda bl, dates: be)
    monkeypatch.setattr(B, "build_ns", lambda raw, dates: (ns, pd.DataFrame({"beta": [None]}), {}))
    monkeypatch.setattr(B, "REPORT_DIR", tmp_path)
    monkeypatch.setattr(B, "NS_FITS", tmp_path / "ns_fits.parquet")
    monkeypatch.setattr(B, "PROCESSED", tmp_path / "breakeven.parquet")
    with pytest.raises(ValueError, match="be_zc"):
        B.cmd_build()
    assert not (tmp_path / "ns_fits.parquet").exists()
    assert not (tmp_path / "ns_meta.json").exists()
    assert not (tmp_path / "breakeven.parquet").exists()


def test_diagnose_ns_reports_a_bond_missing_from_a_short_history(tmp_path, monkeypatch):
    """Historique fini en 2020, avant l'émission du 2033 : la commande finit et le rapport dit que le titre manque."""
    dates = pd.bdate_range("2020-12-01", periods=10)
    quotes = []
    for k, d in enumerate(dates):
        s = B._settle(d)
        for isin in B.BONDS.keys() - {"DE0001030583"}:
            t, cf, accrued, _ = B._bond_cf(isin, s)
            clean = float((cf * np.exp((0.01 + 0.001 * (k % 3)) * t)).sum() - accrued)
            quotes += [(d, isin, "KCP", clean), (d, isin, "REN", B.isma_yield(isin, s, clean))]
    months = pd.date_range("2010-01-01", "2020-12-01", freq="MS")
    curve = pd.concat([_flat(1.0 + 0.1 * (k % 3), d) for k, d in enumerate(dates)], ignore_index=True)
    raw = {"linkers": pd.DataFrame(quotes, columns=["date", "isin", "item", "value"]),
           "hicpxt": pd.DataFrame({"month": months, "hicpxt": 100 * np.exp(0.001 * np.arange(len(months)))}),
           "bbk_sv": curve, "ecb_sv": curve}
    monkeypatch.setattr(B, "_load_raw", lambda: raw)
    monkeypatch.setattr(B, "ROOT", tmp_path)
    monkeypatch.setattr(B, "REPORT_DIR", tmp_path)
    for name in ("PROCESSED", "NS_FITS", "NS_MD"):
        monkeypatch.setattr(B, name, tmp_path / name)
    ns, fits, meta = B.build_ns(raw, dates)
    B.interpolate_tenors(B.bond_level(raw), dates).merge(ns, on=["date", "tenor"]).to_parquet(B.PROCESSED)
    fits.drop(columns="beta").to_parquet(B.NS_FITS)
    (tmp_path / "ns_meta.json").write_text(json.dumps(meta))
    assert B.cmd_diagnose_ns() == 0
    rows = [line for line in B.NS_MD.read_text().splitlines() if line.startswith("| réel ")]
    assert rows[0] == "| réel 2033 | absent : aucun rendement `REN` dans l'historique | | |"
    assert [r.split(" | ")[0] for r in rows[1:]] == ["| réel 2046 vs nominal BBK 22y", "| réel 2046 vs nominal BCE 22y"]


def _diagnose_ns_report(tmp_path, monkeypatch, start, missing):
    dates = pd.bdate_range(start, periods=15)
    quotes = []
    for k, d in enumerate(dates):
        for isin in B.BONDS.keys() - {"DE0001030542"}:
            if d < pd.Timestamp(B.BONDS[isin]["dated"]):
                continue
            clean = 100.0 + k % 3
            quotes.append((d, isin, "KCP", clean))
            if not (missing and isin == "DE0001030583"):
                quotes.append((d, isin, "REN", B.isma_yield(isin, B._settle(d), clean)))
    curve = pd.concat([_flat(1.0 + 0.1 * (k % 3), d) for k, d in enumerate(dates)], ignore_index=True)
    raw = {"linkers": pd.DataFrame(quotes, columns=["date", "isin", "item", "value"]),
           "hicpxt": pd.DataFrame({"month": pd.date_range("2010-01-01", start, freq="MS"), "hicpxt": 100.0}),
           "bbk_sv": curve, "ecb_sv": curve}
    monkeypatch.setattr(B, "_load_raw", lambda: raw)
    monkeypatch.setattr(B, "ROOT", tmp_path)
    monkeypatch.setattr(B, "REPORT_DIR", tmp_path)
    for name in ("PROCESSED", "NS_FITS", "NS_MD"):
        monkeypatch.setattr(B, name, tmp_path / name)
    monkeypatch.setattr(B, "write_snapshot", lambda be: tmp_path / "snapshot.csv")
    assert B.cmd_build() == 0
    assert B.cmd_diagnose_ns() == 0
    return B.NS_MD.read_text()


@pytest.mark.parametrize("start, missing", [("2020-12-01", False), ("2021-06-01", True)])
def test_diagnose_ns_does_not_infer_timing_from_incomplete_correlations(tmp_path, monkeypatch, start, missing):
    report = _diagnose_ns_report(tmp_path, monkeypatch, start, missing)
    if missing:
        assert "| réel 2033 | absent" in report
    else:
        table = report.split("## Synchronisation")[1].split("## Variantes")[0]
        assert table.count("| nan | nan | nan |") == 3
    assert "corrélation nulle aux décalages ±1" not in report
    assert "**décalage d'horaire**" not in report
    assert "Certaines corrélations décalées sont indisponibles" in report
    assert "pourquoi le contrôle BCE plafonne" not in report


@pytest.mark.parametrize("missing", [True, False])
def test_diagnose_ns_keeps_findings_independent_of_timing(tmp_path, monkeypatch, missing):
    report = _diagnose_ns_report(tmp_path, monkeypatch, "2024-06-03", missing)
    assert "nan" not in report.split("## Critère L8")[1].split("## Conclusion")[0]
    conclusion = report.split("## Conclusion")[1]
    assert "**Critère L8 non atteint**" in conclusion
    assert "1. `be_ns` et `be_zc`" in conclusion
    assert "2. L'autocorrélation" in conclusion
    assert "garder `be_zc` comme cible principale" in conclusion
    if missing:
        assert "Deux constats" in conclusion
        assert "3. La corrélation" not in conclusion
        assert "les cotations Bundesbank sont relevées" not in conclusion
        assert "Dimson" not in conclusion
    else:
        assert report.count("| indisponible | non évaluable |") == 4
        assert "corrélation nulle" not in report
        assert "Trois constats" in conclusion
        assert "3. La corrélation" in conclusion
        assert "**décalage d'horaire**" in conclusion
        assert "La correction de Dimson" in conclusion


def test_diagnose_ns_reports_unavailable_jumps_without_daily_changes(tmp_path, monkeypatch):
    report = _diagnose_ns_report(tmp_path, monkeypatch, "2017-06-01", False)
    table = report.split("| Tenor | Jours communs")[1].split("Bruit")[0]
    row = next(line for line in table.splitlines() if line.startswith("| 5y | 0 |"))
    assert row.split(" | ")[5] == "indisponible"
    assert "- 5y : indisponible" in report.split("## Sauts")[1]
    assert "5y **Critère L8 non évaluable**" in report
    assert "Pas de recommandation" in report and "données manquantes" in report


def test_diagnose_ns_keeps_failed_checks_despite_a_missing_window(tmp_path, monkeypatch):
    report = _diagnose_ns_report(tmp_path, monkeypatch, "2022-06-01", False)
    variants = report.split("## Variantes")[1].split("## Sauts")[0]
    assert "10y sur toute la période de +0.000 à +0.000" in variants
    assert "5y depuis le 2023-04-17 indisponible" in variants
    assert "Aucune variante ne bat" not in variants
    criterion, conclusion = report.split("## Critère L8")[1].split("## Conclusion")
    assert criterion.count("depuis le 2023-04-17 indisponible") == 2
    assert "nan" not in criterion
    assert conclusion.count("**Critère L8 non atteint**") == 2
    assert "garder `be_zc`" in conclusion
    assert "-9.5 bp" in conclusion
    assert "-0.445" in conclusion


def test_diagnose_ns_compares_each_tenor_and_variant_to_its_reference(tmp_path, monkeypatch):
    quality = B.ns_quality

    def measured(be, T, start):
        q = quality(be, T, start)
        q.update(ns_vs_nsecb_all_d=0.8, zc_vs_zcecb_all_d=0.5, gap_mean_bp=2.0,
                 ns_vs_nsecb_post2023_d=0.7 if T == 10 else 0.4, zc_vs_zcecb_post2023_d=0.6)
        return q

    monkeypatch.setattr(B, "ns_quality", measured)
    report = _diagnose_ns_report(tmp_path, monkeypatch, "2024-06-03", False)
    assert "10y sur toute la période de +0.300 à +0.300" in report
    assert "5y depuis le 2023-04-17 de -0.200 à -0.200" in report
    conclusion = report.split("## Conclusion")[1]
    assert "10y **Critère L8 atteint**" in conclusion
    assert "5y **Critère L8 non atteint**" in conclusion
    assert "garder `be_zc`" not in conclusion


@pytest.mark.parametrize("sign", [-1, 1])
def test_lag_interval_keeps_strong_pairs_together(sign):
    x, noise = np.random.default_rng(42).normal(size=(2, 300))
    lo, hi = B._lag_interval(x, sign * x + 0.2 * noise)
    assert 0.9 < sign * lo <= 1 and 0.9 < sign * hi <= 1
    assert B._lag_verdict((lo, hi)) == "corrélation présente"


@pytest.mark.parametrize("case", ["short", "constant", "nan"])
def test_lag_interval_unavailable(case):
    x = np.arange(99 if case == "short" else 100, dtype=float)
    y = x.copy()
    if case == "constant":
        y[:] = 0.1
    if case == "nan":
        y[3] = np.nan
    assert B._lag_interval(x, y) is None
    assert B._lag_verdict(None) == "non évaluable"


@pytest.mark.parametrize("interval", [(-0.15, 0.01), (0.05, 0.15), (-0.10, 0.10), (0.10, 0.3)])
def test_lag_interval_touching_or_crossing_margin_is_inconclusive(interval):
    assert B._lag_verdict(interval) == "non tranché"


@pytest.mark.parametrize(
    "interval, expected",
    [
        ((-0.10, 0.05), "non tranché"),
        ((-0.05, 0.10), "non tranché"),
        ((-0.3, -0.10), "non tranché"),
        ((-0.0999, 0.0999), "pas de corrélation au-delà de ±0,10"),
        ((0.1001, 0.3), "corrélation présente"),
        ((-0.3, -0.1001), "corrélation présente"),
    ],
)
def test_lag_verdict_uses_strict_bounds_before_rounding(interval, expected):
    assert B._lag_verdict(interval) == expected


def test_diagnose_ns_requires_all_four_equivalences(tmp_path, monkeypatch):
    _diagnose_ns_report(tmp_path, monkeypatch, "2024-06-03", False)
    base = B._load_raw()
    others = base["linkers"][~base["linkers"]["isin"].isin(["DE0001030583", "DE0001030575"])]
    dates = pd.bdate_range("2021-03-01", periods=1500)
    nominal, first, second = np.random.default_rng(7).normal(size=(3, len(dates)))
    curve = pd.DataFrame({"date": dates, "B0": np.cumsum(nominal) / 100, "B1": 0.0, "B2": 0.0,
                          "B3": 0.0, "T1": 1.0, "T2": 2.0})

    def report(changes, ecb=curve):
        quotes = pd.concat([pd.DataFrame({"date": dates, "isin": isin, "item": "REN", "value": np.cumsum(delta)})
                            for isin, delta in (("DE0001030583", changes), ("DE0001030575", second))])
        raw = {**base, "linkers": pd.concat([others, quotes]), "bbk_sv": curve, "ecb_sv": ecb}
        monkeypatch.setattr(B, "_load_raw", lambda: raw)
        assert B.cmd_diagnose_ns() == 0
        return B.NS_MD.read_text().split("## Synchronisation")[1].split("## Variantes")[0]

    independent = report(first)
    assert independent == report(first)
    assert "avant arrondi" in independent
    assert independent.count("| pas de corrélation au-delà de ±0,10 |") == 4
    assert "Ensemble des quatre décalages : pas de corrélation au-delà de ±0,10" in independent

    tm, pairs = B._timing_diagnostic(B._load_raw())
    pairs["2046", -1] = pairs["2046", -1][:, :99]
    with monkeypatch.context() as patch:
        patch.setattr(B, "_timing_diagnostic", lambda raw: (tm, pairs))
        assert B.cmd_diagnose_ns() == 0
        short = B.NS_MD.read_text()
    assert short.count("| pas de corrélation au-delà de ±0,10 |") == 3
    assert "| 2046 | -1 | indisponible | non évaluable |" in short
    assert "Ensemble des quatre décalages" not in short

    no_ecb = report(first, curve.assign(B0=np.nan))
    assert "Ensemble des quatre décalages : pas de corrélation au-delà de ±0,10" in no_ecb
    warning = next(p for p in no_ecb.split("\n\n") if "Certaines corrélations décalées sont indisponibles" in p)
    assert "BCE" not in warning

    first[1:] = -nominal[:-1]
    mixed = report(first)
    assert mixed.count("| pas de corrélation au-delà de ±0,10 |") == 3
    assert "| 2033 | +1 | [-1.000, -1.000] | corrélation présente |" in mixed
    assert "Ensemble des quatre décalages : pas de corrélation" not in mixed


def test_diagnose_ns_reports_unavailable_lags(tmp_path, monkeypatch):
    report = _diagnose_ns_report(tmp_path, monkeypatch, "2024-06-03", True)
    assert report.count("| 2033 |") == 2
    assert report.count("| indisponible | non évaluable |") == 4
    assert "Ensemble des quatre décalages" not in report


@pytest.mark.parametrize("missing, n", [(False, 100), (True, 99)])
def test_diagnose_ns_counts_complete_pairs_after_lag(missing, n):
    dates = pd.bdate_range("2024-01-02", periods=102)
    rates, yields = np.random.default_rng(42).normal(size=(2, len(dates)))
    curve = pd.DataFrame({"date": dates, "B0": rates, "B1": 0.0, "B2": 0.0, "B3": 0.0, "T1": 1.0, "T2": 2.0})
    quotes = pd.DataFrame({"date": dates, "isin": "DE0001030583", "item": "REN", "value": yields})
    other = quotes.assign(isin="DE0001030575")
    if missing:
        quotes.loc[50, "value"] = np.nan
    _, pairs = B._timing_diagnostic({"linkers": pd.concat([quotes, other]), "bbk_sv": curve, "ecb_sv": curve})
    for lag in (-1, 1):
        assert pairs["2046", lag].shape == (2, 100)
        x, y = pairs["2033", lag]
        assert len(x) == len(y) == n
        assert (B._lag_interval(x, y) is not None) == (n == 100)


def test_lag_interval_uses_overlapping_ten_day_blocks():
    x = np.arange(101)
    y = x.copy()
    y[-1] = -100
    # Only the last of 92 possible block starts includes the outlier.
    assert B._lag_interval(x, y) == pytest.approx((0.7641436, 1.0))


def test_diagnose_ns_does_not_blame_ecb_for_missing_bbk_correlations(tmp_path, monkeypatch):
    _diagnose_ns_report(tmp_path, monkeypatch, "2024-06-03", False)
    raw = B._load_raw()
    bbk = raw["bbk_sv"].copy()
    bbk.loc[5:, "B0"] = 1.0
    quotes = raw["linkers"]
    missing = (quotes["isin"] == "DE0001030583") & (quotes["item"] == "REN") & (quotes["date"] < bbk.at[5, "date"])
    monkeypatch.setattr(B, "_load_raw", lambda: {**raw, "bbk_sv": bbk, "linkers": quotes[~missing]})

    assert B.cmd_diagnose_ns() == 0
    timing = B.NS_MD.read_text().split("## Synchronisation")[1].split("## Variantes")[0]
    assert "| réel 2033 vs nominal BBK 9y | nan | nan | nan |" in timing
    assert timing.count(" nan ") == 3
    warning = next(p for p in timing.split("\n\n") if "Certaines corrélations décalées sont indisponibles" in p)
    assert "BCE" not in warning


def test_diagnose_ns_does_not_infer_quote_times_when_ecb_follows(tmp_path, monkeypatch):
    _diagnose_ns_report(tmp_path, monkeypatch, "2024-06-03", False)
    raw = B._load_raw()
    bbk = raw["bbk_sv"].assign(B0=np.random.default_rng(7).normal(size=15))
    real = 100 * np.log1p(bbk["B0"] / 100)
    ecb = bbk.assign(B0=real.shift(1))
    quotes = raw["linkers"].copy()
    for isin in ("DE0001030583", "DE0001030575"):
        quotes.loc[(quotes["isin"] == isin) & (quotes["item"] == "REN"), "value"] = real.to_numpy()
    monkeypatch.setattr(B, "_load_raw", lambda: {**raw, "linkers": quotes, "bbk_sv": bbk, "ecb_sv": ecb})

    assert B.cmd_diagnose_ns() == 0
    report = B.NS_MD.read_text()
    assert report.count("| 1.000 | -0.258 | -0.511 |") == 3
    assert "pourquoi le contrôle BCE plafonne" not in report
    assert "Bundesbank qu'en t+1" not in report
    assert "relevées plus tôt" not in report
    assert "hypothèse" in report.split("## Synchronisation")[1].split("## Variantes")[0]
    conclusion = report.split("## Conclusion")[1]
    assert "hypothèse" in conclusion
    assert "contrôles de robustesse" in conclusion
    assert "sont donc nécessaires" not in conclusion
