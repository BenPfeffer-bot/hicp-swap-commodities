"""Tests anti-fuite du module ML (L6).

(a) features à t identiques si toutes les données > t sont remplacées par du bruit ;
(b) dans chaque fold (tuning et walk-forward), aucune date de train ≥ 1re date de test − h ;
plus : aucune colonne `*flash*` dans X, cible bien alignée, pas de décalage négatif dans le code,
features identiques sur `build_panel(end=T)` et sur le panel complet.
"""
import re
import zlib
from pathlib import Path

import numpy as np
import pandas as pd
import pytest
from conftest import need

from src import ml

TARGETS = ["be_10y", "be_5y"]


@pytest.fixture(scope="module")
def panel() -> pd.DataFrame:
    need(ml.PANEL_PATH)
    return ml.load_panel()


def _noised(panel: pd.DataFrame, t: pd.Timestamp, seed: int) -> pd.DataFrame:
    rng = np.random.default_rng(seed)
    p = panel.copy()
    mask = p.index > t
    for c in p.columns:
        vals = rng.normal(0.0, 5.0, mask.sum())
        vals[rng.random(mask.sum()) < 0.1] = np.nan  # trous aléatoires aussi
        p[c] = p[c].astype(float)
        p.loc[mask, c] = vals
    return p


def _assert_same(a: pd.DataFrame, b: pd.DataFrame) -> None:
    assert list(a.columns) == list(b.columns)
    assert a.index.equals(b.index)
    diff = ~(np.isclose(a.to_numpy(), b.to_numpy(), rtol=0, atol=1e-10, equal_nan=True))
    if diff.any():
        r, c = np.argwhere(diff)[0]
        raise AssertionError(f"fuite : {a.columns[c]} au {a.index[r].date()} : {a.iat[r, c]} ≠ {b.iat[r, c]}")


@pytest.mark.parametrize("target", TARGETS)
@pytest.mark.parametrize("market_lag", [0, 1])
@pytest.mark.parametrize("t", ["2017-06-30", "2020-03-16", "2022-12-30", "2024-11-27", "2026-06-01"])
def test_a_features_unchanged_when_future_is_noise(panel, target, market_lag, t):
    t = panel.index[panel.index.searchsorted(pd.Timestamp(t))]
    X_ref = ml.build_features(panel, target, market_lag).loc[:t]
    X_noise = ml.build_features(_noised(panel, t, seed=zlib.crc32(f"{target}{market_lag}{t}".encode())),
                                target, market_lag).loc[:t]
    _assert_same(X_ref, X_noise)


@pytest.mark.parametrize("target", TARGETS)
def test_no_flash_feature_in_X(panel, target):
    X = ml.build_features(panel, target)
    assert not [c for c in X.columns if "flash" in c.lower()]
    # et le garde-fou refuse une colonne flash si elle apparaissait
    assert any("flash" in c for c in panel.columns)  # le panel en contient bien


@pytest.mark.parametrize("target", TARGETS)
@pytest.mark.parametrize("h", ml.HORIZONS)
def test_b_folds_respect_gap(panel, target, h):
    hd = ml.prepare(panel, target, h)
    cal = hd.calendar
    # walk-forward
    wf = ml.walk_forward_splits(hd)
    assert len(wf) >= 20  # ~24 mois de hold-out
    for tr, te in wf:
        first_test = hd.pos[te[0]]
        assert hd.X.index[te].min() >= hd.holdout_start
        assert hd.pos[tr].max() < first_test - h, "train ≥ 1re date de test − h"
        assert hd.X.index[tr].max() < cal[first_test - h]
        # la cible du dernier point de train est réalisée strictement avant la 1re date de test
        assert hd.pos[tr].max() + h < first_test
    # tuning : uniquement avant le hold-out, gap ≥ h dans chaque pli
    p_hold = cal.searchsorted(hd.holdout_start)
    for tr, te in ml.tuning_splits(hd):
        assert hd.pos[te].max() + h < p_hold, "le tuning voit le hold-out"
        assert hd.pos[tr].max() < hd.pos[te].min() - h
        assert hd.X.index[tr].max() < cal[hd.pos[te].min() - h]


@pytest.mark.parametrize("h", ml.HORIZONS)
def test_target_alignment(panel, h):
    y = ml.make_target(panel["be_10y"], h)
    be = panel["be_10y"]
    for i in [100, 1000, 2500, len(panel) - h - 1]:
        exp = (be.iloc[i + h] - be.iloc[i]) * 100
        assert (np.isnan(exp) and np.isnan(y.iloc[i])) or y.iloc[i] == pytest.approx(exp)
    assert y.iloc[-h:].isna().all()
    # y(t) n'est jamais égal à une feature de t (alignement X/y)
    X = ml.build_features(panel)
    for c in ("tgt_dbe_l0", "tgt_chg_5d", "tgt_chg_21d"):
        assert not np.allclose(X[c].fillna(0), y.fillna(0))


def test_no_negative_shift_in_source():
    src = Path(ml.__file__).read_text()
    assert not re.findall(r"shift\(\s*-", src)


@pytest.mark.data
def test_release_calendar_feature_matches_rule():
    """La feature de calendrier ne dépend que de la date et colle aux dates du flash EA datées par règle.

    Depuis L3-bis, les flashs retrouvés dans les communiqués Eurostat (`vintage == "flash"`) portent leur
    date exacte, qui s'écarte de la règle pour ~40 % des mois (souvent publication un jour plus tard) :
    la feature reste une approximation sans look-ahead, on ne la compare donc qu'aux dates par règle.
    """
    need(ml.ROOT / "data/processed/releases.parquet")
    rel = pd.read_parquet(ml.ROOT / "data/processed/releases.parquet")
    sel = (rel.indicator == "hicp_ea_flash_headline") & (rel.date_source == "rule")
    f = pd.DatetimeIndex(pd.to_datetime(rel.loc[sel, "release_date"])).as_unit("ns")
    f = f[(f >= "2016-01-01") & (f <= "2026-10-31")]
    assert len(f) > 0
    s = ml.bdays_to_next_hicp_ea_release(f)
    assert (s == 0).mean() > 0.95


@pytest.mark.slow
def test_c_build_panel_end_T_consistent(panel):
    """De bout en bout : panel reconstruit avec les seules données ≤ T → mêmes features ≤ T."""
    from src import panel as P
    from src.panel import build_panel

    need(P.BE_PATH, P.REL_PATH, P.MKT_DIR)
    T = pd.Timestamp("2023-06-30")
    pT = build_panel(end=T)
    X_T = ml.build_features(pT, "be_10y")
    X_full = ml.build_features(panel, "be_10y").loc[X_T.index]
    _assert_same(X_T, X_full)
