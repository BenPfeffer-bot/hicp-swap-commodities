"""Futures Bund Eurex : facteurs de conversion recalculés contre la table Eurex publiée, date de début d'intérêts
déduite du coupon couru BBSSY, base brute et nette, repo implicite, CTD."""
import io

import numpy as np
import pandas as pd
import pytest

from src import bund_futures as F

# Table Eurex « Deliverable Bonds and Conversion Factors » téléchargée le 2026-12-13, contrats à coupon annuel en EUR
# (BTP : coupon semestriel, autre formule ; CONF : CHF, autre formule).
EUREX = """#Contract;ISIN;Coupon;Maturity;ConvFac
FBEU SI 20270308 PS;EU000A4D8KD2;3.375000;12.12.2035;0.824940
FBEU SI 20270308 PS;EU000A4ERVC2;3.250000;12.12.2036;0.801046
FBEU SI 20270308 PS;EU000A3K4D74;3.375000;04.10.2038;0.785202
FBEU SI 20270608 PS;EU000A3K4D74;3.375000;04.10.2038;0.788527
FBEU SI 20270608 PS;EU000A4D8KD2;3.375000;12.12.2035;0.828759
FBEU SI 20270608 PS;EU000A4ERVC2;3.250000;12.12.2036;0.804822
FBEU SI 20270908 PS;EU000A4ERVC2;3.250000;12.12.2036;0.808775
FBEU SI 20270908 PS;EU000A3K4D74;3.375000;04.10.2038;0.792027
FBEU SI 20270908 PS;EU000A4D8KD2;3.375000;12.12.2035;0.832760
FBON SI 20270308 PS;ES0000012S22;3.400000;31.10.2036;0.813485
FBON SI 20270308 PS;ES0000012Q08;3.300000;30.04.2036;0.814078
FBON SI 20270308 PS;ES0000012P33;3.200000;31.10.2035;0.815132
FBON SI 20270608 PS;ES0000012S22;3.400000;31.10.2036;0.817131
FBON SI 20270608 PS;ES0000012Q08;3.300000;30.04.2036;0.818004
FBON SI 20270908 PS;ES0000012Q08;3.300000;30.04.2036;0.821832
FBON SI 20270908 PS;ES0000012S22;3.400000;31.10.2036;0.820956
FGBL SI 20270308 PS;DE000BU2Z064;2.900000;15.02.2036;0.790223
FGBL SI 20270308 PS;DE000BU2Z072;3.000000;15.08.2036;0.788289
FGBL SI 20270608 PS;DE000BU2Z064;2.900000;15.02.2036;0.794632
FGBL SI 20270608 PS;DE000BU2Z072;3.000000;15.08.2036;0.792686
FGBL SI 20270908 PS;DE000BU2Z072;3.000000;15.08.2036;0.797120
FGBM SI 20270308 PS;DE0001102580;0.000000;15.02.2032;0.750007
FGBM SI 20270308 PS;DE000BU25075;2.900000;08.10.2031;0.878554
FGBM SI 20270308 PS;DE0001102606;1.700000;15.08.2032;0.805408
FGBM SI 20270608 PS;DE0001102606;1.700000;15.08.2032;0.813182
FGBM SI 20270608 PS;DE0001102580;0.000000;15.02.2032;0.761104
FGBM SI 20270608 PS;DE000BU27014;2.500000;15.11.2032;0.841531
FGBM SI 20270908 PS;DE000BU3Z005;2.300000;15.02.2033;0.832500
FGBM SI 20270908 PS;DE000BU27014;2.500000;15.11.2032;0.847890
FGBM SI 20270908 PS;DE0001102606;1.700000;15.08.2032;0.821057
FGBM SI 20270908 PS;DE000BU2Z007;2.300000;15.02.2033;0.832500
FGBS SI 20270308 PS;DE000BU35025;2.100000;12.04.2029;0.925407
FGBS SI 20270308 PS;DE000BU25026;2.100000;12.04.2029;0.925407
FGBS SI 20270308 PS;DE0001102465;0.250000;15.02.2029;0.897713
FGBS SI 20270308 PS;DE000BU22155;3.000000;13.12.2028;0.950828
FGBS SI 20270608 PS;DE000BU35025;2.100000;12.04.2029;0.933875
FGBS SI 20270608 PS;DE000BU25026;2.100000;12.04.2029;0.933875
FGBS SI 20270608 PS;DE0001102473;0.000000;15.08.2029;0.880668
FGBS SI 20270908 PS;DE0001102473;0.000000;15.08.2029;0.893688
FGBS SI 20270908 PS;DE0001102622;2.100000;15.11.2029;0.922343
FGBS SI 20270908 PS;DE000BU25034;2.500000;11.10.2029;0.933211
FGBX SI 20270308 PS;DE0001102614;1.800000;15.08.2053;0.644953
FGBX SI 20270308 PS;DE0001102572;0.000000;15.08.2052;0.368802
FGBX SI 20270308 PS;DE0001030757;1.800000;15.08.2053;0.644953
FGBX SI 20270308 PS;DE000BU2D004;2.500000;15.08.2054;0.752746
FGBX SI 20270308 PS;DE000BU2D012;2.900000;15.08.2056;0.811555
FGBX SI 20270608 PS;DE000BU2D012;2.900000;15.08.2056;0.812471
FGBX SI 20270608 PS;DE000BU2D004;2.500000;15.08.2054;0.754064
FGBX SI 20270608 PS;DE0001102614;1.800000;15.08.2053;0.646925
FGBX SI 20270608 PS;DE0001102572;0.000000;15.08.2052;0.372466
FGBX SI 20270608 PS;DE0001030757;1.800000;15.08.2053;0.646925
FGBX SI 20270908 PS;DE000BU2D004;2.500000;15.08.2054;0.755387
FGBX SI 20270908 PS;DE000BU2D012;2.900000;15.08.2056;0.813388
FGBX SI 20270908 PS;DE0001102614;1.800000;15.08.2053;0.648909
FGBX SI 20270908 PS;DE0001102572;0.000000;15.08.2052;0.376163
FGBX SI 20270908 PS;DE0001030757;1.800000;15.08.2053;0.648909
FOAM SI 20270308 PS;FR0014018OI0;3.250000;25.02.2032;0.884839
FOAM SI 20270308 PS;FR0014002WK3;0.000000;25.11.2031;0.759889
FOAM SI 20270308 PS;FR0014007L00;0.000000;25.05.2032;0.738247
FOAM SI 20270608 PS;FR001400BKZ3;2.000000;25.11.2032;0.818177
FOAM SI 20270608 PS;FR0014007L00;0.000000;25.05.2032;0.749164
FOAM SI 20270608 PS;FR0014018OI0;3.250000;25.02.2032;0.889756
FOAM SI 20270908 PS;FR0014007L00;0.000000;25.05.2032;0.760218
FOAM SI 20270908 PS;FR001400BKZ3;2.000000;25.11.2032;0.825401
FOAT SI 20270308 PS;FR0014018YR0;3.700000;25.11.2036;0.834116
FOAT SI 20270308 PS;FR0014012II5;3.500000;25.11.2035;0.833918
FOAT SI 20270608 PS;FR0014018YR0;3.700000;25.11.2036;0.837289
FOAT SI 20270908 PS;FR0014018YR0;3.700000;25.11.2036;0.840646
"""

