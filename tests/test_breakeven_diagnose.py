import hashlib

import pandas as pd
import pytest

from src import breakeven as B
from src import zc_curve as Z


@pytest.fixture
def reference(tmp_path, monkeypatch):
    dates = pd.to_datetime(["2017-02-15", "2019-01-15", "2019-02-15", "2019-03-15", "2019-04-15"])
    quotes = [(d, isin, "KCP", 100.0) for d in dates for isin, b in B.BONDS.items() if pd.Timestamp(b["dated"]) <= d]
    nominal = pd.DataFrame({"date": dates, "B0": [4.0, 2.0, 2.5, 2.3, 2.1], "B1": 0.0, "B2": 0.0,
                            "B3": 0.0, "T1": 1.0, "T2": 2.0})
    raw = {"linkers": pd.DataFrame(quotes, columns=["date", "isin", "item", "value"]),
           "bbk_sv": nominal, "ecb_sv": nominal,
           "hicpxt": pd.DataFrame({"month": pd.date_range("2010-01", "2019-04", freq="MS"), "hicpxt": 100.0})}
    monkeypatch.setattr(B, "_load_raw", lambda: raw)
    monkeypatch.setattr(B, "ROOT", tmp_path)
    monkeypatch.setattr(B, "REPORT_DIR", tmp_path)
    monkeypatch.setattr(B, "PROCESSED", tmp_path / "data/processed/breakeven.parquet")
    monkeypatch.setattr(B, "DIAGNOSE_MD", tmp_path / "diagnose.md")
    bl = B.bond_level(raw)
    bl.to_parquet(tmp_path / "bond_level.parquet")
    be = B.interpolate_tenors(bl, dates)
    B.PROCESSED.parent.mkdir(parents=True)
    be.to_parquet(B.PROCESSED)
    return be


def test_diagnose_preserves_default_breakevens_and_appends_strict_pillars(reference):
    # Default output and diagnostic before the comparison was added.
    assert reference["be_zc"].dropna().tolist() == pytest.approx([
        3.809206098149, 1.618842307531, 1.898102820845, 2.108331893357, 2.397604373936,
        1.901305140120, 2.197804948089, 1.693475675711, 1.998005232449,
    ], abs=1e-12)
    assert B.cmd_diagnose() == 0
    original, _, section = B.DIAGNOSE_MD.read_bytes().partition(b"\n## HICPxT")
    assert hashlib.sha256(original).hexdigest() == "6192175b3b0d4a129953afb7f2976fa9247e5c67667353073e510f3246f29e60"
    pd.testing.assert_frame_equal(pd.read_parquet(B.PROCESSED), reference, check_exact=True)
    text = section.decode()
    assert "premières publications d’iice" in text
    assert "fenêtres de saisonnalité plus courtes" in text
    assert "stricte − actuelle" in text
    assert "| 1y | 4 | 1 | 2.1229 | 2.2501 | +12.7 | 14.3 |" in text
    assert "| 2y | 4 | 1 | 2.1229 | 2.2501 | +12.7 | 14.3 |" in text
    assert "| 5y | 4 | 1 | 2.1229 | 2.2354 | +11.3 | 12.7 |" in text
    assert "| 10y | 4 | 1 | 1.8305 | 1.8856 | +5.5 | 6.2 |" in text


@pytest.mark.parametrize(("start", "counts"), [
    ("2016", "2 | 3"),  # The missing month rules out its use as both the latest fixing and the base.
    ("2018", "0 | 5 | — | — | — | —"),  # Too few monthly changes to estimate seasonality.
    ("2020", "0 | 5 | — | — | — | —"),  # No dated fixing yet.
])
def test_diagnose_counts_missing_strict_dates(reference, monkeypatch, start, counts):
    dated = Z.load_fixings(strict=True).drop(pd.Timestamp("2018-12-01"))[start:]
    full = Z.load_fixings()
    monkeypatch.setattr(Z, "load_fixings", lambda strict=False: dated if strict else full)
    assert B.cmd_diagnose() == 0
    report = B.DIAGNOSE_MD.read_text()
    for p in Z.PILLARS:
        assert f"| {p}y | {counts} |" in report


def test_diagnose_reprices_both_curves_after_a_cache_refresh(reference):
    raw = B._load_raw()
    raw["bbk_sv"] = raw["bbk_sv"].assign(B0=raw["bbk_sv"]["B0"] + 1)
    assert B.cmd_diagnose() == 0
    row = next(line for line in B.DIAGNOSE_MD.read_text().splitlines() if line.startswith("| 1y |"))
    assert "| +12.8 |" in row


