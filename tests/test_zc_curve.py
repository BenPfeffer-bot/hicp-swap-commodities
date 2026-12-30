"""Courbe ZC HICPxT synthétique : courbe jouet calculable à la main, puis provenance des fixings vendus."""
import hashlib
import tomllib

import numpy as np
import pandas as pd
import pytest

from src import breakeven as B
from src import zc_curve as Z

# Saisonnalité connue : ln S(c) = 0,01·cos(2π(c−1)/12), somme nulle sur l'année.
LNS = pd.Series([0.01 * np.cos(2 * np.pi * (c - 1) / 12) for c in range(1, 13)], index=range(1, 13))


def flat(rate_pct: float) -> np.ndarray:
    return np.full(len(Z.PILLARS), np.log1p(rate_pct / 100))


def test_flat_curve_pillars_and_forwards_equal_the_flat_rate():
    out = Z.curve_day(flat(2.0), LNS, base_month=1, i_base=100.0, i_next=100.0 * 1.02 ** (1 / 12) * np.exp(LNS[2] - LNS[1]))
    for p in Z.PILLARS:
        assert out[f"zc_synth_hicpxt_{p}y"] == pytest.approx(2.0, abs=1e-12)
    for name in ("1y1y", "2y3y", "5y5y"):
        assert out[f"fwd_synth_hicpxt_{name}"] == pytest.approx(2.0, abs=1e-12)


def test_expected_index_carries_the_seasonal_factor():
    out = Z.curve_day(flat(2.0), LNS, base_month=1, i_base=100.0, i_next=100.0)
    assert "index_synth_hicpxt_1m" not in out  # B+1 déjà publié
    assert out["index_synth_hicpxt_2m"] == pytest.approx(100 * 1.02 ** (2 / 12) * np.exp(LNS[3] - LNS[1]))
    assert out["index_synth_hicpxt_6m"] == pytest.approx(100 * 1.02 ** 0.5 * np.exp(LNS[7] - LNS[1]))
    assert out["index_synth_hicpxt_12m"] == pytest.approx(102.0)
    assert out["index_synth_hicpxt_120m"] == pytest.approx(100 * 1.02 ** 10)
    assert {f"index_synth_hicpxt_{k}m" for k in Z.INDEX_MONTHS} <= set(out)


def test_carry_is_zero_when_the_print_matches_the_curve_and_negative_when_above():
    expected_next = 100 * 1.02 ** (1 / 12) * np.exp(LNS[2] - LNS[1])
    out = Z.curve_day(flat(2.0), LNS, base_month=1, i_base=100.0, i_next=expected_next)
    for p in Z.PILLARS:
        assert out[f"carry1m_synth_hicpxt_{p}y"] == pytest.approx(0.0, abs=1e-9)
    # Fixing de B+1 publié 0,1 % (en log) au-dessus de l'attendu : la base monte, le taux baisse.
    out = Z.curve_day(flat(2.0), LNS, base_month=1, i_base=100.0, i_next=expected_next * np.exp(0.001))
    for p in Z.PILLARS:
        assert out[f"carry1m_synth_hicpxt_{p}y"] == pytest.approx(1e4 * 1.02 * np.expm1(-0.001 / p))


def test_sloped_curve_forwards_and_roll():
    z = np.log1p(np.array([1.0, 2.0, 2.0, 2.0]) / 100)  # 1y 1 %, puis 2 %
    out = Z.curve_day(z, LNS, base_month=3, i_base=100.0, i_next=100.0 * 1.01 ** (1 / 12) * np.exp(LNS[4] - LNS[3]))
    assert out["fwd_synth_hicpxt_1y1y"] == pytest.approx(100 * (1.02 ** 2 / 1.01 - 1))
    assert out["fwd_synth_hicpxt_5y5y"] == pytest.approx(2.0)
    # 1y : z(13/12) interpolé entre z(1) et z(2) ; base suivante au niveau attendu (1 % sur un mois).
    z13 = z[0] + (z[1] - z[0]) / 12
    roll = (z13 * 13 / 12 - z[0] / 12) - z[0]
    assert out["carry1m_synth_hicpxt_1y"] == pytest.approx(1e4 * (np.expm1(z[0] + roll) - 0.01))


