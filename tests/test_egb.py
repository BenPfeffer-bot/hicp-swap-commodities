"""Nominaux EGB : courbe Bund depuis Svensson, spreads ES quotidiens et 10 ans mensuels BCE, sur données jouets."""
import hashlib
import tomllib

import numpy as np
import pandas as pd
import pytest

from src import breakeven as B
from src import egb as E

D1, D2 = pd.Timestamp("2026-12-04"), pd.Timestamp("2026-12-07")  # vendredi, lundi


def sv(dates, b0=2.0, b1=0.0, b2=0.0, b3=0.0):
    return pd.DataFrame({"date": dates, "B0": b0, "B1": b1, "B2": b2, "B3": b3, "T1": 1.5, "T2": 10.0})


def test_flat_svensson_gives_flat_zc_and_annual_par():
    got = E.bund_curve(sv([D1])).set_index("series_id")["value"]
    for T in E.PILLARS:
        assert got[f"bund_zc_{T}y"] == pytest.approx(2.0)
        assert got[f"bund_par_{T}y"] == pytest.approx(100 * np.expm1(0.02))


def test_par_yield_matches_hand_formula_on_a_sloped_curve():
    curve = sv([D1], b0=3.0, b1=-2.0)
    got = E.bund_curve(curve).set_index("series_id")["value"]
    z = lambda t: 3.0 - 2.0 * (1 - np.exp(-t / 1.5)) / (t / 1.5)  # noqa: E731
    d = {t: np.exp(-z(t) * t / 100) for t in (1, 2)}
    assert got["bund_zc_2y"] == pytest.approx(z(2))
    assert got["bund_par_2y"] == pytest.approx(100 * (1 - d[2]) / (d[1] + d[2]))


BDE_CSV = '''"CÓDIGO DE LA SERIE",D_DTES00B7,D_G0B1F0ZO,D_G0B1F0ZP
"NÚMERO SECUENCIAL",1,2,3
"ALIAS DE LA SERIE","a","b","c"
"DESCRIPCIÓN DE LA SERIE","x","5 Años","10 Años"
"DESCRIPCIÓN DE LAS UNIDADES","Porcentaje","Porcentaje","Porcentaje"
"FRECUENCIA","DIARIA","DIARIA","DIARIA"
"04 DIC 2026",2.6,3.316,3.747
"06 DIC 2026","_","_","_"
"07 DIC 2026",2.7,"_",3.800
"FUENTE","","",""
"NOTAS","","",""
'''


def test_parse_bde_keeps_5y_10y_and_drops_gaps():
    got = E.parse_bde(BDE_CSV)
    assert list(got.columns) == ["date", "tenor", "value"]
    assert got.to_dict("records") == [{"date": D1, "tenor": 5, "value": 3.316}, {"date": D1, "tenor": 10, "value": 3.747},
                                      {"date": D2, "tenor": 10, "value": 3.8}]


def test_es_spreads_against_bund_par_with_publication_lag():
    curve = E.bund_curve(sv([D1, D2], b0=2.9))
    par10 = 100 * np.expm1(0.029)
    got = E.es_spreads(E.parse_bde(BDE_CSV), curve)
    s = got.set_index(["series_id", "date"])
    assert s.loc[("spread_es_de_10y", D1), "value"] == pytest.approx(100 * (3.747 - par10))
    assert s.loc[("spread_es_de_10y", D2), "value"] == pytest.approx(100 * (3.8 - par10))
    assert ("spread_es_de_5y", D2) not in s.index
    # vendredi 4 + 2 jours de publication = mercredi 9 (mardi 8 férié en Espagne), 10:00 UTC
    assert s.loc[("spread_es_de_10y", D1), "available_at"] == pd.Timestamp("2026-12-09 10:00", tz="UTC")


def test_monthly_10y_spreads_from_ecb_convergence_yields():
    irs = pd.DataFrame({"month": pd.Timestamp("2026-11-01"), "country": ["DE", "FR", "IT", "ES"],
                        "value": [3.0, 3.6, 3.9, 3.85]})
    got = E.irs_spreads(irs).set_index("series_id")
    assert got.loc["spread_fr_de_10y_m", "value"] == pytest.approx(60.0)
    assert got.loc["spread_it_de_10y_m", "value"] == pytest.approx(90.0)
    assert got.loc["spread_es_de_10y_m", "value"] == pytest.approx(85.0)
    assert (got["date"] == pd.Timestamp("2026-11-01")).all()
    assert (got["available_at"] == pd.Timestamp("2026-12-14 23:00", tz="UTC")).all()  # 15 déc. minuit Berlin


