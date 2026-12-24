import hashlib

import pandas as pd
import pytest

from src import breakeven as B
from src import zc_curve as Z


@pytest.fixture
def reference(tmp_path, monkeypatch):
    dates = pd.to_datetime(["2017-02-15", "2019-01-15", "2019-02-15", "2019-03-15", "2019-04-15"])
    quotes = [(d, isin, "KCP", 100.0) for d in dates for isin in B.BONDS]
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
    assert hashlib.sha256(original).hexdigest() == "2bc5c671e8e3a65e30b99555c4bde9fab97a07ad140c313c21b4f8d2a1569b7b"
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
    assert hashlib.sha256(original).hexdigest() == "2bc5c671e8e3a65e30b99555c4bde9fab97a07ad140c313c21b4f8d2a1569b7b"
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