def test_cash_pillars_interpolate_flat_extrapolate_and_skip_missing_bonds():
    d1, d2, d3 = pd.to_datetime(["2026-01-05", "2026-01-06", "2026-01-07"])
    day = {"isin": ["A", "B", "C"], "resid_y": [3.0, 6.0, 20.0], "b_sa": [1.0, 2.0, 2.5]}
    bl = pd.concat([pd.DataFrame({"date": d, **day}) for d in (d1, d3)]
                   + [pd.DataFrame({"date": d2, **day}).drop(index=1)])
    cp = Z.cash_pillars(bl)
    assert list(cp["date"]) == [d1, d3]  # B en vie mais absent le 2026-01-06 : pas de valeur
    row = cp.iloc[0]
    assert row[1] == pytest.approx(1.0) and row[2] == pytest.approx(1.0)  # plat sous le titre le plus court
    assert row[5] == pytest.approx(1 + 2 / 3)
    assert row[10] == pytest.approx(2.0 + 0.5 * 4 / 14)
    assert (row["lo"], row["hi"]) == (3.0, 20.0)


def test_cash_pillars_are_prefix_stable_across_a_quote_gap():
    dates = pd.date_range("2026-01-01", periods=3, tz="Europe/Berlin")
    rows = [(d, isin, 2.0, t) for d in dates for isin, t in [("A", 1), ("B", 5), ("C", 10)]
            if d != dates[1] or isin != "C"]
    bl = pd.DataFrame(rows, columns=["date", "isin", "b_sa", "resid_y"])
    prefix = Z.cash_pillars(bl.iloc[:5])
    full = Z.cash_pillars(bl)
    pd.testing.assert_frame_equal(prefix, full[full["date"] <= dates[1]])
    assert full["date"].tolist() == [dates[0], dates[2]]


def test_cash_pillars_require_a_bond_only_from_first_quote_through_180_days_at_settlement():
    dates = pd.bdate_range("2025-10-13", periods=4, tz="Europe/Berlin")
    rows = [(d, isin, 2.0, t) for d in dates for isin, t in [("DE0001030559", 4), ("DE0001030583", 7)]]
    rows.append((dates[1], "DE0001030567", 1.5, 0.5))
    bl = pd.DataFrame(rows, columns=["date", "isin", "b_sa", "resid_y"])
    # Oct 15 settles Oct 17, exactly 180 days before maturity. Oct 16 settles Oct 20.
    assert Z.cash_pillars(bl)["date"].tolist() == [dates[0], dates[1], dates[3]]


def test_build_uses_base_month_and_last_known_fixing():
    months = pd.date_range("2000-01-01", "2026-12-01", freq="MS")
    fix = pd.Series(100 * np.exp(0.0015 * np.arange(len(months))), index=months)
    cp = pd.DataFrame({"date": [pd.Timestamp("2026-11-27")], 1: 2.0, 2: 2.0, 5: 2.0, 10: 2.0, "lo": 3.35, "hi": 19.4})
    long = Z.build(cp, fix)
    got = long.set_index("series_id")["value"]
    assert got["zc_synth_hicpxt_1y"] == pytest.approx(100 * np.expm1(0.02))
    # Base = août 2026 (novembre − 3) : l'indice attendu à 12 mois vaut I_B·(1 + zc 1y) à pilier entier.
    assert got["index_synth_hicpxt_12m"] == pytest.approx(fix[pd.Timestamp("2026-08-01")] * (1 + got["zc_synth_hicpxt_1y"] / 100))
    assert set(long["date"]) == {pd.Timestamp("2026-11-27")}
    assert [got[f"extrap_synth_hicpxt_{p}y"] for p in Z.PILLARS] == [1.0, 1.0, 0.0, 0.0]


def test_iota_is_added_to_the_cash_breakeven():
    months = pd.date_range("2000-01-01", "2026-12-01", freq="MS")
    fix = pd.Series(100.0, index=months)
    cp = pd.DataFrame({"date": [pd.Timestamp("2026-11-27")], 1: 1.0, 2: 1.0, 5: 1.0, 10: 1.0, "lo": 0.5, "hi": 20.0})
    iota = {1: 0.0, 2: 0.0, 5: 10.0, 10: 25.0}
    got = Z.build(cp, fix, iota_bp=iota).set_index("series_id")["value"]
    cash = 100 * np.expm1(0.01)  # b_sa continu 1 % -> annuel
    assert got["zc_synth_hicpxt_1y"] == pytest.approx(cash)
    assert got["zc_synth_hicpxt_5y"] == pytest.approx(cash + 0.10)
    assert got["zc_synth_hicpxt_10y"] == pytest.approx(cash + 0.25)