# BBSSY au 2026-12-11 (règlement 2026-12-15) : prix clean (KCP) et prix sale (KDP) des quatre titres encore dans leur
# premier coupon, long. Leur coupon couru publié donne le début des intérêts et la date du premier coupon. BU2Z064
# paie ce coupon le 15/02/2027, avant les livraisons de 2027 : son facteur est alors régulier.
BBSSY = {"DE000BU2Z064": (98.370, 101.0714, "2026-01-09", "2027-02-15"),
         "DE000BU2Z072": (98.910, 100.2086, "2026-07-10", "2027-08-15"),
         "DE000BU25075": (99.710, 100.8621, "2026-07-23", "2027-10-08"),
         "DE000BU22155": (100.065, 100.6239, "2026-10-08", "2027-12-13")}
D = pd.Timestamp("2026-12-11")


def test_factor_table_parses_product_delivery_and_maturity():
    fx = F.factors(io.StringIO(EUREX))
    assert len(fx) == 68 and fx["contract"].nunique() == 8
    r = fx[(fx["contract"] == "FGBL") & (fx["isin"] == "DE000BU2Z064")].iloc[0]
    assert r["delivery"] == pd.Timestamp("2027-03-10") and r["maturity"] == pd.Timestamp("2036-02-15")
    assert r["coupon"] == 2.9 and r["cf"] == 0.790223


