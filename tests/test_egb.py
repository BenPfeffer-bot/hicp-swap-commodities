"""Nominaux EGB : courbe Bund depuis Svensson, spreads ES quotidiens et 10 ans mensuels BCE, sur données jouets."""
import hashlib
import tomllib

import numpy as np
import pandas as pd
import pytest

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
    # vendredi + 2 jours ouvrés = mardi, 10:00 UTC
    assert s.loc[("spread_es_de_10y", D1), "available_at"] == pd.Timestamp("2026-12-08 10:00", tz="UTC")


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
    paths = E.write_snapshots(curve, spreads, tmp_path / "snap", inputs=[raw])
    sources = tomllib.loads((tmp_path / "snap" / "SOURCES.toml").read_text())
    for p in paths:
        df = pd.read_csv(p)
        assert list(df.columns) == ["series_id", "ref_period", "value", "available_at", "source_key", "vintage", "sha256"]
        at = pd.to_datetime(df["available_at"])
        assert str(at.dt.tz) == "UTC" and (at > pd.to_datetime(df["ref_period"]).dt.tz_localize("UTC")).all()
        assert sources[df["source_key"].iloc[0]]["sha256"] == hashlib.sha256(p.read_bytes()).hexdigest()
    m = pd.read_csv(paths[1]).set_index("series_id")
    assert m.loc["spread_fr_de_10y_m", "available_at"] == "2026-12-14 23:00:00+00:00"