def test_load_fixings_splices_first_publications_into_base_2025(tmp_path):
    head = "index_id,ref_month,base,value,vintage,revision,publisher,published_on,source_key,retrieved_on\n"
    rows = [f"HICPXT_EA,2025-{m:02d},2015=100,{120 + m},final,0,EUROSTAT,,x,2026-11-30\n" for m in range(1, 13)]
    rows += ["HICPXT_EA,2025-12,2015=100,999,revised,1,EUROSTAT,,x,2026-11-30\n",
             "HICPXT_EA,2025-12,2025=100,77.0,final,0,EUROSTAT,,x,2026-11-30\n",  # série actuelle rebasée : ignorée
             "HICPXT_EA,2026-01,2015=100,130.0,final,0,EUROSTAT,,x,2026-11-30\n",  # ancienne base après rebasage : ignorée
             "HICPXT_EA,2026-01,2025=100,103.0,final,0,EUROSTAT,,x,2026-11-30\n"]
    (csv := tmp_path / "f.csv").write_text(head + "".join(rows))
    s = Z.load_fixings(csv)
    assert list(s.index) == list(pd.date_range("2025-01-01", "2026-01-01", freq="MS"))
    assert s["2025"].mean() == pytest.approx(100.0)
    assert s[pd.Timestamp("2025-12-01")] == pytest.approx(132 * 100 / 126.5)
    assert s[pd.Timestamp("2026-01-01")] == 103.0


def test_vendored_fixings_are_first_publications():
    s = np.log(Z.load_fixings())
    # Nov. 2018 : −19,2 bp en première publication (104,30 → 104,10), −56,6 bp dans la série révisée.
    assert s[pd.Timestamp("2018-11-01")] - s[pd.Timestamp("2018-10-01")] == pytest.approx(np.log(104.10 / 104.30))


def test_vendored_fixings_match_sources_toml():
    entry = tomllib.loads((Z.VENDOR / "SOURCES.toml").read_text())["iice_hicpxt_ea"]
    assert (Z.VENDOR / entry["path"]) == Z.FIXINGS
    assert hashlib.sha256(Z.FIXINGS.read_bytes()).hexdigest() == entry["sha256"]
    s = Z.load_fixings()
    assert s.index.is_monotonic_increasing and len(s) >= 12 * 10 + 1


def test_snapshots_have_observation_shape(tmp_path):
    raw = tmp_path / "raw.parquet"
    raw.write_bytes(b"raw")
    long = pd.DataFrame({"date": pd.to_datetime(["2026-11-27"] * 3),
                         "series_id": ["zc_synth_hicpxt_1y", "fwd_synth_hicpxt_1y1y", "carry1m_synth_hicpxt_1y"],
                         "value": [2.0, 2.1, -0.5]})
    paths = Z.write_snapshots(long, tmp_path / "snap", inputs=[raw], vintage_from=[raw])
    assert sorted(p.name for p in paths) == sorted(Z.SNAPSHOTS.values())
    sources = tomllib.loads((tmp_path / "snap" / "SOURCES.toml").read_text())
    for p in paths:
        df = pd.read_csv(p)
        assert list(df.columns) == ["series_id", "ref_period", "value", "available_at", "source_key", "vintage", "sha256"]
        assert len(df) == 1 and str(pd.to_datetime(df["available_at"]).dt.tz) == "UTC"
        assert sources[df["source_key"].iloc[0]]["sha256"] == hashlib.sha256(p.read_bytes()).hexdigest()


