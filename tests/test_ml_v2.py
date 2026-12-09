"""Tests anti-fuite du module ML v2 (L10).

(a) la relation de long terme de l'ECM (et le VECM/MS-AR) d'un pli n'utilise aucune date ≥ début du test − h ;
(b) le stacking n'est entraîné que sur des prévisions hors échantillon déjà réalisées ;
(c) aucune colonne `*flash*` dans X (journalier et hebdo) ;
(d) `--market-lag 1` décale bien les séries de marché clôturant après la Bundesbank.
"""
import re
import zlib
from pathlib import Path

import numpy as np
import pandas as pd
import pytest
from conftest import need

from src import ml, ml_v2

LABELS = ["1", "5", "21", "1w"]


@pytest.fixture(scope="module")
def panel() -> pd.DataFrame:
    need(ml_v2.PANEL_PATH)
    return ml_v2.load_panel()


@pytest.fixture(scope="module")
def hds(panel) -> dict:
    return {lab: ml_v2.prepare(panel, "be_10y", lab, 1) for lab in LABELS}


def _folds(hd):
    wf = ml.walk_forward_splits(hd)
    ts = ml.tuning_splits(hd)
    return [wf[0], wf[len(wf) // 2], wf[-1], ts[0], ts[-1]]


# ---------------------------------------------------------------- (a)
@pytest.mark.parametrize("lab", LABELS)
@pytest.mark.parametrize("name", ["ecm", "ecm_ttf"])
def test_a_ecm_long_run_uses_only_train_dates(hds, lab, name):
    hd = hds[lab]
    for tr, te in _folds(hd):
        p0 = int(hd.pos[te].min())
        _, _, info, m = ml_v2.fit_predict(name, {"p": 2, "q": 2}, hd, tr, te)
        assert m.fit_last_date_ < hd.calendar[p0 - hd.h], "relation de long terme ≥ début du test − h"
        assert pd.Timestamp(info["lr_last_date"]) <= hd.X.index[tr].max()


@pytest.mark.parametrize("lab", ["1", "21", "1w"])
def test_a_long_run_invariant_to_data_after_cutoff(panel, hds, lab):
    """Bruit sur be/Brent/TTF à partir de début du test − h : coefficients de long terme, VECM et MS-AR inchangés."""
    hd = hds[lab]
    tr, te = ml.walk_forward_splits(hd)[3]
    p0 = int(hd.pos[te].min())
    cut = hd.calendar[p0 - hd.h]
    rng = np.random.default_rng(zlib.crc32(lab.encode()))
    pn = panel.copy()
    mask = pn.index >= cut
    for c in ("be_10y", "lp_brent", "lp_ttf"):
        pn.loc[mask, c] = rng.normal(0, 3, mask.sum())
    hn = ml_v2.prepare(pn, "be_10y", lab, 1)
    assert hn.X.index[tr].equals(hd.X.index[tr])
    for name in ("ecm", "ecm_ttf"):
        _, _, _, m0 = ml_v2.fit_predict(name, {"p": 1, "q": 1}, hd, tr, te)
        _, _, _, m1 = ml_v2.fit_predict(name, {"p": 1, "q": 1}, hn, tr, te)
        assert m0.lr_const_ == pytest.approx(m1.lr_const_, abs=1e-9)
        assert np.allclose(m0.lr_coef_, m1.lr_coef_, atol=1e-9)
    _, _, i0, _ = ml_v2.fit_predict("vecm", {"k": 1}, hd, tr, te)
    _, _, i1, _ = ml_v2.fit_predict("vecm", {"k": 1}, hn, tr, te)
    assert i0 == pytest.approx(i1, abs=1e-9)


def test_a_series_models_cut_before_test(hds):
    hd = hds["5"]
    for tr, te in _folds(hd):
        assert hd.pos[tr].max() < hd.pos[te].min() - hd.h


def test_vecm_manual_forecast_matches_statsmodels():
    rng = np.random.default_rng(0)
    x = np.cumsum(rng.normal(size=500))
    Y = np.c_[0.5 * x + rng.normal(size=500), x]
    res = ml_v2._vecm_fit(Y, 2)
    f = ml_v2._vecm_forecast(res, Y, np.array([len(Y) - 1]), 4, 2)
    assert f[0] == pytest.approx(res.predict(steps=4)[-1, 0] - Y[-1, 0], rel=1e-9)


# ---------------------------------------------------------------- (b)
def test_b_stack_rejects_in_sample_and_filters_unrealised():
    oos = pd.DataFrame({"pos": [10, 10, 20, 20, 30, 30], "train_end_pos": [3, 3, 12, 12, 22, 22],
                        "y_true": [1, 1, 2, 2, 3, 3], "model": ["a", "b"] * 3, "y_pred": [.1, .2, .3, .4, .5, .6]})
    W = ml_v2.stack_training_rows(oos, p0=26, h=5)
    assert list(W.index) == [10, 20]          # pos 30 non réalisée (30 + 5 ≥ 26)
    bad = oos.copy()
    bad.loc[0, "train_end_pos"] = 8           # 8 ≥ 10 − 5 : prévision dans l'échantillon
    with pytest.raises(ValueError):
        ml_v2.stack_training_rows(bad, p0=26, h=5)


def test_b_stack_meta_rows_in_walk_forward(panel, monkeypatch):
    calls = []
    orig = ml_v2.stack_training_rows

    def spy(oos, p0, h):
        W = orig(oos, p0, h)
        calls.append((p0, h, W.index.max(), (oos.train_end_pos < oos.pos - h).all()))
        return W

    monkeypatch.setattr(ml_v2, "stack_training_rows", spy)
    out = ml_v2.run_horizon(panel, "be_10y", "1w", 1, models=("ar", "ridge", "ecm"), verbose=False)
    assert len(calls) >= 20
    for p0, h, last, all_oos in calls:
        assert all_oos
        assert last + h < p0
    p = out["pred"]
    assert set(p.model) == {"rw", "ar", "ridge", "ecm", "avg", "stack"}


# ---------------------------------------------------------------- (c)
@pytest.mark.parametrize("lab", LABELS)
def test_c_no_flash_column_in_X(hds, lab):
    hd = hds[lab]
    assert not [c for c in hd.X.columns if "flash" in c.lower()]
    assert not [c for c in hd.main_cols if c.startswith("aux_")]


def test_c_panel_has_flash_but_guard_refuses(panel):
    assert any("flash" in c for c in panel.columns)
    p = panel.copy()
    p["lp_flash_test"] = 0.0
    ml_v2.CONTROLS["lp_flash_test"] = (1.0, False, "none")
    try:
        with pytest.raises(ValueError):
            ml_v2.build_daily_X(p, "be_10y", 1)
    finally:
        ml_v2.CONTROLS.pop("lp_flash_test")


# ---------------------------------------------------------------- (d)
def test_d_market_lag_shifts_market_series(panel):
    X0 = ml_v2.build_daily_X(panel, "be_10y", 0)
    X1 = ml_v2.build_daily_X(panel, "be_10y", 1)
    lagged = [c for c in X1.columns if c.startswith(("mkt_", "us_")) or c in ("aux_lpb", "aux_lpttf")
              or c.startswith("aux_dbrent")]
    assert len(lagged) > 40
    for c in lagged:
        a, b = X1[c].iloc[30:], X0[c].shift(1).iloc[30:]
        assert np.allclose(a, b, equal_nan=True), c
    # contrôles déjà décalés par stats (`*_l1`) ou contemporains Bundesbank : inchangés
    for c in [c for c in X1.columns if c.startswith("ctl_")]:
        assert np.allclose(X1[c], X0[c], equal_nan=True), c
    # cible et surprises non décalées
    for c in ("tgt_dbe_l0", "tgt_chg_5d", "aux_lvl"):
        assert np.allclose(X1[c], X0[c], equal_nan=True)


def test_d_series_frame_lagged(panel):
    s0 = ml_v2._series_frame(panel, "be_10y", 0)
    s1 = ml_v2._series_frame(panel, "be_10y", 1)
    assert np.allclose(s1.lpb.iloc[5:], s0.lpb.shift(1).iloc[5:], equal_nan=True)


# ---------------------------------------------------------------- divers
@pytest.mark.parametrize("market_lag", [0, 1])
@pytest.mark.parametrize("t", ["2018-06-29", "2024-11-27", "2026-03-02"])
def test_features_unchanged_when_future_is_noise(panel, market_lag, t):
    t = panel.index[panel.index.searchsorted(pd.Timestamp(t))]
    rng = np.random.default_rng(zlib.crc32(f"{market_lag}{t}".encode()))
    p = panel.copy()
    mask = p.index > t
    for c in p.columns:
        p[c] = p[c].astype(float)
        p.loc[mask, c] = rng.normal(0, 5, mask.sum())
    a = ml_v2.build_daily_X(panel, "be_10y", market_lag).loc[:t]
    b = ml_v2.build_daily_X(p, "be_10y", market_lag).loc[:t]
    assert np.allclose(a.to_numpy(), b.to_numpy(), equal_nan=True)


def test_weekly_target_alignment(panel, hds):
    hd = hds["1w"]
    lvl = panel["be_10y"]
    for i in (10, 200, len(hd.y) - 1):
        t = hd.y.index[i]
        nxt = hd.calendar[hd.calendar.searchsorted(t) + 1]
        assert hd.y.iloc[i] == pytest.approx((lvl[nxt] - lvl[t]) * 100)
        assert (nxt - t).days <= 7 and nxt.day_of_week >= 3
    assert hd.holdout_start >= ml_v2.HOLDOUT_START


def test_holdout_unchanged_from_v1(hds):
    assert hds["1"].holdout_start == pd.Timestamp("2024-11-28")


def test_no_negative_shift_in_source():
    assert not re.findall(r"shift\(\s*-", Path(ml_v2.__file__).read_text())


# ---------------------------------------------------------------- reprise 2026-12-01
def test_controls_toggle_only_drops_ctl_columns(panel):
    on = ml_v2.prepare(panel, "be_10y", "1", 1, controls=True)
    off = ml_v2.prepare(panel, "be_10y", "1", 1, controls=False)
    ctl = [c for c in on.main_cols if c.startswith("ctl_")]
    assert ctl and not [c for c in off.main_cols if c.startswith("ctl_")]
    assert [c for c in on.main_cols if c not in ctl] == off.main_cols


def test_slow_models_refit_quarterly_and_reuse_is_causal(hds, monkeypatch):
    monkeypatch.setattr(ml_v2, "REFIT_EVERY_SLOW", 3)  # protocole allégé (`ML_V2_FAST=1`)
    assert all(ml_v2.refit_due("ecm", b) for b in range(24))
    for name in ml_v2.SLOW_MODELS:
        assert [b for b in range(24) if ml_v2.refit_due(name, b)] == list(range(0, 24, ml_v2.REFIT_EVERY_SLOW))
    # un modèle réutilisé a été ajusté sur le train d'un bloc antérieur : inclus dans le train courant
    for hd in hds.values():
        wf = ml.walk_forward_splits(hd)
        for b, (tr, te) in enumerate(wf):
            last = b - b % ml_v2.REFIT_EVERY_SLOW
            tr0 = wf[last][0]
            assert set(tr0) <= set(tr) and hd.pos[tr0].max() < hd.pos[te].min() - hd.h


def test_read_results_backfills_controls(tmp_path):
    f = tmp_path / "r.csv"
    pd.DataFrame({"target": ["be_10y"], "model": ["rw"], "horizon": [1]}).to_csv(f, index=False)
    r = ml_v2.read_results(f)
    assert r.controls.tolist() == [True] and r.horizon.tolist() == ["1"]


def test_mcs_handles_models_with_identical_losses():
    rng = np.random.default_rng(1)
    d = pd.bdate_range("2025-01-03", periods=120, freq="W-FRI")
    y = rng.normal(0, 5, len(d))
    rows = [pd.DataFrame({"date": d, "y_true": y, "model": m, "y_pred": f})
            for m, f in [("rw", 0.0), ("lasso", 0.3), ("enet", 0.3), ("bad", 8.0), ("ar", rng.normal(0, 1, len(d)))]]
    inc, pv = ml_v2.model_confidence_set(pd.concat(rows, ignore_index=True), "1w")
    assert pv["enet"] == pv["lasso"] and (("enet" in inc) == ("lasso" in inc))
    assert "bad" not in inc and "rw" in inc


# ---------------------------------------------------------------- correctifs ml-fix (audit ML, 2026-12-01)
@pytest.mark.parametrize("lab", ["1", "21", "1w"])
def test_fix_mlp_validation_is_temporal_with_gap(hds, lab):
    """C1 : la validation de l'arrêt précoce du MLP ne contient que des dates postérieures au train interne
    + h pas (cible du dernier point d'apprentissage réalisée avant la 1re date de validation)."""
    hd = hds[lab]
    for tr, te in (ml.tuning_splits(hd)[0], ml.walk_forward_splits(hd)[0]):
        _, _, _, m = ml_v2.fit_predict("mlp", {"hidden": (32,), "alpha": 1.0}, hd, tr, te)
        est = m.regressor_.named_steps["m"]
        assert isinstance(est, ml_v2.TemporalESMLP) and est.gap == hd.h
        pos_tr = hd.pos[tr]
        inner, val = pos_tr[est.inner_rows_], pos_tr[est.val_rows_]
        assert len(val) >= 0.15 * len(tr) - 1 and len(inner) + len(val) + hd.h == len(tr)
        assert val.min() > inner.max() + hd.h
        assert hd.X.index[tr][est.val_rows_].min() > hd.calendar[inner.max() + hd.h]
        assert val.max() == pos_tr.max() and val.max() < hd.pos[te].min() - hd.h
        assert 1 <= est.best_epoch_ <= est.n_iter_ <= ml_v2.MLP_MAX_ITER


def test_fix_temporal_es_split():
    inner, val = ml_v2.temporal_es_split(100, 5)
    assert list(val) == list(range(85, 100)) and list(inner) == list(range(80))
    with pytest.raises(ValueError):
        ml_v2.temporal_es_split(20, 21)


def test_fix_mlp_is_deterministic():
    rng = np.random.default_rng(3)
    X = rng.normal(size=(600, 6))
    y = X[:, 0] + rng.normal(size=600)
    a = ml_v2.TemporalESMLP(gap=5).fit(X, y).predict(X[:50])
    b = ml_v2.TemporalESMLP(gap=5).fit(X, y).predict(X[:50])
    assert np.array_equal(a, b)


def test_fix_msar_two_fits_identical(hds):
    """C2 : deux ajustements MS-AR sur les mêmes données → mêmes paramètres et mêmes prévisions."""
    hd = hds["5"]
    tr, te = ml.walk_forward_splits(hd)[0]
    p1, ok1, _, _ = ml_v2.fit_predict("msar", {"p": 1}, hd, tr, te)
    p2, ok2, _, _ = ml_v2.fit_predict("msar", {"p": 1}, hd, tr, te)
    assert ok1 and ok2 and np.array_equal(p1, p2)


def _audit_checks():
    import importlib.util

    f = Path(__file__).resolve().parents[1] / ".team" / "reports" / "ml-audit" / "checks.py"
    if not f.exists():
        pytest.skip("checks.py de l'audit absent")
    spec = importlib.util.spec_from_file_location("ml_audit_checks", f)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


@pytest.mark.data
def test_fix_holm_and_clark_west_match_audit():
    """C3 : Holm et Clark-West de `cmd_summary` = ceux de l'audit (checks.py)."""
    ck = _audit_checks()
    rng = np.random.default_rng(4)
    p = rng.uniform(size=50) ** 3
    assert np.allclose(ml_v2.holm(p), ck.holm(p))
    d = pd.bdate_range("2025-01-01", periods=200)
    y = rng.normal(0, 3, 200)
    pred = pd.concat([pd.DataFrame({"date": d, "y_true": y, "y_pred": f, "model": m, "horizon": h})
                      for h in ("1", "5") for m, f in (("rw", 0.0), ("a", 0.3 * y + rng.normal(0, 2, 200)),
                                                       ("b", rng.normal(0, 1, 200)))], ignore_index=True)
    mine = ml_v2.clark_west(pred).set_index(["horizon", "model"]).sort_index()
    ref = ck.clark_west(pred).set_index(["horizon", "model"]).sort_index()
    assert np.allclose(mine.cw_t, ref.cw_t) and np.allclose(mine.cw_p, ref.cw_p_unilat)
    assert mine.loc[("1", "a")].cw_p < 0.01


def test_fix_summary_has_no_hardcoded_block_count():
    src = Path(ml_v2.__file__).read_text()
    assert "/24" not in src and "dérive de b" not in src
