"""Tests de qualité des séries de marché journalières (spec L2)."""

from pathlib import Path

import pandas as pd
import pytest
from conftest import need

from src.data_market import RAW_DIR, SERIES

pytestmark = pytest.mark.data

US_BE_KEYS = {"us_be5y", "us_be10y"}
COMMODITY_KEYS = {
    "brent": {"brent", "brent_futures", "wti"},
    "gaz TTF": {"ttf"},
    "blé": {"wheat"},
    "cuivre": {"copper"},
    "or": {"gold"},
    "EURUSD": {"eurusd_fred", "eurusd_ecb"},
}


def _load(key: str) -> pd.DataFrame:
    path = RAW_DIR / f"{key}.parquet"
    if not path.exists():
        pytest.skip(f"{path.name} absent : lancer `python -m src.data_market fetch`")
    return pd.read_parquet(path)


def _all_keys() -> list[str]:
    return [s.key for s in SERIES if (RAW_DIR / f"{s.key}.parquet").exists()]


@pytest.mark.parametrize("key", [s.key for s in SERIES])
def test_no_duplicate_dates(key):
    df = _load(key)
    assert not df["date"].duplicated().any(), f"{key}: dates dupliquées"


@pytest.mark.parametrize("key", [s.key for s in SERIES])
def test_dates_sorted_and_columns(key):
    df = _load(key)
    assert list(df.columns) == ["date", "series", "value", "source"]
    assert df["date"].is_monotonic_increasing, f"{key}: dates non triées"
    assert (df["series"] == key).all()


@pytest.mark.parametrize("key", [s.key for s in SERIES if s.key not in US_BE_KEYS | {"wti"}])
def test_prices_strictly_positive(key):
    df = _load(key)
    assert df["value"].notna().all(), f"{key}: valeurs manquantes"
    assert (df["value"] > 0).all(), f"{key}: prix <= 0"


def test_wti_negative_only_on_april_2020_expiry():
    # Le WTI a réellement clôturé négatif le 20/04/2020 (expiration du contrat mai) :
    # c'est une donnée réelle, pas une erreur. Tout autre prix <= 0 est suspect.
    df = _load("wti")
    assert df["value"].notna().all(), "wti: valeurs manquantes"
    bad = df[df["value"] <= 0]
    assert bad["date"].between("2020-04-15", "2020-04-30").all(), f"wti: prix <= 0 hors avril 2020:\n{bad}"


def test_us_breakevens_finite_only():
    # Points morts US : peuvent être négatifs, on vérifie seulement la finitude.
    for key in US_BE_KEYS:
        df = _load(key)
        assert df["value"].notna().all()
        assert df["value"].abs().max() < 20, f"{key}: valeur aberrante"


@pytest.mark.parametrize("commodity", list(COMMODITY_KEYS))
def test_each_commodity_covered(commodity):
    need(RAW_DIR)
    present = [k for k in COMMODITY_KEYS[commodity] if (RAW_DIR / f"{k}.parquet").exists()]
    assert present, f"aucune série pour {commodity}"


def test_coverage_report_exists_after_run():
    report = Path(__file__).resolve().parents[1] / ".team" / "reports" / "data-market" / "coverage.md"
    if not report.exists():
        pytest.skip("coverage.md absent : lancer `python -m src.data_market coverage`")
    assert "| série |" in report.read_text(encoding="utf-8")