def test_iota_sensitivity_shifts_spot_pillars_one_for_one():
    months = pd.date_range("2000-01-01", "2026-12-01", freq="MS")
    fix = pd.Series(100 * np.exp(0.0015 * np.arange(len(months))), index=months)
    cp = pd.DataFrame({"date": pd.to_datetime(["2026-11-26", "2026-11-27"]), 1: 1.0, 2: 1.5, 5: 2.0, 10: 2.5,
                       "lo": 0.5, "hi": 20.0})
    t = Z.iota_sensitivity(cp, fix)
    assert list(t.index) == list(Z.IOTA_GRID_BP) and list(t.columns) == list(Z.IOTA_SERIES)
    base = Z.build(cp.tail(1), fix).set_index("series_id")["value"]
    assert t.loc[0].to_dict() == base[list(Z.IOTA_SERIES)].to_dict()
    for p in Z.PILLARS:
        assert t[f"zc_synth_hicpxt_{p}y"].to_numpy() == pytest.approx(base[f"zc_synth_hicpxt_{p}y"] + np.array(Z.IOTA_GRID_BP) / 100)
    assert (t["fwd_synth_hicpxt_5y5y"].diff().dropna() > 0).all()


FIXING_ROWS = "index_id,ref_month,base,value,vintage,revision,publisher,published_on,source_key,retrieved_on\n" + "".join(
    f"HICPXT_EA,{m:%Y-%m},{'2015' if m.year < 2026 else '2025'}=100,{100 + i / 10},final,0,EUROSTAT,"
    f"{'' if m.year < 2016 else f'{m + pd.DateOffset(months=1):%Y-%m}-20T10:00:00Z'},x,2026-11-30\n"
    for i, m in enumerate(pd.date_range("2005-01-01", "2026-10-01", freq="MS")))


def test_strict_fixings_keep_only_dated_values_at_the_same_level(tmp_path):
    (csv := tmp_path / "f.csv").write_text(FIXING_ROWS)
    full, strict = Z.load_fixings(csv), Z.load_fixings(csv, strict=True)
    assert full.index[0] == pd.Timestamp("2005-01-01")  # l'historique non daté reste dans la version normale
    assert strict.index[0] == pd.Timestamp("2016-01-01")
    pd.testing.assert_series_equal(strict, full["2016-01-01":], check_freq=False)


def test_outputs_built_on_undated_fixings_carry_the_label_into_the_csv(tmp_path):
    (csv := tmp_path / "f.csv").write_text(FIXING_ROWS)
    full = Z.load_fixings(csv)
    undated = full.index.difference(Z.load_fixings(csv, strict=True).index)
    # Fenêtre de 10 ans à L : décembre 2015 y est encore le 2026-02-27 (L = 2025-12), plus le 2026-03-02 (L = 2026-01).
    cp = pd.DataFrame({"date": pd.to_datetime(["2026-02-27", "2026-03-02"]), 1: 2.0, 2: 2.0, 5: 2.0, 10: 2.0,
                       "lo": 0.5, "hi": 20.0})
    (raw := tmp_path / "raw").write_bytes(b"raw")
    paths = Z.write_snapshots(Z.label_undated(Z.build(cp, full), undated), tmp_path / "snap", [raw], [raw])
    out = pd.concat([pd.read_csv(p, keep_default_na=False) for p in paths])
    labelled = out[out["fixings_publication"] == "date de publication inconnue"]
    assert set(labelled["ref_period"]) == {"2026-02-27"}
    # Entre années entières la saisonnalité s'annule : ni taux, ni forwards, et des indices 12, 24, 60 et 120 mois
    # il ne reste que I_B (novembre 2025, daté).
    whole_years = {f"index_synth_hicpxt_{k}m" for k in (12, 24, 60, 120)}
    assert set(labelled["series_id"]) == {s for s in out["series_id"] if s.startswith(("index_", "carry1m_"))} - whole_years
    assert set(out["fixings_publication"]) == {"", "date de publication inconnue"}


def test_a_value_is_labelled_if_and_only_if_an_undated_fixing_moves_it(tmp_path):
    (csv := tmp_path / "f.csv").write_text(FIXING_ROWS)
    full = Z.load_fixings(csv)
    undated = full.index.difference(Z.load_fixings(csv, strict=True).index)
    # Base B : 2015-03 (non datée), 2015-12 (dernière non datée), 2016-01 (première datée), 2025-11, 2025-12.
    cp = pd.DataFrame({"date": pd.to_datetime(["2015-06-15", "2016-03-15", "2016-04-15", "2026-02-27", "2026-03-02"]),
                       1: 1.0, 2: 1.5, 5: 2.0, 10: 2.5, "lo": 0.5, "hi": 20.0})
    long = Z.label_undated(Z.build(cp, full), undated)
    moved = np.zeros(len(long), dtype=bool)
    for m in undated:
        bumped = full.copy()
        bumped[m] *= 1.01
        moved |= ~np.isclose(Z.build(cp, bumped)["value"], long["value"], rtol=1e-9, atol=1e-9)
    wrong = long[moved != (long["fixings_publication"] == Z.UNDATED)]
    assert wrong.empty, wrong[["date", "series_id", "fixings_publication"]].to_string()
    assert moved.any() and not moved.all()