def test_strict_reprices_both_curves_after_a_cache_refresh(reference, monkeypatch, capsys):
    monkeypatch.setattr(Z, "BOND_LEVEL", B.REPORT_DIR / "bond_level.parquet")
    raw = B._load_raw()
    raw["bbk_sv"] = raw["bbk_sv"].assign(B0=raw["bbk_sv"]["B0"] + 1)
    monkeypatch.setattr(B, "_load_raw", iter([raw]).__next__)

    assert Z.cmd_strict() == 0
    row = next(line for line in capsys.readouterr().out.splitlines() if line.startswith("zc_synth_hicpxt_1y"))
    assert row.split()[1:3] == ["4", "12.85"]


def test_strict_reports_stale_eurostat_after_quotes_advance(reference, monkeypatch, capsys):
    monkeypatch.setattr(Z, "BOND_LEVEL", B.REPORT_DIR / "bond_level.parquet")
    raw = B._load_raw()
    raw["hicpxt"] = raw["hicpxt"][raw["hicpxt"]["month"] < "2019-02-01"]
    assert Z.cmd_strict() == 1
    assert "2019-02" in capsys.readouterr().err


@pytest.mark.parametrize("missing", ["nominal", "second_linker"])
def test_no_strict_pillars_after_quote_filters(reference, monkeypatch, capsys, missing):
    raw = B._load_raw()
    if missing == "nominal":
        raw["bbk_sv"] = raw["bbk_sv"].iloc[:-1]
    else:
        quotes = raw["linkers"]
        raw["linkers"] = quotes[(quotes["date"] < quotes["date"].max()) | (quotes["isin"] == quotes["isin"].iloc[0])]
    dated, full = Z.load_fixings(strict=True)["2018-02":], Z.load_fixings()
    monkeypatch.setattr(Z, "load_fixings", lambda strict=False: dated if strict else full)
    monkeypatch.setattr(Z, "BOND_LEVEL", B.REPORT_DIR / "bond_level.parquet")

    assert B.cmd_diagnose() == 0
    report = B.DIAGNOSE_MD.read_text()
    for p in Z.PILLARS:
        assert f"| {p}y | 0 | 4 | — | — | — | — | — |" in report
    capsys.readouterr()
    assert Z.cmd_strict() == 0
    assert capsys.readouterr().out.strip() == "Aucune date stricte disponible."


def test_diagnose_keeps_original_report_when_a_raw_file_is_missing(reference, monkeypatch, load_raw=B._load_raw):
    monkeypatch.setattr(B, "_load_raw", load_raw)
    monkeypatch.setattr(B, "RAW_FILES", {"hicpxt": B.ROOT / "data/raw/linkers/hicpxt_ea.parquet"})
    assert B.cmd_diagnose() == 0
    original, _, section = B.DIAGNOSE_MD.read_bytes().partition(b"\n## HICPxT")
    assert hashlib.sha256(original).hexdigest() == "6192175b3b0d4a129953afb7f2976fa9247e5c67667353073e510f3246f29e60"
    assert b"data/raw/linkers/hicpxt_ea.parquet" in section


def test_diagnose_measures_flat_extrapolation_only_on_common_dates(reference):
    assert B.cmd_diagnose() == 0
    rows = B.DIAGNOSE_MD.read_text().split("## HICPxT")[1].splitlines()
    assert [row.split("|")[-2].strip() for row in rows if row.startswith("| ") and "y |" in row] == [
        "100.0%", "100.0%", "0.0%", "0.0%",
    ]


def test_diagnose_propagates_unreadable_cache_errors(reference, monkeypatch):
    def unreadable():
        raise PermissionError("cache unavailable")

    monkeypatch.setattr(B, "_load_raw", unreadable)
    with pytest.raises(PermissionError, match="cache unavailable"):
        B.cmd_diagnose()


def test_diagnose_reports_stale_eurostat_after_quotes_advance(reference):
    raw = B._load_raw()
    quotes = raw["linkers"]
    raw["linkers"] = quotes[quotes["date"] < "2019-04-01"]
    raw["hicpxt"] = raw["hicpxt"][raw["hicpxt"]["month"] <= "2019-01-01"]
    bl = B.bond_level(raw)
    bl.to_parquet(B.REPORT_DIR / "bond_level.parquet")
    B.interpolate_tenors(bl, pd.DatetimeIndex(bl["date"].unique())).to_parquet(B.PROCESSED)
    assert B.cmd_diagnose() == 0
    before = B.DIAGNOSE_MD.read_bytes().partition(b"\n## HICPxT")[0]

    raw["linkers"] = quotes
    assert B.cmd_diagnose() == 0
    original, _, section = B.DIAGNOSE_MD.read_bytes().partition(b"\n## HICPxT")
    assert original == before
    assert b"Eurostat" in section and b"2019-02" in section


