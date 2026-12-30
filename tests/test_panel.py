"""L4 — panel journalier : index TARGET unique, pas de look-ahead."""
import numpy as np
import pandas as pd
import pytest
from conftest import need

from src import data_macro as M
from src import panel as P


@pytest.fixture(scope="module")
def full() -> pd.DataFrame:
    need(P.BE_PATH, P.REL_PATH, P.MKT_DIR)
    return P.build_panel()


@pytest.fixture(scope="module")
def saved() -> pd.DataFrame:
    need(P.PANEL_PATH)
    return pd.read_parquet(P.PANEL_PATH)


def test_index_unique_sorted(full, saved):
    for df in (full, saved):
        assert df.index.is_unique
        assert df.index.is_monotonic_increasing


def test_index_is_target_business_days(full):
    idx = full.index
    assert (idx.day_of_week < 5).all()
    hol = set(P.target_holidays())
    assert not any(d in hol for d in idx)
    # aucun jour ouvré TARGET manquant entre la 1re et la dernière date
    assert idx.equals(P.target_days(idx.min(), idx.max()))
    for d in ["2024-03-29", "2024-04-01", "2024-05-01", "2023-12-25", "2023-12-26", "2025-01-01"]:
        assert pd.Timestamp(d) not in idx


def test_one_target_calendar_matches_the_published_closing_days():
    published = pd.read_csv(M.ROOT / "vendor" / "iice" / "TARGET2.csv", comment="#", parse_dates=["date"])["date"]
    assert P.target_holidays is M.target_holidays
    assert {d for d in M.target_holidays() if 2023 <= d.year <= 2040} == set(published)


@pytest.mark.parametrize("closed", ["2031-04-11", "2036-01-01", "2099-12-25"])
def test_closed_days_stay_closed_after_the_old_lists(closed):
    d = pd.Timestamp(closed)
    assert not M.BDAY.is_on_offset(d)
    assert d not in P.target_days(d - pd.Timedelta(days=5), d + pd.Timedelta(days=5))


def test_saved_matches_build(full, saved):
    pd.testing.assert_frame_equal(full, saved, check_freq=False)


def test_expected_columns(full):
    for t in ("10y", "5y"):
        assert f"be_{t}" in full and f"dbe_{t}" in full
    for c in ("brent", "ttf", "wheat", "copper", "gold", "eurusd"):
        assert f"lp_{c}" in full and f"r_{c}" in full
    rel = pd.read_parquet(P.REL_PATH)
    for ind in rel["indicator"].unique():
        assert f"surp_z_{ind}" in full and f"rel_{ind}" in full


def test_surprise_not_before_release(full):
    """Aucune surp_z_* non nulle (ni rel_* = 1) avant la release_date correspondante."""
    rel = pd.read_parquet(P.REL_PATH)
    rel["release_date"] = pd.to_datetime(rel["release_date"])
    for ind, g in rel.groupby("indicator"):
        rdates = np.sort(g["release_date"].values.astype("datetime64[ns]"))
        days = full.index[(full[f"surp_z_{ind}"] != 0) | (full[f"rel_{ind}"] == 1)]
        for d in days:
            # la publication rattachée à d est la dernière release_date ≤ d, sans jour TARGET entre les deux
            i = np.searchsorted(rdates, d.to_datetime64(), side="right") - 1
            assert i >= 0, f"{ind}: signal le {d.date()} sans publication antérieure"
            r = pd.Timestamp(rdates[i])
            assert r <= d
            between = full.index[(full.index >= r) & (full.index < d)]
            assert len(between) == 0, f"{ind}: signal le {d.date()} alors que la publication date du {r.date()}"


def test_surprise_value_on_release_day(full):
    rel = pd.read_parquet(P.REL_PATH)
    rel["release_date"] = pd.to_datetime(rel["release_date"])
    g = rel.loc[(rel["indicator"] == "us_cpi_headline_mom") & rel["release_date"].isin(full.index)]
    g = g.dropna(subset=["surprise_z"])
    assert len(g) > 50
    np.testing.assert_allclose(full.loc[g["release_date"], "surp_z_us_cpi_headline_mom"].values,
                               g["surprise_z"].values)
    assert (full.loc[g["release_date"], "rel_us_cpi_headline_mom"] == 1).all()


@pytest.mark.parametrize("T", ["2016-06-23", "2020-03-16", "2022-02-24", "2024-12-31"])
def test_truncated_build_equals_full(full, T):
    """Le panel construit avec les seules données ≤ T donne les mêmes lignes ≤ T."""
    trunc = P.build_panel(end=T)
    T = pd.Timestamp(T)
    assert trunc.index.max() <= T
    pd.testing.assert_frame_equal(trunc, full.loc[:T], check_freq=False)


def test_ffill_at_most_3_days(full):
    for c in ("brent", "ttf", "wheat", "copper", "gold", "eurusd"):
        r = full[f"r_{c}"]
        lp = full[f"lp_{c}"]
        first = lp.first_valid_index()
        stale = (r.loc[first:] == 0).astype(int)
        # plus de 3 rendements nuls consécutifs ⇒ forward-fill > 3 jours (hors vraies cotations identiques, rares)
        runs = stale.groupby((stale != stale.shift()).cumsum()).sum()
        assert runs.max() <= 4, f"{c}: {runs.max()} rendements nuls consécutifs"


def test_align_ffill_limit():
    cal = P.target_days("2024-01-02", "2024-01-12")
    s = pd.Series([1.0, 2.0], index=pd.to_datetime(["2024-01-02", "2024-01-03"]))
    out = P.align_ffill(s, cal, limit=3)
    assert out.loc["2024-01-08"] == 2.0  # 3 jours ouvrés après le 3
    assert np.isnan(out.loc["2024-01-09"])  # 4 jours ouvrés après
    # prix coté un jour non TARGET (lundi de Pâques 2024-04-01) → utilisé le 2 avril
    cal2 = P.target_days("2024-03-27", "2024-04-05")
    s2 = pd.Series([5.0, 6.0], index=pd.to_datetime(["2024-03-28", "2024-04-01"]))
    assert P.align_ffill(s2, cal2).loc["2024-04-02"] == 6.0
    assert P.align_ffill(s2, cal2).loc["2024-03-28"] == 5.0


def test_breakeven_not_forward_filled(full):
    be = pd.read_parquet(P.BE_PATH)
    n_src = be.loc[be["tenor"] == "10y", "be_zc"].notna().sum()
    assert full["be_10y"].notna().sum() == n_src
    assert full["dbe_10y"].abs().max() < 50  # bp


def test_be_ns_columns_when_available(full):
    """L8 : si breakeven.parquet contient be_ns, le panel a be_ns_10y/5y et leurs Δ, sans forward-fill."""
    be = pd.read_parquet(P.BE_PATH)
    if "be_ns" not in be:
        pytest.skip("be_ns pas encore dans breakeven.parquet")
    for t in ("10y", "5y"):
        assert f"be_ns_{t}" in full and f"dbe_ns_{t}" in full
        n_src = be.loc[be["tenor"] == t, "be_ns"].notna().sum()
        assert full[f"be_ns_{t}"].notna().sum() <= n_src