def test_strict_curve_never_moves_with_a_fixing_published_later(tmp_path, monkeypatch):
    dates = pd.to_datetime(["2017-03-15", "2025-11-12", "2026-01-14"])  # le dernier précède le final de décembre 2025
    rows = [(d, i, item, 100.0 if item == "KCP" else B.isma_yield(i, B._settle(d), 100.0))
            for d in dates for i, t in B.BONDS.items() if pd.Timestamp(t["dated"]) <= d < pd.Timestamp(t["maturity"]) - pd.DateOffset(years=1)
            for item in ("KCP", "REN")]
    sv = pd.DataFrame([[2.0, -1.0, 0.0, 0.0, 1.5, 5.0]] * len(dates), columns=B.SV_COLS).assign(date=dates)
    raw = {"linkers": pd.DataFrame(rows, columns=["date", "isin", "item", "value"]), "bbk_sv": sv, "ecb_sv": sv}
    load, csv = Z.load_fixings, tmp_path / "f.csv"
    monkeypatch.setattr(Z, "load_fixings", lambda strict: load(csv, strict=strict))

    def curve(text):
        csv.write_text(text)
        return Z.strict_curve(raw)
    ref = curve(FIXING_ROWS)
    assert set(ref["date"]) == set(dates)
    moved = {}
    for line in FIXING_ROWS.splitlines()[1:]:
        cells = line.split(",")
        if not cells[7]:
            continue
        past = ref["date"] < pd.Timestamp(cells[7][:10])
        cells[3] = str(float(cells[3]) * 1.01)
        if past.any():
            got = curve(FIXING_ROWS.replace(line, ",".join(cells)))["value"]
            hit = past & ~np.isclose(got, ref["value"], rtol=1e-9, atol=1e-9)
            if hit.any():
                moved[cells[1]] = sorted(ref.loc[hit, "series_id"].unique())
    assert not moved, {m: len(s) for m, s in moved.items()}


def test_build_leaves_out_dates_without_twelve_seasonal_months():
    fix = pd.Series(100.0, index=pd.date_range("2016-01-01", "2017-06-01", freq="MS"))
    cp = pd.DataFrame({"date": pd.to_datetime(["2017-02-28", "2017-03-01"]), 1: 2.0, 2: 2.0, 5: 2.0, 10: 2.0,
                       "lo": 0.5, "hi": 20.0})
    assert set(Z.build(cp, fix)["date"]) == {pd.Timestamp("2017-03-01")}  # L = 2017-01 : première année complète


def test_vendored_dated_fixings_were_out_when_the_m_plus_2_rule_uses_them():
    f = pd.read_csv(Z.FIXINGS, dtype=str).dropna(subset=["published_on"])
    known_from = (pd.PeriodIndex(f["ref_month"], freq="M") + 2).to_timestamp().tz_localize("Europe/Berlin")
    assert len(f) >= 130 and (pd.to_datetime(f["published_on"], utc=True).to_numpy() < known_from.tz_convert("UTC").to_numpy()).all()
    assert Z.load_fixings(strict=True).index[0] == pd.Timestamp("2016-01-01")


def test_gap_table_reports_bp_per_maturity():
    d = [pd.Timestamp("2020-01-02")] * 3
    ids = ["zc_synth_hicpxt_1y", "carry1m_synth_hicpxt_1y", "index_synth_hicpxt_2m"]
    normal = pd.DataFrame({"date": d, "series_id": ids, "value": [2.0, 5.0, 100.0]})
    t = Z.strict_gap(normal, normal.assign(value=[2.01, 3.0, 100.1]))
    assert t["moyen"].to_dict() == pytest.approx({ids[0]: 1.0, ids[1]: -2.0, ids[2]: 10.0})
