"""Smoke test de bout en bout du pipeline ML v2 (audit P9).

`ml_v2.cmd_run` complet (réglage TimeSeriesSplit, walk-forward, moyenne, stacking, DM, MCS, écriture
des sorties) sur un panel tronqué à < 2 ans contenant le début du hold-out figé (2024-11-28),
2 modèles (AR, ridge) et h ∈ {1, 5}. Les sorties vont dans un dossier temporaire : rien n'est écrit
dans `reports/ml/`. Vérifie le schéma de `results_v2.csv` et la durée (< 60 s).
"""
import time

import joblib
import numpy as np
import pandas as pd
import pytest
from conftest import need

from src import ml_v2

START, END = "2023-06-01", "2025-03-31"   # 22 mois, hold-out 2024-11-28 → 2025-03
MODELS = ("ar", "ridge")
HORIZONS = ("1", "5")
EXPECTED_COLUMNS = ["target", "model", "horizon", "rmse", "mae", "hit_rate", "rmse_ratio_rw", "dm_stat",
                    "dm_pvalue", "in_mcs", "mcs_pvalue", "n_test", "r2_oos_vs_rw", "test_start", "test_end",
                    "market_lag", "n_fail", "panel", "controls", "protocol"]


class _SequentialParallel:
    """Remplace `joblib.Parallel` (pas de process loky : plus rapide, et les patchs restent actifs)."""

    def __init__(self, *args, **kwargs):
        pass

    def __call__(self, tasks):
        return [f(*a, **k) for f, a, k in tasks]


@pytest.fixture(scope="module")
def smoke(tmp_path_factory):
    need(ml_v2.PANEL_PATH)
    out = tmp_path_factory.mktemp("ml_v2_smoke")
    full = ml_v2.load_panel()
    panel = full.loc[START:END].copy()
    assert (panel.index.max() - panel.index.min()).days < 2 * 365
    real = ml_v2.OUT_DIR / "results_v2.csv"
    real_mtime = real.stat().st_mtime if real.exists() else None
    orig_run_horizon = ml_v2.run_horizon

    mp = pytest.MonkeyPatch()
    mp.setattr(ml_v2, "OUT_DIR", out)
    mp.setattr(ml_v2, "ROOT", out)  # cmd_run affiche path.relative_to(ROOT)
    mp.setattr(ml_v2, "TEAM_DIR", out / "team")
    mp.setattr(ml_v2, "load_panel", lambda: panel)
    mp.setattr(ml_v2, "run_horizon",
               lambda *a, **k: orig_run_horizon(*a, **{**k, "models": MODELS, "verbose": False}))
    mp.setattr(joblib, "Parallel", _SequentialParallel)
    t0 = time.time()
    try:
        rc = ml_v2.cmd_run("be_10y", 1, HORIZONS, controls=True)
    finally:
        mp.undo()
    secs = time.time() - t0
    res = pd.read_csv(out / "results_v2.csv")
    return {"rc": rc, "secs": secs, "res": res, "out": out, "real": real, "real_mtime": real_mtime}


def test_smoke_runs_fast(smoke):
    assert smoke["rc"] == 0
    assert smoke["secs"] < 60, f"pipeline v2 tronqué : {smoke['secs']:.0f} s"


def test_smoke_results_schema(smoke):
    res = smoke["res"]
    assert list(res.columns) == EXPECTED_COLUMNS
    if smoke["real"].exists():  # même schéma que la sortie publiée
        assert list(pd.read_csv(smoke["real"], nrows=1).columns) == EXPECTED_COLUMNS
    assert set(res.horizon.astype(str)) == set(HORIZONS)
    assert set(res.model) == {"rw", *MODELS, "avg", "stack"}
    assert len(res) == len(HORIZONS) * (len(MODELS) + 3)
    assert not res.duplicated(["target", "model", "horizon", "market_lag", "controls"]).any()


def test_smoke_results_values(smoke):
    res = smoke["res"]
    assert (res.target == "be_10y").all() and (res.market_lag == 1).all() and res.controls.all()
    assert (res.rmse > 0).all() and (res.mae > 0).all() and np.isfinite(res.rmse_ratio_rw).all()
    rw = res[res.model == "rw"]
    assert np.allclose(rw.rmse_ratio_rw, 1.0) and rw.dm_pvalue.isna().all()
    other = res[res.model != "rw"]
    assert other.dm_pvalue.between(0, 1).all() and other.hit_rate.between(0, 1).all()
    assert res.mcs_pvalue.between(0, 1).all() and res.in_mcs.dtype == bool
    assert res.groupby("horizon").n_test.nunique().eq(1).all(), "pertes non alignées entre modèles"
    assert (pd.to_datetime(res.test_start) >= ml_v2.HOLDOUT_START).all()
    assert (pd.to_datetime(res.test_end) <= pd.Timestamp(END)).all()
    assert (res.n_fail == 0).all()


def test_smoke_side_outputs_in_tmp_only(smoke):
    out = smoke["out"]
    pred = pd.read_parquet(out / "predictions_v2_be_10y.parquet")
    assert {"date", "y_true", "y_pred", "model", "horizon", "train_end"} <= set(pred.columns)
    assert (pd.to_datetime(pred.train_end) < pd.to_datetime(pred.date)).all()
    assert (out / "hyperparams_v2_be_10y.json").exists()
    if smoke["real_mtime"] is not None:
        assert smoke["real"].stat().st_mtime == smoke["real_mtime"], "reports/ml/results_v2.csv modifié"