def test_snapshots_have_observation_shape(tmp_path):
    raw = tmp_path / "raw.parquet"
    raw.write_bytes(b"raw")
    curve = E.bund_curve(sv([D1]))
    irs = pd.DataFrame({"month": pd.Timestamp("2026-11-01"), "country": ["DE", "FR"], "value": [3.0, 3.6]})
    spreads = pd.concat([E.es_spreads(E.parse_bde(BDE_CSV), E.bund_curve(sv([D1, D2]))), E.irs_spreads(irs)])
    ea = E.ea_curve(sv([D1], b0=2.5))
    paths = E.write_snapshots(curve, ea, spreads, tmp_path / "snap", inputs=[raw])
    sources = tomllib.loads((tmp_path / "snap" / "SOURCES.toml").read_text())
    for p in paths:
        df = pd.read_csv(p)
        assert list(df.columns) == ["series_id", "ref_period", "value", "available_at", "source_key", "vintage", "sha256"]
        at = pd.to_datetime(df["available_at"])
        assert str(at.dt.tz) == "UTC" and (at > pd.to_datetime(df["ref_period"]).dt.tz_localize("UTC")).all()
        assert sources[df["source_key"].iloc[0]]["sha256"] == hashlib.sha256(p.read_bytes()).hexdigest()
    assert pd.read_csv(paths[1])["available_at"].iloc[0] == "2026-12-07 11:00:00+00:00"
    m = pd.read_csv(paths[2]).set_index("series_id")
    assert m.loc["spread_fr_de_10y_m", "available_at"] == "2026-12-14 23:00:00+00:00"


def test_es_availability_skips_target_and_spanish_holidays():
    d = pd.to_datetime(["2026-12-23", "2026-12-04", "2026-10-09"])  # Noël ; 8 déc. ; 12 oct. (Fiesta Nacional)
    bde = pd.DataFrame({"date": d, "tenor": 10, "value": 3.5})
    got = E.es_spreads(bde, E.bund_curve(sv(d))).set_index("date")["available_at"]
    assert got[d[0]] == pd.Timestamp("2026-12-28 10:00", tz="UTC")  # 24 puis lundi 28 (25 férié, week-end)
    assert got[d[1]] == pd.Timestamp("2026-12-09 10:00", tz="UTC")  # lundi 7 puis mercredi 9 (8 férié ES)
    assert got[d[2]] == pd.Timestamp("2026-10-14 10:00", tz="UTC")  # mardi 13 puis mercredi 14 (lundi 12 férié ES)
    holy = pd.Timestamp("2026-03-31")  # Jeudi saint 2, Vendredi saint 3, lundi de Pâques 6 (TARGET)
    got = E.es_spreads(bde.assign(date=holy), E.bund_curve(sv([holy])))
    assert got["available_at"].iloc[0] == pd.Timestamp("2026-04-07 10:00", tz="UTC")
    on_holiday = E.es_spreads(bde.assign(date=pd.Timestamp("2026-12-08")), E.bund_curve(sv([pd.Timestamp("2026-12-08")])))
    assert on_holiday["available_at"].iloc[0] == pd.Timestamp("2026-12-10 10:00", tz="UTC")  # observé le 2026-12-10


def test_write_observations_rejects_naive_available_at(tmp_path):
    raw = tmp_path / "raw"
    raw.write_bytes(b"x")
    obs = pd.DataFrame({"series_id": ["s"], "ref_period": [D1], "value": [1.0], "available_at": [D2]})
    with pytest.raises(ValueError, match="UTC"):
        B.write_observations(obs, tmp_path / "o.csv", "k", [raw], [raw])