@pytest.mark.parametrize("holes", [["2019-01"], ["2016-12", "2018-03"], ["2014-04"]])
def test_diagnose_names_interior_holes_in_eurostat_seasonality(reference, holes):
    raw = B._load_raw()
    h = raw["hicpxt"]
    raw["hicpxt"] = h[~h["month"].isin(pd.to_datetime(holes))]
    assert B.cmd_diagnose() == 0
    section = B.DIAGNOSE_MD.read_text().split("## HICPxT")[1]
    assert all(month in section for month in holes)
    assert "| 1y |" not in section


@pytest.mark.parametrize("source", ["hicpxt", "bbk_sv", "ecb_sv"])
def test_diagnose_keeps_report_with_empty_index_or_missing_rate(reference, source):
    raw = B._load_raw()
    if source == "hicpxt":
        raw[source] = raw[source].iloc[:0]
    else:
        raw[source] = raw[source].assign(B0=float("nan"))
    assert B.cmd_diagnose() == 0
    assert "Comparaison indisponible" in B.DIAGNOSE_MD.read_text()


@pytest.mark.parametrize("case", ["missing", "empty", "no_rows", "no_rebase_year"])
def test_diagnose_keeps_report_without_iice_data(reference, tmp_path, monkeypatch, case):
    path = tmp_path / "HICPXT_EA.csv"
    if case == "empty":
        path.touch()
    elif case == "no_rows":
        path.write_text(Z.FIXINGS.read_text().splitlines()[0])
    elif case == "no_rebase_year":
        f = pd.read_csv(Z.FIXINGS)
        f[~f["ref_month"].str.startswith("2025-")].to_csv(path, index=False)
    load = Z.load_fixings
    monkeypatch.setattr(Z, "load_fixings", lambda strict=False: load(path, strict))
    assert B.cmd_diagnose() == 0
    assert path.name in B.DIAGNOSE_MD.read_text()


def test_diagnose_does_not_hide_unrelated_calculation_errors(reference, monkeypatch):
    def broken(raw):
        raise KeyError("pricing error")

    monkeypatch.setattr(B, "bond_level", broken)
    with pytest.raises(KeyError, match="pricing error"):
        B.cmd_diagnose()


def test_diagnose_names_a_zero_byte_parquet(reference, monkeypatch, load_raw=B._load_raw):
    path = B.ROOT / "hicpxt_ea.parquet"
    path.touch()
    monkeypatch.setattr(B, "_load_raw", load_raw)
    monkeypatch.setattr(B, "RAW_FILES", {"hicpxt": path})
    assert B.cmd_diagnose() == 0
    assert path.name in B.DIAGNOSE_MD.read_text()


def test_diagnose_does_not_require_fixings_after_the_last_priced_quote(reference):
    raw = B._load_raw()
    raw["bbk_sv"] = raw["bbk_sv"].iloc[:-1]
    h = raw["hicpxt"]
    raw["hicpxt"] = h[(h["month"] >= "2011-12-01") & (h["month"] <= "2019-01-01")]
    assert B.cmd_diagnose() == 0
    assert "| 1y | 3 | 1 |" in B.DIAGNOSE_MD.read_text()


def test_strict_ignores_missing_ecb_parameters(reference, capsys):
    assert Z.cmd_strict() == 0
    expected = capsys.readouterr().out
    assert "zc_synth_hicpxt_1y" in expected
    raw = B._load_raw()
    raw["ecb_sv"] = raw["ecb_sv"].copy()
    raw["ecb_sv"].loc[1, "B0"] = float("nan")
    assert Z.cmd_strict() == 0
    assert capsys.readouterr().out == expected


def test_strict_requests_a_refresh_for_incomplete_bundesbank_rates(reference, capsys):
    raw = B._load_raw()
    raw["bbk_sv"] = raw["bbk_sv"].assign(B0=float("nan"))
    assert Z.cmd_strict() == 1
    error = capsys.readouterr().err
    assert B.RAW_FILES["bbk_sv"].name in error
    assert "breakeven fetch --refresh" in error