@pytest.mark.parametrize("isin", sorted(BBSSY))
def test_interest_start_is_read_from_published_accrued(isin):
    clean, dirty, start, first = BBSSY[isin]
    fx = F.factors(io.StringIO(EUREX))
    r = fx[fx["isin"] == isin].iloc[0]
    assert F.interest_start(r["coupon"], r["maturity"], D, dirty - clean) == (pd.Timestamp(start), pd.Timestamp(first))


def test_interest_start_is_none_for_a_regular_coupon():
    # DE0001102614 (1,8 % 15/08/2053) au 2026-12-11 : coupon couru régulier depuis le 15/08/2026
    assert F.interest_start(1.8, pd.Timestamp("2053-08-15"), D, 70.1216 - 69.52) is None


def test_conversion_factors_equal_eurex_published_to_1e6():
    fx = F.factors(io.StringIO(EUREX))
    start = {i: (pd.Timestamp(s), pd.Timestamp(f)) for i, (_, _, s, f) in BBSSY.items()}
    got = [F.conversion_factor(r.coupon, r.maturity, r.delivery, F.notional(r.contract), start.get(r.isin))
           for r in fx.itertuples()]
    err = np.abs(np.array(got) - fx["cf"].to_numpy())
    assert err.max() < 1e-6, fx.assign(err=err).sort_values("err").tail(5)


def test_short_first_coupon_paid_before_delivery_gives_a_regular_factor():
    # 2,5 % 15/02/2037, intérêts depuis le 10/11/2026, premier coupon court le 15/02/2027 : à la livraison de mars,
    # le dernier coupon est le 15/02/2027, pas le début des intérêts.
    c, mat = 2.5, pd.Timestamp("2037-02-15")
    irregular = F.interest_start(c, mat, D, c * 35 / 365)  # couru publié au règlement du 15/12/2026
    assert irregular == (pd.Timestamp("2026-11-10"), pd.Timestamp("2027-02-15"))
    for dd in ("2027-03-10", "2027-06-10"):
        assert F.conversion_factor(c, mat, pd.Timestamp(dd), 6.0, irregular) == F.conversion_factor(
            c, mat, pd.Timestamp(dd), 6.0)


def basis_inputs(repo=2.0):
    fx = pd.DataFrame({"contract": "FGBL", "delivery": pd.Timestamp("2027-03-10"),
                       "isin": ["A", "B"], "coupon": [2.9, 3.0],
                       "maturity": pd.to_datetime(["2036-02-15", "2036-08-15"]), "cf": [0.790223, 0.788289]})
    fut = pd.DataFrame({"date": [D], "contract": "FGBL", "delivery": pd.Timestamp("2027-03-10"), "settle": [124.58]})
    px = pd.DataFrame({"date": D, "isin": ["A", "B"], "clean": [98.37, 98.91], "dirty": [101.0714, 100.2086]})
    return fx, fut, px, pd.DataFrame({"date": [D - pd.Timedelta(days=1)], "repo": [repo]})


def test_basis_gross_is_clean_minus_converted_futures_and_ctd_has_highest_implied_repo():
    b = F.basis(*basis_inputs()).set_index("isin")
    assert b["gross"].to_numpy() == pytest.approx([98.37 - 124.58 * 0.790223, 98.91 - 124.58 * 0.788289])
    assert b["ctd"].sum() == 1 and b["implied_repo"].idxmax() == b.index[b["ctd"]][0]


def test_implied_repo_without_coupon_before_delivery_matches_the_textbook_formula():
    # B (3 % 15/08/2036, premier coupon long depuis le 10/07/2026) : aucun coupon avant la livraison.
    b = F.basis(*basis_inputs()).set_index("isin").loc["B"]
    s, dd = pd.Timestamp("2026-12-15"), pd.Timestamp("2027-03-10")
    ai_dd = 3.0 * (dd - pd.Timestamp("2026-07-10")).days / 365
    invoice = 124.58 * 0.788289 + ai_dd
    assert b["implied_repo"] == pytest.approx(100 * (invoice / 100.2086 - 1) * 360 / (dd - s).days, abs=1e-3)


def test_net_basis_is_zero_when_repo_equals_implied_repo_also_with_a_coupon_before_delivery():
    # A (2,9 % 15/02/2036) paie son premier coupon, long, le 15/02/2027, avant la livraison du 10/03/2027.
    irr = F.basis(*basis_inputs()).set_index("isin")["implied_repo"]
    for isin in "AB":
        b = F.basis(*basis_inputs(repo=irr[isin])).set_index("isin").loc[isin]
        assert b["net"] == pytest.approx(0, abs=1e-9)
        assert b["gross"] - b["carry"] == pytest.approx(b["net"])