def test_compare_quotes_against_bund_curve_and_country_spread():
    d = pd.Timestamp("2026-12-07")
    mat = pd.Timestamp("2031-12-15")
    s = B._settle(d)
    t, cf, ai, frac = B.cashflows(2.5, mat, s)
    on_curve = (cf * np.exp(-0.03 * t)).sum() - ai  # prix clean d'un titre sur une courbe plate à 3 % continu
    model = B.ytm(cf, frac, on_curve + ai)
    q = pd.DataFrame({"date": d, "bond_id": ["DE0000000001", "DE0000000001", "FR0000000001", "XX0000000001"],
                      "maturity": mat, "coupon": 2.5, "price": [on_curve, np.nan, np.nan, np.nan],
                      "yield": [np.nan, model + 0.05, model + 0.60, model]})
    spreads = pd.DataFrame({"date": pd.to_datetime(["2026-10-01", "2026-11-01"]), "series_id": "spread_fr_de_10y_m",
                            "value": [60.0, 99.0],
                            "available_at": pd.to_datetime(["2026-11-14 23:00", "2026-12-14 23:00"]).tz_localize("UTC")})
    got = E.compare_quotes(q, sv([d, D1], b0=3.0), spreads)
    assert got["error_bp"].iloc[:3].tolist() == pytest.approx([0.0, 5.0, 0.0], abs=1e-6)  # 99 bp publié après d : ignoré
    assert np.isnan(got["error_bp"].iloc[3])  # pas de spread pour cet émetteur
    assert got["years"].iloc[0] == pytest.approx(t[-1])
    assert np.isnan(E.compare_quotes(q.assign(date=pd.Timestamp("2026-12-08")), sv([d], b0=3.0), spreads)["error_bp"]).all()
    bad = E.compare_quotes(q.iloc[:1].assign(price=5.0, date=pd.Timestamp("2026-12-07T00:00Z")), sv([d], b0=3.0), spreads)
    assert np.isnan(bad["error_bp"].iloc[0]) and bad["model_yield"].iloc[0] == pytest.approx(model)  # prix inconvertible
    tab = E.error_table(got)
    assert tab.loc[(d, "DE", "5y"), ["quotes", "bonds", "median_bp"]].tolist() == pytest.approx([2, 1, 2.5])


def test_ecb_curves_count_from_noon_berlin_next_target_day():
    d = pd.Series(pd.to_datetime(["2026-12-11", "2026-12-24", "2026-07-01"]))  # vendredi ; veille de Noël ; été
    assert E.ecb_available_at(d).tolist() == [pd.Timestamp("2026-12-14 11:00", tz="UTC"),  # observé le 2026-12-14
                                              pd.Timestamp("2026-12-28 11:00", tz="UTC"),  # 25 et 26 fériés TARGET
                                              pd.Timestamp("2026-07-02 10:00", tz="UTC")]


def test_ea_curve_is_the_bund_formula_under_ea_ids():
    got = E.ea_curve(sv([D1], b0=3.0, b1=-1.0)).set_index("series_id")
    de = E.bund_curve(sv([D1], b0=3.0, b1=-1.0)).set_index("series_id")["value"]
    assert got.loc["ea_par_10y", "value"] == pytest.approx(de["bund_par_10y"])
    assert got.loc["ea_zc_30y", "value"] == pytest.approx(de["bund_zc_30y"])
    assert (got["available_at"] == pd.Timestamp("2026-12-07 11:00", tz="UTC")).all()


def test_ea_spreads_against_aaa_bund_and_spain():
    ea, aaa, de = E.ea_curve(sv([D1, D2], b0=3.0)), E.bund_curve(sv([D1], b0=2.5)), E.bund_curve(sv([D1, D2], b0=2.4))
    got = E.ea_spreads(ea, aaa, de, E.parse_bde(BDE_CSV)).set_index(["series_id", "date"])
    par = lambda r: 100 * np.expm1(r / 100)  # noqa: E731
    assert got.loc[("spread_ea_aaa_10y", D1), "value"] == pytest.approx(100 * (par(3.0) - par(2.5)))
    assert ("spread_ea_aaa_10y", D2) not in got.index  # pas de courbe AAA ce jour-là
    assert got.loc[("spread_ea_de_2y", D2), "value"] == pytest.approx(100 * (par(3.0) - par(2.4)))
    assert got.loc[("spread_es_ea_10y", D2), "value"] == pytest.approx(100 * (3.8 - par(3.0)))
    assert got.loc[("spread_ea_de_30y", D1), "available_at"] == pd.Timestamp("2026-12-07 11:00", tz="UTC")
    assert got.loc[("spread_es_ea_10y", D1), "available_at"] == pd.Timestamp("2026-12-09 10:00", tz="UTC")  # BdE plus tard


def test_fetch_ecb_all_issuers_svensson(monkeypatch):
    keys = []

    def fake(url, **params):
        keys.append(url)
        return pd.DataFrame({"TIME_PERIOD": ["2026-12-11"], "OBS_VALUE": [float(len(keys))]})

    monkeypatch.setattr(B, "_ecb_csv", fake)
    got = E.fetch_ecb_all()
    assert all(".G_N_C.SV_C_YM." in k for k in keys) and len(keys) == 6
    assert got.to_dict("records") == [{"date": pd.Timestamp("2026-12-11"), "B0": 1.0, "B1": 2.0, "B2": 3.0, "B3": 4.0,
                                       "T1": 5.0, "T2": 6.0}]
