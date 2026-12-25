"""L10 — ML v2 : ECM/VECM point mort–Brent, nouveaux algorithmes, cible hebdo, Model Confidence Set.

Reprend le protocole de `src/ml.py` (features datées t, flashs interdits, TimeSeriesSplit gap ≥ h avant
le hold-out, walk-forward à fenêtre croissante réestimé chaque mois) avec `--market-lag 1` par défaut :
toute série de marché relevée, ou supposée relevée, après la Bundesbank (Brent, futures, EURUSD, points morts US, VIX…)
entre décalée d'un jour ouvré.

Horizons : 1, 5, 21 jours ouvrés TARGET (y = cible(t+h) − cible(t), bp) et cible hebdomadaire `1w`
(Δ dernier jour ouvré de la semaine → dernier jour ouvré de la semaine suivante, échantillon hebdo).

Commandes :
    uv run python -m src.ml_v2 run     [--target be_10y] [--market-lag 1] [--no-controls]
    uv run python -m src.ml_v2 explain [--target be_10y]
    uv run python -m src.ml_v2 summary

Hold-out figé au 2024-11-28 (identique à la v1), jamais vu au réglage.
"""
from __future__ import annotations

import argparse
import itertools
import json
import os
import re
import sys
import time
import warnings
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.base import BaseEstimator, RegressorMixin
from sklearn.compose import TransformedTargetRegressor
from sklearn.ensemble import ExtraTreesRegressor, RandomForestRegressor
from sklearn.linear_model import ElasticNet, LinearRegression, Ridge
from sklearn.neural_network import MLPRegressor
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import StandardScaler
from sklearn.svm import SVR

from src import ml

ROOT = ml.ROOT
OUT_DIR = ml.OUT_DIR
WORK_DIR = ml.WORK_DIR
PANEL_PATH = ml.PANEL_PATH

DEFAULT_TARGET = "be_10y"
DEFAULT_MARKET_LAG = 1
HOLDOUT_START = pd.Timestamp("2024-11-28")   # = v1 (reports/ml/results*.csv, test_start)
DAILY_HORIZONS = (1, 5, 21)
WEEKLY = "1w"
HORIZONS = (*[str(h) for h in DAILY_HORIZONS], WEEKLY)
N_WLAGS = 4                                  # Δ hebdo retardés (cible hebdo)
N_BLAGS = 4                                  # ΔBrent retardés (ECM)
FORBIDDEN = ml.FORBIDDEN
SEED = ml.SEED
MCS_SIZE = 0.10
MCS_REPS = 1000
N_JOBS_MODEL = int(os.environ.get("ML_V2_JOBS", "4"))

# Protocole allégé (walk-forward trop long) activé par `--fast` : grilles LightGBM réglé
# 16 → 6 et MLP 4 → 2, réestimation trimestrielle (1 bloc mensuel sur 3) des modèles lents. Entre deux
# réestimations, le modèle du dernier réajustement prévoit les blocs suivants (train plus ancien : causal).
# Par défaut : protocole complet (≈ 2 min par cible sur machine libre le 2026-12-01 ; > 45 min la veille
# sur machine saturée).
SLOW_MODELS = ("lgbm_tuned", "mlp", "svr", "rf", "et")
FAST = os.environ.get("ML_V2_FAST", "0") == "1"
REFIT_EVERY_SLOW = 3 if FAST else 1
N_LGBM_TUNED = 6 if FAST else 16
MLP_ALPHAS = (1.0,) if FAST else (1e-2, 1.0)

BASE_MODELS = ("ar", "ridge", "lasso", "lgbm", "enet", "rf", "et", "lgbm_tuned", "svr", "mlp",
               "msar", "ecm", "ecm_ttf", "vecm")
SERIES_MODELS = ("msar", "vecm")            # modèles de séries (niveau/Δ), pas de matrice X
COMBOS = ("avg", "stack")
ALL_MODELS = ("rw", *BASE_MODELS, *COMBOS)
NONLINEAR = ("lgbm", "rf", "et", "lgbm_tuned", "svr", "mlp")

# Contrôles du panel v2 (stats, `data/work/stats/panel.md`), utilisés s'ils sont présents :
# nom → (échelle vers bp/points, ajouter le niveau comme feature, règle de décalage).
# `*_l1` = déjà décalés d'un jour ouvré par stats (relevés à New York) : pris tels quels.
# `de_nom*` = Svensson Bundesbank, même heure que le point mort par hypothèse : contemporains.
# `us_be*_l1` et `lp_wti_l1` ne sont pas repris : doublons de `us_*`/`mkt_wti_*` v1 décalés de market_lag.
CONTROLS = {
    "vix_l1": (1.0, True, "l1"),
    "lp_eurusd_ny_l1": (100.0, False, "l1"),
    "de_nom10y": (100.0, False, "none"),
    "de_nom5y": (100.0, False, "none"),
}


# ---------------------------------------------------------------------------
# Données
# ---------------------------------------------------------------------------
def load_panel() -> pd.DataFrame:
    return pd.read_parquet(PANEL_PATH)


def panel_stamp(panel: pd.DataFrame) -> str:
    mt = __import__("datetime").datetime.fromtimestamp(PANEL_PATH.stat().st_mtime).strftime("%Y-%m-%d %H:%M")
    return f"panel.parquet modifié {mt}, {panel.index.min().date()} → {panel.index.max().date()}, {panel.shape[1]} col."


def control_columns(panel: pd.DataFrame) -> dict[str, str]:
    """Contrôles v2 présents dans le panel → règle de décalage."""
    return {c: v[2] for c, v in CONTROLS.items() if c in panel.columns}


def _ecb_aux(panel: pd.DataFrame, target: str) -> str | None:
    """Courbe de contrôle BCE de la cible (`be_10y` → `be_ecb_10y`, `be_ns_10y` → `be_ns_ecb_10y`)."""
    m = re.fullmatch(r"(be(?:_ns)?)_(\d+y)", target)
    if not m:
        return None
    c = f"{m.group(1)}_ecb_{m.group(2)}"
    return c if c in panel.columns else None


def build_daily_X(panel: pd.DataFrame, target: str, market_lag: int, controls: bool = True) -> pd.DataFrame:
    """Features v1 (`ml.build_features`) + contrôles v2 (si `controls`) + colonnes auxiliaires `aux_*`
    (niveaux pour l'ECM, ΔBrent retardés). Les `aux_*` n'entrent que dans l'ECM."""
    X = ml.build_features(panel, target, market_lag).copy()
    idx = panel.index
    ecb = _ecb_aux(panel, target)
    if ecb and "tgt_ecb_spread_l1" not in X:
        X["tgt_ecb_spread_l1"] = ((panel[target] - panel[ecb]) * 100.0).ffill(limit=ml.LEVEL_FFILL).shift(1)
    for c, rule in (control_columns(panel) if controls else {}).items():
        scale, add_level, _ = CONTROLS[c]
        x = panel[c].astype(float)
        if rule == "mlag":
            x = x.shift(market_lag)
        x = x.ffill(limit=ml.LEVEL_FFILL)
        for w in (1, 5, 21):
            X[f"ctl_{c}_d{w}"] = (x - x.shift(w)) * scale
        if add_level:
            X[f"ctl_{c}_lvl"] = x
    lvl = ml.target_level(panel, target).ffill(limit=ml.LEVEL_FFILL) * 100.0
    X["aux_lvl"] = lvl
    lpb = panel["lp_brent"].shift(market_lag).ffill(limit=ml.LEVEL_FFILL) * 100.0
    lpt = panel["lp_ttf"].shift(market_lag).ffill(limit=ml.LEVEL_FFILL) * 100.0
    X["aux_lpb"] = lpb
    X["aux_lpttf"] = lpt
    db = lpb.diff()
    for k in range(N_BLAGS):
        X[f"aux_dbrent_l{k}"] = db.shift(k)
    X.index = idx
    bad = [c for c in X.columns if FORBIDDEN in c.lower()]
    if bad:
        raise ValueError(f"features interdites (look-ahead flash) : {bad}")
    return X


def week_ends(index: pd.DatetimeIndex) -> pd.DatetimeIndex:
    """Dernier jour du panel de chaque semaine (vendredi, ou la veille si férié TARGET).
    La dernière semaine est écartée si elle est incomplète (dernier jour < vendredi)."""
    s = pd.Series(index, index=index)
    per = index.to_period("W-FRI")
    we = s.groupby(per).max()
    if we.iloc[-1] < we.index[-1].end_time.normalize():
        we = we.iloc[:-1]
    return pd.DatetimeIndex(we.to_numpy()).as_unit("ns")


@dataclass
class HD:
    """Données d'un horizon (compatible avec `ml.tuning_splits` / `ml.walk_forward_splits`)."""
    label: str
    h: int                       # en pas du calendrier (jours ouvrés, ou semaines pour `1w`)
    X: pd.DataFrame
    y: pd.Series
    pos: np.ndarray
    calendar: pd.DatetimeIndex
    holdout_start: pd.Timestamp
    series: pd.DataFrame         # niveaux sur `calendar` (lvl bp, lpb = 100·log Brent décalé), ffill causal
    main_cols: list[str] = field(default_factory=list)
    ar_prefix: str = "tgt_dbe_l"
    dbe_prefix: str = "tgt_dbe_l"
    dbrent_prefix: str = "aux_dbrent_l"
    weekly: bool = False


def _series_frame(panel: pd.DataFrame, target: str, market_lag: int) -> pd.DataFrame:
    lvl = ml.target_level(panel, target).ffill() * 100.0
    lpb = panel["lp_brent"].shift(market_lag).ffill() * 100.0
    return pd.DataFrame({"lvl": lvl, "lpb": lpb}, index=panel.index)


def prepare(panel: pd.DataFrame, target: str, label: str, market_lag: int, controls: bool = True) -> HD:
    Xd = build_daily_X(panel, target, market_lag, controls)
    level = ml.target_level(panel, target)
    feat_cols = [c for c in Xd.columns if not c.startswith("aux_")]
    start = ml.coverage_start(Xd.loc[level.notna(), feat_cols])
    sf = _series_frame(panel, target, market_lag)
    if label != WEEKLY:
        h = int(label)
        y = ml.make_target(level, h)
        keep = (Xd.index >= start) & y.notna().to_numpy()
        pos = np.flatnonzero(keep)
        cal = panel.index
        hs = cal[cal.searchsorted(HOLDOUT_START)]
        return HD(label, h, Xd.loc[keep], y.loc[keep], pos, cal, hs, sf, feat_cols)
    cal = week_ends(panel.index)
    Xw = Xd.loc[cal].copy()
    lw = level.loc[cal]
    yw = ml.make_target(lw, 1)
    lw_f = Xd["aux_lvl"].loc[cal]
    dw = lw_f.diff()
    for k in range(N_WLAGS):
        Xw[f"wk_dbe_l{k}"] = dw.shift(k)
    bw = Xd["aux_lpb"].loc[cal].diff()
    for k in range(N_WLAGS):
        Xw[f"aux_wbrent_l{k}"] = bw.shift(k)
    keep = (Xw.index >= start) & yw.notna().to_numpy()
    pos = np.flatnonzero(keep)
    hs = cal[cal.searchsorted(HOLDOUT_START)]
    cols = [c for c in Xw.columns if not c.startswith("aux_")]
    return HD(label, 1, Xw.loc[keep], yw.loc[keep], pos, cal, hs, sf.loc[cal], cols,
              ar_prefix="wk_dbe_l", dbe_prefix="wk_dbe_l", dbrent_prefix="aux_wbrent_l", weekly=True)


WINSOR_PREFIX_V2 = ("mkt_", "ctl_")  # v1 : mkt_ seulement ; v2 ajoute les contrôles (VIX 2020, etc.)


class Prep2(ml.Prep):
    """`ml.Prep` (winsorisation aux quantiles du train du pli puis imputation médiane) étendue aux `ctl_*`."""

    def fit(self, X, y=None):
        X = self._select(X)
        self.columns_ = list(X.columns)
        self.wcols_ = [c for c in X.columns if c.startswith(WINSOR_PREFIX_V2)]
        self.lo_ = X[self.wcols_].quantile(self.winsor_q)
        self.hi_ = X[self.wcols_].quantile(1 - self.winsor_q)
        self.med_ = self._clip(X).median().fillna(0.0)
        return self


# ---------------------------------------------------------------------------
# ECM (relation de long terme estimée sur les seules lignes de train)
# ---------------------------------------------------------------------------
class ECMRegressor(BaseEstimator, RegressorMixin):
    """y(t,h) = c + α·ECT(t) + Σ γ_k ΔL(t−k) + Σ δ_k ΔlogBrent(t−k), ECT = L − a − b·logBrent [− c·logTTF].

    La relation de long terme (a, b[, c]) est estimée par MCO sur les lignes passées à `fit` uniquement
    (= lignes de train du pli) ; `fit_last_date_` mémorise la dernière date utilisée."""

    def __init__(self, p: int = 1, q: int = 1, ttf: bool = False, dbe_prefix: str = "tgt_dbe_l",
                 dbrent_prefix: str = "aux_dbrent_l"):
        self.p = p
        self.q = q
        self.ttf = ttf
        self.dbe_prefix = dbe_prefix
        self.dbrent_prefix = dbrent_prefix

    MIN_LR_ROWS = 250  # en deçà (TTF quotidien seulement depuis 2017-10-23), relation Brent seul

    def _lr_cols(self):
        return ["aux_lpb", "aux_lpttf"] if getattr(self, "ttf_used_", self.ttf) else ["aux_lpb"]

    def _ect(self, X: pd.DataFrame) -> np.ndarray:
        Z = X[self._lr_cols()].to_numpy(float)
        e = X["aux_lvl"].to_numpy(float) - self.lr_const_ - Z @ self.lr_coef_
        return np.where(np.isfinite(e), e, 0.0)

    def _design(self, X: pd.DataFrame) -> np.ndarray:
        cols = [f"{self.dbe_prefix}{k}" for k in range(self.p)] + [f"{self.dbrent_prefix}{k}" for k in range(self.q)]
        D = X[cols].to_numpy(float)
        if not hasattr(self, "d_lo_"):  # winsorisation 1 %/99 % aux quantiles du train (Brent 2020-04-21)
            self.d_lo_, self.d_hi_ = np.nanquantile(D, ml.WINSOR_Q, axis=0), np.nanquantile(D, 1 - ml.WINSOR_Q, axis=0)
        D = np.clip(D, self.d_lo_, self.d_hi_)
        D = np.where(np.isfinite(D), D, 0.0)
        return np.column_stack([self._ect(X), D])

    def fit(self, X: pd.DataFrame, y):
        X = pd.DataFrame(X)
        self.ttf_used_ = self.ttf
        L = X[["aux_lvl", *self._lr_cols()]].dropna()
        if self.ttf and len(L) < self.MIN_LR_ROWS:
            self.ttf_used_ = False
            L = X[["aux_lvl", *self._lr_cols()]].dropna()
        lr = LinearRegression().fit(L[self._lr_cols()].to_numpy(), L["aux_lvl"].to_numpy())
        self.lr_const_, self.lr_coef_ = float(lr.intercept_), lr.coef_.astype(float)
        for a in ("d_lo_", "d_hi_"):
            if hasattr(self, a):
                delattr(self, a)
        self.fit_last_date_ = L.index.max()
        self.fit_first_date_ = L.index.min()
        self.reg_ = LinearRegression().fit(self._design(X), np.asarray(y, float))
        self.alpha_ = float(self.reg_.coef_[0])
        return self

    def predict(self, X):
        return self.reg_.predict(self._design(pd.DataFrame(X)))


# ---------------------------------------------------------------------------
# Modèles de séries : VECM (statsmodels) et Markov-switching AR (statsmodels, 2 régimes)
# ---------------------------------------------------------------------------
def _vecm_fit(Y: np.ndarray, k: int):
    from statsmodels.tsa.vector_ar.vecm import VECM

    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        return VECM(Y, k_ar_diff=k, coint_rank=1, deterministic="ci").fit()


def _vecm_forecast(res, Y: np.ndarray, at: np.ndarray, h: int, k: int) -> np.ndarray:
    """Prévision de Δlvl sur h pas depuis chaque position `at` (info ≤ at), paramètres figés."""
    a, b, G, dc = res.alpha, res.beta, res.gamma, res.det_coef_coint.ravel()
    K = Y.shape[1]
    out = np.full(len(at), np.nan)
    for j, p in enumerate(at):
        if p < k + 1:
            continue
        hist = [Y[i] for i in range(p - k, p + 1)]
        for _ in range(h):
            dy = a @ (b.T @ hist[-1] + dc)
            for i in range(k):
                dy = dy + G[:, i * K:(i + 1) * K] @ (hist[-1 - i] - hist[-2 - i])
            hist.append(hist[-1] + dy)
        out[j] = hist[-1][0] - Y[p, 0]
    return out


def _msar_spec(d: np.ndarray, p: int):
    from statsmodels.tsa.regime_switching.markov_regression import MarkovRegression

    lags = np.column_stack([np.r_[np.full(k, np.nan), d[:-k]] for k in range(1, p + 1)])
    return MarkovRegression(d[p:], k_regimes=2, exog=lags[p:], switching_variance=True, switching_exog=False)


def _msar_fit(d: np.ndarray, p: int):
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        res = _msar_spec(d, p).fit(disp=False, search_reps=5, search_iter=10, rng=SEED)  # C2 : reproductible
    ok = bool(res.mle_retvals.get("converged", False)) and np.all(np.isfinite(res.params))
    return res, ok


def _msar_forecast(res, d: np.ndarray, at: np.ndarray, h: int, p: int) -> np.ndarray:
    names = list(res.model.param_names)
    prm = np.asarray(res.params)
    c = np.array([prm[names.index(f"const[{s}]")] for s in range(2)])
    phi = np.array([prm[i] for i, n in enumerate(names) if n.startswith("x")])
    P = res.regime_transition[:, :, 0]  # P[i, j] = Pr(S_t = i | S_{t−1} = j)
    last = int(at.max())
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        f = _msar_spec(d[: last + 1], p).filter(prm)
    probs = np.asarray(f.filtered_marginal_probabilities)  # ligne i ↔ d[i + p]
    out = np.full(len(at), np.nan)
    for j, t in enumerate(at):
        if t < p + 1:
            continue
        pi = probs[t - p]
        hist = list(d[t - p + 1: t + 1])
        tot = 0.0
        for _ in range(h):
            pi = P @ pi
            nxt = float(pi @ c) + float(phi @ np.array(hist[::-1][:p]))
            hist.append(nxt)
            tot += nxt
        out[j] = tot
    return out


def series_fit_predict(name: str, params: dict, hd: HD, train_rows: np.ndarray, test_rows: np.ndarray):
    """Ajuste un modèle de séries sur le calendrier jusqu'à la dernière position de train (incluse),
    puis prévoit Δ(h) pour chaque ligne de test avec les seules données ≤ t. Renvoie (préd, ok, info)."""
    cut = int(hd.pos[train_rows].max())
    at = hd.pos[test_rows]
    S = hd.series
    if name == "vecm":
        k = params["k"]
        Y = S[["lvl", "lpb"]].to_numpy(float)
        first = int(np.argmax(np.isfinite(Y).all(axis=1)))
        Yt = Y[first: cut + 1]
        res = _vecm_fit(Yt, k)
        pred = _vecm_forecast(res, Y[first:], at - first, hd.h, k)
        return pred, True, {"alpha_be": float(res.alpha[0, 0]), "alpha_brent": float(res.alpha[1, 0]),
                            "beta_brent": float(-res.beta[1, 0] / res.beta[0, 0])}
    if name == "msar":
        p = params["p"]
        lvl = S["lvl"].to_numpy(float)
        first = int(np.argmax(np.isfinite(lvl)))
        d = np.r_[0.0, np.diff(lvl[first:])]
        d = np.where(np.isfinite(d), d, 0.0)
        res, ok = _msar_fit(d[: cut + 1 - first], p)
        if not ok:
            return np.zeros(len(at)), False, {}
        return _msar_forecast(res, d, at - first, hd.h, p), True, {}
    raise ValueError(name)


# ---------------------------------------------------------------------------
# Modèles à matrice X
# ---------------------------------------------------------------------------
MLP_VAL_FRACTION = 0.15
MLP_N_ITER_NO_CHANGE = 20
MLP_MAX_ITER = 500
MLP_TOL = 1e-4


def temporal_es_split(n: int, gap: int, frac: float = MLP_VAL_FRACTION) -> tuple[np.ndarray, np.ndarray]:
    """Découpage temporel du train d'un pli pour l'arrêt précoce du MLP (lignes ordonnées dans le temps).

    Validation = les derniers `frac` des lignes ; train interne = les lignes antérieures, moins un trou de
    `gap` (= h) lignes : la cible de la dernière ligne du train interne, y(t, h), est réalisée avant
    l'origine de la première ligne de validation (positions strictement croissantes)."""
    n_val = max(2, int(np.ceil(frac * n)))
    n_in = n - n_val - gap
    if n_in < 10:
        raise ValueError(f"train trop court pour l'arrêt précoce temporel (n={n}, gap={gap})")
    return np.arange(n_in), np.arange(n - n_val, n)


class TemporalESMLP(BaseEstimator, RegressorMixin):
    """MLPRegressor (adam) avec arrêt précoce sur une validation **temporelle** (audit ML P2, correctif C1).

    sklearn (`early_stopping=True`) tire sa validation par `train_test_split` mélangé : avec des cibles
    chevauchantes (h = 5, 21), chaque point de validation a des voisins dans le train et l'arrêt ne détecte
    pas le sur-apprentissage. Ici : validation = derniers 15 % du train du pli, après un trou de h lignes
    (`temporal_es_split`). Même règle que sklearn par ailleurs : une époque = un `partial_fit` sur le train
    interne, R² de validation, arrêt après `n_iter_no_change` époques sans gain > `tol`, poids de la
    meilleure époque restaurés. Rien n'est réglé de plus que dans la v2 (grille inchangée)."""

    def __init__(self, hidden=(32,), alpha: float = 1e-2, gap: int = 1, validation_fraction: float = MLP_VAL_FRACTION,
                 n_iter_no_change: int = MLP_N_ITER_NO_CHANGE, max_iter: int = MLP_MAX_ITER, tol: float = MLP_TOL,
                 learning_rate_init: float = 1e-3, random_state: int = SEED):
        self.hidden = hidden
        self.alpha = alpha
        self.gap = gap
        self.validation_fraction = validation_fraction
        self.n_iter_no_change = n_iter_no_change
        self.max_iter = max_iter
        self.tol = tol
        self.learning_rate_init = learning_rate_init
        self.random_state = random_state

    def fit(self, X, y):
        X = np.asarray(X, float)
        y = np.asarray(y, float).ravel()
        inner, val = temporal_es_split(len(X), self.gap, self.validation_fraction)
        self.inner_rows_, self.val_rows_ = inner, val
        m = MLPRegressor(hidden_layer_sizes=tuple(self.hidden), alpha=self.alpha, early_stopping=False,
                         learning_rate_init=self.learning_rate_init, random_state=self.random_state)
        Xi, yi, Xv, yv = X[inner], y[inner], X[val], y[val]
        best, best_state, no_imp, scores = -np.inf, None, 0, []
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            for _ in range(self.max_iter):
                m.partial_fit(Xi, yi)
                sc = float(m.score(Xv, yv))
                scores.append(sc)
                no_imp = no_imp + 1 if sc < best + self.tol else 0
                if sc > best:
                    best = sc
                    best_state = ([c.copy() for c in m.coefs_], [b.copy() for b in m.intercepts_], len(scores))
                if no_imp > self.n_iter_no_change:
                    break
        m.coefs_, m.intercepts_, self.best_epoch_ = best_state
        self.mlp_, self.validation_scores_, self.best_validation_score_ = m, scores, best
        self.n_iter_ = len(scores)
        return self

    def predict(self, X):
        return self.mlp_.predict(np.asarray(X, float))


def make_model(name: str, params: dict, hd: HD, y_scale: float = 1.0):
    cols = hd.main_cols
    if name == "ar":
        c = [f"{hd.ar_prefix}{k}" for k in range(params["p"])]
        return Pipeline([("prep", Prep2(cols=c)), ("lr", LinearRegression())])
    if name in ("ridge", "lasso", "lgbm"):
        m = ml.make_model(name, params, y_scale)
        m.steps[0] = ("prep", Prep2(cols=cols, impute=name != "lgbm"))
        return m
    if name == "enet":
        return Pipeline([("prep", Prep2(cols=cols)), ("sc", StandardScaler()),
                         ("m", ElasticNet(alpha=params["c"] * y_scale, l1_ratio=params["l1_ratio"], max_iter=50_000))])
    if name in ("rf", "et"):
        cls = RandomForestRegressor if name == "rf" else ExtraTreesRegressor
        m = cls(n_estimators=300, max_depth=params["max_depth"], min_samples_leaf=params["min_samples_leaf"],
                max_features=0.33, random_state=SEED, n_jobs=N_JOBS_MODEL)
        return Pipeline([("prep", Prep2(cols=cols)), ("m", m)])
    if name == "lgbm_tuned":
        m = ml.LGBMRegressor(objective="l2", subsample=0.8, subsample_freq=1, random_state=SEED,
                             n_jobs=N_JOBS_MODEL, verbose=-1, **params)
        return Pipeline([("prep", Prep2(cols=cols, impute=False)), ("m", m)])
    if name == "svr":
        reg = Pipeline([("prep", Prep2(cols=cols)), ("sc", StandardScaler()),
                        ("m", SVR(kernel="rbf", C=params["C"], epsilon=params["epsilon"], gamma="scale"))])
        return TransformedTargetRegressor(regressor=reg, transformer=StandardScaler())
    if name == "mlp":
        reg = Pipeline([("prep", Prep2(cols=cols)), ("sc", StandardScaler()),
                        ("m", TemporalESMLP(hidden=params["hidden"], alpha=params["alpha"], gap=hd.h))])
        return TransformedTargetRegressor(regressor=reg, transformer=StandardScaler())
    if name in ("ecm", "ecm_ttf"):
        return ECMRegressor(p=params["p"], q=params["q"], ttf=name == "ecm_ttf",
                            dbe_prefix=hd.dbe_prefix, dbrent_prefix=hd.dbrent_prefix)
    raise ValueError(name)


def _lgbm_tuned_grid() -> list[dict]:
    full = [dict(zip(("num_leaves", "n_estimators", "learning_rate", "min_child_samples", "colsample_bytree",
                      "reg_lambda"), v))
            for v in itertools.product((7, 15, 31), (200, 500), (0.01, 0.03), (50, 200), (0.5, 0.8), (1.0, 10.0))]
    rng = np.random.default_rng(SEED)
    return [full[i] for i in sorted(rng.choice(len(full), N_LGBM_TUNED, replace=False))]


def grids(hd: HD) -> dict[str, list[dict]]:
    lags = (1, 2, 4)
    return {
        "ar": [{"p": p} for p in ((1, 2, 3, 5, 10) if not hd.weekly else (1, 2, 4))],
        "ridge": ml.GRIDS["ridge"],
        "lasso": ml.GRIDS["lasso"],
        "lgbm": ml.GRIDS["lgbm"],
        "enet": [{"c": float(c), "l1_ratio": r} for c in np.logspace(-3, 0, 6) for r in (0.2, 0.5, 0.8)],
        "rf": [{"max_depth": d, "min_samples_leaf": m} for d in (4, 8) for m in (20, 100)],
        "et": [{"max_depth": d, "min_samples_leaf": m} for d in (4, 8) for m in (20, 100)],
        "lgbm_tuned": _lgbm_tuned_grid(),
        "svr": [{"C": C, "epsilon": e} for C in (0.3, 1.0, 3.0) for e in (0.1, 0.5)],
        "mlp": [{"hidden": hl, "alpha": a} for hl in ((32,), (64, 32)) for a in MLP_ALPHAS],
        "msar": [{"p": 1}],
        "ecm": [{"p": p, "q": q} for p in lags for q in lags],
        "ecm_ttf": [{"p": p, "q": q} for p in lags for q in lags],
        "vecm": [{"k": k} for k in (1, 2, 4)],
    }


def fit_predict(name: str, params: dict, hd: HD, tr: np.ndarray, te: np.ndarray):
    """Renvoie (prévisions, ok, info, modèle ajusté ou None)."""
    if name == "rw":
        return np.zeros(len(te)), True, {}, None
    if name in SERIES_MODELS:
        p, ok, info = series_fit_predict(name, params, hd, tr, te)
        return p, ok, info, None
    ytr = hd.y.iloc[tr]
    m = make_model(name, params, hd, y_scale=float(np.std(ytr)))
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        m.fit(hd.X.iloc[tr], ytr)
        pred = m.predict(hd.X.iloc[te])
    info = {}
    if isinstance(m, ECMRegressor):
        info = {"alpha": m.alpha_, "b_brent": float(m.lr_coef_[0]), "lr_last_date": str(m.fit_last_date_.date())}
    return np.asarray(pred, float), True, info, m


# ---------------------------------------------------------------------------
# Stacking : méta-ridge sur prévisions hors échantillon uniquement
# ---------------------------------------------------------------------------
def stack_training_rows(oos: pd.DataFrame, p0: int, h: int) -> pd.DataFrame:
    """Lignes de méta-apprentissage admissibles pour un bloc de test commençant en position p0.

    `oos` : colonnes pos, train_end_pos, y_true, model, y_pred (prévisions des modèles de base).
    Gardées : prévisions hors échantillon (train_end_pos < pos − h) dont la cible est réalisée avant
    le bloc (pos + h < p0). Une prévision « dans l'échantillon » est une erreur, pas un filtre."""
    if (oos.train_end_pos >= oos.pos - h).any():
        raise ValueError("prévision dans l'échantillon transmise au stacking")
    ok = oos[oos.pos + h < p0]
    W = ok.pivot_table(index="pos", columns="model", values="y_pred")
    W = W.dropna()
    yv = ok.groupby("pos").y_true.first().loc[W.index]
    W["y_true"] = yv
    return W


def stack_fit_predict(meta: pd.DataFrame, base: list[str], Xte: pd.DataFrame) -> np.ndarray:
    m = Ridge(alpha=1.0, positive=True, fit_intercept=True)
    m.fit(meta[base].to_numpy(), meta["y_true"].to_numpy())
    return m.predict(Xte[base].to_numpy())


# ---------------------------------------------------------------------------
# Un horizon : réglage (CV) + walk-forward
# ---------------------------------------------------------------------------
def refit_due(name: str, block: int) -> bool:
    """Réestimation au bloc `block` du walk-forward : chaque mois, sauf modèles lents (1 mois sur 3)."""
    return name not in SLOW_MODELS or block % REFIT_EVERY_SLOW == 0


def run_horizon(panel: pd.DataFrame, target: str, label: str, market_lag: int, models=BASE_MODELS,
                verbose: bool = True, controls: bool = True) -> dict:
    t0 = time.time()
    hd = prepare(panel, target, label, market_lag, controls)
    G = grids(hd)
    splits = ml.tuning_splits(hd)
    cv_rows, best, oos_cv = [], {}, []
    for name in models:
        scores, preds_by = [], []
        for params in G[name]:
            mse, pr = [], []
            for tr, te in splits:
                p, ok, _, _ = fit_predict(name, params, hd, tr, te)
                mse.append(np.mean((hd.y.iloc[te].to_numpy() - p) ** 2))
                pr.append((tr, te, p))
            scores.append(float(np.mean(mse)))
            preds_by.append(pr)
            cv_rows.append({"horizon": label, "model": name, "params": json.dumps(params), "cv_mse": scores[-1]})
        i = int(np.argmin(scores))
        best[name] = G[name][i]
        for tr, te, p in preds_by[i]:
            oos_cv.append(pd.DataFrame({"pos": hd.pos[te], "train_end_pos": hd.pos[tr].max(),
                                        "y_true": hd.y.iloc[te].to_numpy(), "model": name, "y_pred": p}))
        if verbose:
            print(f"  [{target} {label}] tuning {name}: {best[name]} ({time.time() - t0:.0f}s)", flush=True)
    rw = float(np.mean([np.mean(hd.y.iloc[te].to_numpy() ** 2) for _, te in splits]))
    cv_rows.append({"horizon": label, "model": "rw", "params": "{}", "cv_mse": rw})
    oos_cv = pd.concat(oos_cv, ignore_index=True)

    preds, infos, fails = [], [], {m: 0 for m in models}
    oos_hold = []
    base = [m for m in models]
    fitted = {}  # modèles lents : dernier ajustement (réutilisé entre deux réestimations)
    for b, (tr, te) in enumerate(ml.walk_forward_splits(hd)):
        p0 = int(hd.pos[te[0]])
        blk = pd.DataFrame({"date": hd.X.index[te], "pos": hd.pos[te], "y_true": hd.y.iloc[te].to_numpy(),
                            "train_end": hd.X.index[tr[-1]], "train_end_pos": int(hd.pos[tr].max())})
        cur = {"rw": np.zeros(len(te))}
        for name in models:
            if not refit_due(name, b) and name in fitted:
                with warnings.catch_warnings():
                    warnings.simplefilter("ignore")
                    p, ok, info = np.asarray(fitted[name].predict(hd.X.iloc[te]), float), True, {}
            else:
                p, ok, info, m = fit_predict(name, best[name], hd, tr, te)
                if name in SLOW_MODELS:
                    fitted[name] = m
            if not ok:
                fails[name] += 1
            cur[name] = p
            if info:
                infos.append({"horizon": label, "block": b, "test_start": str(hd.X.index[te[0]].date()),
                              "model": name, **info})
        cur["avg"] = np.mean([cur[m] for m in base], axis=0)
        meta = stack_training_rows(pd.concat([oos_cv, *oos_hold], ignore_index=True), p0, hd.h)
        cur["stack"] = stack_fit_predict(meta, base, pd.DataFrame({m: cur[m] for m in base}))
        for name, p in cur.items():
            q = blk.copy()
            q["model"] = name
            q["y_pred"] = p
            preds.append(q)
        oos_hold.append(pd.concat([blk.assign(model=m, y_pred=cur[m]) for m in base], ignore_index=True)
                        [["pos", "train_end_pos", "y_true", "model", "y_pred"]])
    pred = pd.concat(preds, ignore_index=True)
    pred["horizon"] = label
    if verbose:
        print(f"  [{target} {label}] walk-forward fini ({time.time() - t0:.0f}s), échecs {fails}", flush=True)
    return {"label": label, "pred": pred, "cv": pd.DataFrame(cv_rows), "best": best, "fails": fails,
            "infos": pd.DataFrame(infos), "n_train0": int(len(ml.tuning_rows(hd))),
            "sample_start": str(hd.X.index[0].date()), "seconds": time.time() - t0,
            "n_features": len(hd.main_cols)}


# ---------------------------------------------------------------------------
# Métriques + MCS
# ---------------------------------------------------------------------------
def mcs_block_size(label: str) -> int:
    return 4 if label == WEEKLY else max(int(label), 5)


def model_confidence_set(pred: pd.DataFrame, label: str) -> tuple[set, pd.Series]:
    from arch.bootstrap import MCS

    L = pred.assign(loss=(pred.y_true - pred.y_pred) ** 2).pivot_table(index="date", columns="model", values="loss")
    L = L.dropna()
    # Modèles à pertes identiques (ex. lasso et elastic net réduits tous deux à la constante en hebdo) :
    # différentiel de variance nulle → statistique non finie. On garde un représentant, le jumeau hérite.
    twin = {}
    for c in L.columns:
        for k in L.columns:
            if k == c:
                break
            if k not in twin and np.allclose(L[c].to_numpy(), L[k].to_numpy(), rtol=0, atol=1e-12):
                twin[c] = k
                break
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        m = MCS(L.drop(columns=list(twin)), size=MCS_SIZE, reps=MCS_REPS, block_size=mcs_block_size(label),
                method="R", seed=SEED)
        m.compute()
    inc, pv = set(m.included), m.pvalues["Pvalue"].copy()
    for c, k in twin.items():
        pv[c] = pv[k]
        if k in inc:
            inc.add(c)
    return inc, pv


def metrics(pred: pd.DataFrame) -> pd.DataFrame:
    rows = []
    for label, gh in pred.groupby("horizon", sort=False):
        inc, pv = model_confidence_set(gh, label)
        h_dm = 1 if label == WEEKLY else int(label)
        rw = gh[gh.model == "rw"].set_index("date")
        rmse_rw = float(np.sqrt(np.mean((rw.y_true - rw.y_pred) ** 2)))
        for name, g in gh.groupby("model", sort=False):
            r = rw.loc[g.date]
            e = (g.y_true - g.y_pred).to_numpy()
            e_rw = (r.y_true - r.y_pred).to_numpy()
            nz = g.y_true.to_numpy() != 0
            hit = np.nan if name == "rw" else float(np.mean(np.sign(g.y_pred.to_numpy()[nz]) ==
                                                            np.sign(g.y_true.to_numpy()[nz])))
            dm, p = (np.nan, np.nan) if name == "rw" else ml.diebold_mariano(e, e_rw, h_dm)
            rmse = float(np.sqrt(np.mean(e ** 2)))
            rows.append({"model": name, "horizon": label, "rmse": rmse, "mae": float(np.mean(np.abs(e))),
                         "hit_rate": hit, "rmse_ratio_rw": rmse / rmse_rw, "dm_stat": dm, "dm_pvalue": p,
                         "in_mcs": name in inc, "mcs_pvalue": float(pv.get(name, np.nan)), "n_test": len(g),
                         "r2_oos_vs_rw": float(1 - np.sum(e ** 2) / np.sum(e_rw ** 2)),
                         "test_start": g.date.min().date().isoformat(), "test_end": g.date.max().date().isoformat()})
    return pd.DataFrame(rows)


# ---------------------------------------------------------------------------
# Commandes
# ---------------------------------------------------------------------------
def sfx(target: str, market_lag: int, controls: bool = True) -> str:
    return (f"_{target}" + ("" if market_lag == DEFAULT_MARKET_LAG else f"_mlag{market_lag}")
            + ("" if controls else "_noctl"))


def read_results(path: Path) -> pd.DataFrame:
    r = pd.read_csv(path)
    if "controls" not in r:
        r["controls"] = True
    r["controls"] = r.controls.astype(bool)
    r["horizon"] = r.horizon.astype(str)
    return r


def cmd_run(target: str, market_lag: int, horizons=HORIZONS, controls: bool = True) -> int:
    from joblib import Parallel, delayed

    panel = load_panel()
    stamp = panel_stamp(panel)
    if target not in panel.columns:
        raise SystemExit(f"{target} absent du panel ({stamp})")
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    WORK_DIR.mkdir(parents=True, exist_ok=True)
    ctl = control_columns(panel) if controls else {}
    print(f"{target} market_lag={market_lag} ; {stamp} ; contrôles : {ctl or 'aucun'}", flush=True)
    t0 = time.time()
    outs = Parallel(n_jobs=len(horizons), backend="loky")(
        delayed(run_horizon)(panel, target, lab, market_lag, controls=controls) for lab in horizons)
    pred = pd.concat([o["pred"] for o in outs], ignore_index=True)
    res = metrics(pred)
    res.insert(0, "target", target)
    res["market_lag"] = market_lag
    res["n_fail"] = res.apply(lambda r: next(o for o in outs if o["label"] == r.horizon)["fails"].get(r.model, 0),
                              axis=1)
    res["panel"] = stamp
    res["controls"] = controls
    res["protocol"] = "allégé" if FAST else "complet"
    s = sfx(target, market_lag, controls)
    path = OUT_DIR / "results_v2.csv"
    if market_lag == DEFAULT_MARKET_LAG:
        import fcntl

        with open(OUT_DIR / ".results_v2.lock", "w") as lk:  # runs concurrents (cibles / contrôles)
            fcntl.flock(lk, fcntl.LOCK_EX)
            old = read_results(path) if path.exists() else pd.DataFrame()
            if not old.empty:
                old = old[~((old.target == target) & (old.market_lag == market_lag) & (old.controls == controls))]
            allres = pd.concat([old, res], ignore_index=True)
            allres.to_csv(path, index=False)
    else:
        res.to_csv(OUT_DIR / f"results_v2{s}.csv", index=False)
    pred.to_parquet(OUT_DIR / f"predictions_v2{s}.parquet", index=False)
    (OUT_DIR / f"hyperparams_v2{s}.json").write_text(json.dumps(
        {"target": target, "market_lag": market_lag, "gbm_backend": ml.GBM_BACKEND, "panel": stamp,
         "controls": ctl, "slow_models": SLOW_MODELS, "refit_every_slow": REFIT_EVERY_SLOW, "params": {o["label"]: o["best"] for o in outs},
         "fails": {o["label"]: o["fails"] for o in outs},
         "sample_start": {o["label"]: o["sample_start"] for o in outs},
         "n_features": {o["label"]: o["n_features"] for o in outs},
         "seconds": {o["label"]: round(o["seconds"]) for o in outs}}, indent=2, default=str))
    pd.concat([o["cv"] for o in outs]).to_csv(WORK_DIR / f"tuning_v2{s}.csv", index=False)
    infos = [o["infos"] for o in outs if not o["infos"].empty]
    if infos:
        pd.concat(infos).to_csv(OUT_DIR / f"ecm_params_v2{s}.csv", index=False)
    sus = res[(res.horizon == "1") & (res.r2_oos_vs_rw > 0.3)]
    if not sus.empty:
        print(f"ALERTE fuite possible (R² OOS > 0,3 à h=1) : {sus.model.tolist()}", flush=True)
    with pd.option_context("display.width", 220, "display.max_columns", 20, "display.max_rows", 200):
        print(res[["model", "horizon", "rmse", "rmse_ratio_rw", "hit_rate", "dm_stat", "dm_pvalue", "in_mcs",
                   "n_test", "n_fail"]].round(4).to_string(index=False))
    print(f"→ {path.relative_to(ROOT)} ({time.time() - t0:.0f}s)")
    return 0


def _fit_on_pool(name: str, params: dict, hd: HD):
    tr = ml.tuning_rows(hd)
    m = make_model(name, params, hd, y_scale=float(np.std(hd.y.iloc[tr])))
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        m.fit(hd.X.iloc[tr], hd.y.iloc[tr])
    return m, tr


def cmd_explain(target: str, market_lag: int) -> int:
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from sklearn.inspection import permutation_importance

    s = sfx(target, market_lag)
    hp = json.loads((OUT_DIR / f"hyperparams_v2{s}.json").read_text())
    res = read_results(OUT_DIR / "results_v2.csv") if market_lag == DEFAULT_MARKET_LAG else \
        read_results(OUT_DIR / f"results_v2{s}.csv")
    res = res[(res.target == target) & (res.market_lag == market_lag) & res.controls]
    panel = load_panel()
    lines = [f"# Interprétation v2 — cible `{target}` (market_lag={market_lag})", "",
             f"Panel : {hp['panel']}.", ""]

    # 1. ECM : vitesse de correction
    lines += ["## Vitesse de correction (ECM)", "",
              "ECM direct : y(t,h) = c + α_h·ECT(t) + Δ retardés, ECT = L − a − b·100·log Brent, (a, b) par MCO sur "
              "les seules lignes de train. α_h = part de l'écart corrigée en h pas. Demi-vie (jours ouvrés) = "
              "h·ln 0,5 / ln(1 + α_h). Pool = tout l'échantillon avant le hold-out ; walk-forward = médiane "
              "[min, max] sur les réestimations mensuelles (24 ou 25 blocs selon l'horizon).", "",
              "| horizon | modèle | α_h (pool) | b (bp par +1 % Brent) | demi-vie (j) | α_h walk-forward | RMSE/RW | DM p | MCS |",
              "|---|---|---|---|---|---|---|---|---|"]
    ecmp = pd.read_csv(OUT_DIR / f"ecm_params_v2{s}.csv") if (OUT_DIR / f"ecm_params_v2{s}.csv").exists() else None
    ecm_rows = {}
    for lab in HORIZONS:
        hd = prepare(panel, target, lab, market_lag)
        steps = 5 if lab == WEEKLY else int(lab)  # en jours ouvrés
        for name in ("ecm", "ecm_ttf"):
            m, _ = _fit_on_pool(name, hp["params"][lab][name], hd)
            a = m.alpha_
            hl = steps * np.log(0.5) / np.log1p(a) if -1 < a < 0 else np.nan
            wf = ecmp[(ecmp.horizon.astype(str) == lab) & (ecmp.model == name)].alpha if ecmp is not None else pd.Series()
            r = res[(res.horizon == lab) & (res.model == name)].iloc[0]
            ecm_rows[(lab, name)] = {"alpha": a, "hl": hl, "ratio": r.rmse_ratio_rw, "p": r.dm_pvalue}
            lines.append(f"| {lab} | {name} | {a:+.4f} | {m.lr_coef_[0]:.3f} | {hl:.0f} | "
                         f"{wf.median():+.4f} [{wf.min():+.4f}, {wf.max():+.4f}] | {r.rmse_ratio_rw:.3f} | "
                         f"{r.dm_pvalue:.3f} | {'oui' if r.in_mcs else 'non'} |")
    if ecmp is not None and (ecmp.model == "vecm").any():
        v = ecmp[ecmp.model == "vecm"]
        lines += ["", "VECM (rang 1, constante dans la relation) — α du point mort (par pas), médiane walk-forward : " +
                  ", ".join(f"{lab} {g.alpha_be.median():+.4f} (Brent {g.alpha_brent.median():+.4f}, β {g.beta_brent.median():.3f})"
                            for lab, g in v.groupby(v.horizon.astype(str))) + "."]

    # 2. Permutation : meilleur modèle non linéaire par horizon
    lines += ["", "## Importance par permutation — meilleur modèle non linéaire", "",
              "Modèle ajusté sur le pool avant hold-out (hyperparamètres retenus), permutation sur le hold-out "
              "(10 répétitions), hausse de MSE en bp².", ""]
    perm_all = []
    for lab in HORIZONS:
        r = res[(res.horizon == lab) & (res.model.isin(NONLINEAR))].sort_values("rmse_ratio_rw").iloc[0]
        hd = prepare(panel, target, lab, market_lag)
        m, _ = _fit_on_pool(r.model, hp["params"][lab][r.model], hd)
        te = np.flatnonzero(hd.X.index >= hd.holdout_start)
        Xte, yte = hd.X.iloc[te], hd.y.iloc[te]
        pi = permutation_importance(m, Xte, yte, scoring="neg_mean_squared_error", n_repeats=10,
                                    random_state=SEED, n_jobs=1)
        imp = pd.DataFrame({"horizon": lab, "model": r.model, "feature": Xte.columns, "mse_increase": pi.importances_mean,
                            "std": pi.importances_std})
        imp = imp[imp.feature.isin(hd.main_cols)].sort_values("mse_increase", ascending=False)
        perm_all.append(imp)
        lines.append(f"- **{lab}** — {r.model} (RMSE/RW {r.rmse_ratio_rw:.3f}) : " +
                     ", ".join(f"`{q.feature}` {q.mse_increase:+.3f}" for q in imp.head(8).itertuples()))
    pd.concat(perm_all).to_csv(OUT_DIR / f"importance_perm_v2{s}.csv", index=False)

    # 3. Figure h = 21
    pred = pd.read_parquet(OUT_DIR / f"predictions_v2{s}.parquet")
    r21 = res[(res.horizon == "21") & (res.model != "rw")].sort_values("rmse_ratio_rw")
    bm = r21.iloc[0].model
    p = pred[pred.horizon == "21"].pivot_table(index="date", columns="model", values="y_pred")
    yt = pred[(pred.horizon == "21") & (pred.model == "rw")].set_index("date").y_true
    fig, ax = plt.subplots(figsize=(10, 4))
    ax.plot(yt.index, yt, lw=0.8, color="0.55", label="réalisé Δ21j")
    ax.plot(p.index, p[bm], lw=1.4, color="#1f5fa8", label=f"{bm} (RMSE/RW {r21.iloc[0].rmse_ratio_rw:.3f})")
    if bm != "ecm":
        rr = res[(res.horizon == "21") & (res.model == "ecm")].iloc[0]
        ax.plot(p.index, p["ecm"], lw=1.1, color="#c0504d", label=f"ecm (RMSE/RW {rr.rmse_ratio_rw:.3f})")
    ax.axhline(0, color="0.3", lw=0.6)
    ax.set_ylabel("bp")
    ax.set_title(f"{target} : Δ à 21 jours ouvrés, hold-out walk-forward (market_lag={market_lag})")
    ax.legend(frameon=False, fontsize=8)
    fig.tight_layout()
    fig_path = OUT_DIR / f"forecast_vs_actual_h21_v2{s}.png"
    fig.savefig(fig_path, dpi=130)
    plt.close(fig)
    lines += ["", f"Figure : `{fig_path.relative_to(ROOT)}` (meilleur modèle hors RW à h = 21 : {bm}, plus l'ECM).",
              f"Tableaux : `reports/ml/importance_perm_v2{s}.csv`, `reports/ml/ecm_params_v2{s}.csv`."]

    # écrit/complète importance_v2.md (une section par cible)
    out = OUT_DIR / "importance_v2.md"
    block = "\n".join(lines) + "\n"
    marker = f"<!-- target={target} mlag={market_lag} -->"
    old = out.read_text() if out.exists() else ""
    parts = [x for x in re.split(r"(?=<!-- target=)", old) if x.strip() and not x.startswith(marker)]
    out.write_text("".join(sorted(parts + [marker + "\n" + block])))
    (WORK_DIR / f"ecm_summary_v2{s}.json").write_text(json.dumps(
        {f"{k[0]}|{k[1]}": v for k, v in ecm_rows.items()}, indent=2, default=float))
    print(block)
    print(f"→ {out.relative_to(ROOT)} ; {fig_path.relative_to(ROOT)}")
    return 0


def _fmt_p(p: float) -> str:
    return "" if not np.isfinite(p) else (f"{p:.3f}" if p >= 0.001 else "<0,001")


def _best(g: pd.DataFrame, ratio: str = "rmse_ratio_rw") -> str:
    if g.empty:
        return "—"
    b = g[g.model != "rw"].sort_values(ratio).iloc[0]
    return f"{b.model} {b[ratio]:.3f} (p {_fmt_p(b.dm_pvalue)})"


def comparison_lines(allres: pd.DataFrame, target: str = "be_10y") -> list[str]:
    """v1 / v2 sans contrôles / v2 avec contrôles (+ run v2 sur le panel 82 col., protocole complet)."""
    cols = {}
    v1 = OUT_DIR / "results_mlag1.csv"
    if v1.exists():
        r1 = pd.read_csv(v1)
        r1["ratio"] = r1.rmse / r1.horizon.map(r1[r1.model == "rw"].set_index("horizon").rmse)
        r1["horizon"] = r1.horizon.astype(str)
        cols["v1 (5 modèles)"] = (r1, "ratio")
    g = allres[allres.target == target]
    cols["v2 sans contrôles"] = (g[~g.controls], "rmse_ratio_rw")
    cols["v2 avec contrôles"] = (g[g.controls], "rmse_ratio_rw")
    old = OUT_DIR / "results_v2_panel82.csv"
    if old.exists():
        cols["v2 avec contrôles, panel 82 col., protocole complet"] = (read_results(old), "rmse_ratio_rw")
    out = [f"## v1 / v2 sans contrôles / v2 avec contrôles (`{target}`, market_lag = 1, meilleur modèle hors RW : "
           "RMSE/RW, DM p)", "", "| horizon | " + " | ".join(cols) + " |", "|---" * (len(cols) + 1) + "|"]
    for lab in HORIZONS:
        out.append(f"| {lab} | " + " | ".join(_best(r[r.horizon == lab], k) for r, k in cols.values()) + " |")
    return out + [""]


HALF_SPLIT = pd.Timestamp("2025-11-28")   # moitiés du hold-out (audit P8) : 2024-11-28 → 2025-11-27 / 2025-11-28 → fin
PRE_FIX = WORK_DIR / "results_v2_pre_fix.csv"  # copie de results_v2.csv avant les correctifs ml-fix (MLP avant/après)


def holm(p) -> np.ndarray:
    """p-values ajustées de Holm (step-down), même code que `data/work/ml-audit/checks.py`."""
    p = np.asarray(p, float)
    o = np.argsort(p)
    m = len(p)
    adj = np.maximum.accumulate((m - np.arange(m)) * p[o])
    out = np.empty(m)
    out[o] = np.minimum(adj, 1)
    return out


def clark_west(pred: pd.DataFrame) -> pd.DataFrame:
    """Clark-West (2007) vs RW (prévision nulle, emboîtée dans chaque modèle) : f = e_rw² − (e_m² − ŷ²),
    t = moyenne / √(NW Bartlett h−1 / n), p unilatéral (H1 : le modèle améliore la RW)."""
    from scipy import stats as sst

    rows = []
    for (lab, name), g in pred[pred.model != "rw"].groupby(["horizon", "model"], sort=False):
        h = 1 if lab == WEEKLY else int(lab)
        g = g.sort_values("date")
        f = (g.y_true ** 2 - ((g.y_true - g.y_pred) ** 2 - g.y_pred ** 2)).to_numpy()
        t = f.mean() / np.sqrt(ml.nw_variance(f, max(h - 1, 0)) / len(f))
        rows.append({"horizon": str(lab), "model": name, "cw_t": float(t), "cw_p": float(sst.norm.sf(t)),
                     "n": len(f)})
    return pd.DataFrame(rows)


def load_predictions(target: str, controls: bool = True) -> pd.DataFrame | None:
    f = OUT_DIR / f"predictions_v2{sfx(target, DEFAULT_MARKET_LAG, controls)}.parquet"
    if not f.exists():
        return None
    q = pd.read_parquet(f)
    q["horizon"] = q.horizon.astype(str)
    q["date"] = pd.to_datetime(q.date)
    return q


def half_metrics(pred: pd.DataFrame) -> dict[int, pd.DataFrame]:
    """`metrics` (RMSE/RW, DM, MCS) recalculé sur chaque moitié du hold-out."""
    return {1: metrics(pred[pred.date < HALF_SPLIT]), 2: metrics(pred[pred.date >= HALF_SPLIT])}


def half_lines(target: str, hm: dict[int, pd.DataFrame]) -> list[str]:
    from scipy import stats as sst

    order = {h: i for i, h in enumerate(HORIZONS)}
    a, b = hm[1], hm[2]
    out = [f"### Par moitié du hold-out (`{target}`, coupure {HALF_SPLIT.date()})", "",
           "| horizon | n 1/2 | meilleur, moitié 1 (RMSE/RW, DM p) | meilleur, moitié 2 | battent la RW 1 / 2 "
           "(DM < 0, p < 0,05) | RW ∈ MCS 1/2 | taille MCS 1/2 | ρ Spearman 1↔2 |", "|---|---|---|---|---|---|---|---|"]
    # Holm sur la famille des DM par moitié de cette cible (modèles × horizons × 2 moitiés)
    fam = pd.concat([a.assign(half=1), b.assign(half=2)])
    fam = fam[fam.model != "rw"].copy()
    fam["holm"] = holm(fam.dm_pvalue.to_numpy())
    rhos = {}
    for lab in sorted(a.horizon.unique(), key=lambda x: order.get(x, 9)):
        ga, gb = a[a.horizon == lab].set_index("model"), b[b.horizon == lab].set_index("model")
        mods = [m for m in ga.index if m != "rw"]
        rho = rhos[lab] = sst.spearmanr(ga.loc[mods].rmse_ratio_rw, gb.loc[mods].rmse_ratio_rw).statistic
        win = [", ".join(g[(g.index != "rw") & (g.dm_stat < 0) & (g.dm_pvalue < 0.05)].index) or "—" for g in (ga, gb)]
        out.append(f"| {lab} | {int(ga.n_test.iloc[0])} / {int(gb.n_test.iloc[0])} | {_best(ga.reset_index())} | "
                   f"{_best(gb.reset_index())} | {win[0]} / {win[1]} | "
                   f"{'oui' if ga.loc['rw'].in_mcs else 'non'}/{'oui' if gb.loc['rw'].in_mcs else 'non'} | "
                   f"{int(ga.in_mcs.sum())}/{int(gb.in_mcs.sum())} (sur {len(ga)}) | {rho:+.2f} |")
    out.append("")
    w = fam[(fam.dm_stat < 0) & (fam.dm_pvalue < 0.05)]
    if w.empty:
        out.append("Aucun modèle ne bat la RW dans l'une ou l'autre moitié.")
    else:
        out.append("Gains par moitié (DM < 0, p < 0,05) : " + ", ".join(
            f"{r.model} {r.horizon} moitié {r.half} ({r.rmse_ratio_rw:.3f}, p={_fmt_p(r.dm_pvalue)}, Holm "
            f"{_fmt_p(r.holm)})" for r in w.itertuples()) + f" — Holm sur les {len(fam)} tests DM par moitié de la cible.")
        nl1 = w[(w.half == 2) & (w.horizon == "1") & w.model.isin(NONLINEAR)]
        if not nl1.empty:
            rho1 = f"{rhos.get('1', np.nan):+.2f}"
            out.append(f"**Non robuste** : le gain non linéaire à 1 jour de la 2e moitié ({', '.join(nl1.model)}) "
                       f"repose sur une seule année, ne survit pas à la correction de Holm "
                       f"(p ajusté min {_fmt_p(nl1.holm.min())}), disparaît sur l'ensemble du hold-out et le "
                       f"classement à 1 jour n'est pas stable entre moitiés (ρ = {rho1}). Le hold-out a de plus "
                       "déjà servi à la v1 : ce n'est pas une validation.")
    rw_out = [f"{r.horizon} moitié {h}" for h, g in hm.items() for r in g[(g.model == "rw") & ~g.in_mcs].itertuples()]
    out.append("La RW est dans le MCS dans les deux moitiés à tous les horizons." if not rw_out else
               "La RW sort du MCS à : " + ", ".join(rw_out) + ".")
    return out + [""]


def msar_fail_text(target: str, fails: dict) -> str:
    """« k/N » avec N = nombre de blocs du walk-forward lu dans les prévisions (25 à h = 1, 5 ; 24 sinon)."""
    pred = load_predictions(target)
    nb = {} if pred is None else pred[pred.model == "msar"].groupby("horizon").train_end.nunique().to_dict()
    return f"{target} " + ", ".join(f"{k} : {v['msar']} sur {nb.get(k, '?')} blocs" for k, v in fails.items())


def multiplicity_lines(allres: pd.DataFrame) -> list[str]:
    """Ligne « multiplicité » (DM sur tout results_v2.csv) + Clark-West corrigé de Holm (audit P6)."""
    t = allres[allres.model != "rw"]
    n = len(t)
    gains = int(((t.dm_stat < 0) & (t.dm_pvalue < 0.05)).sum())
    losses = int(((t.dm_stat > 0) & (t.dm_pvalue < 0.05)).sum())
    hp = holm(t.dm_pvalue.to_numpy())
    rej = t[hp < 0.05]
    rej_g = int((rej.dm_stat < 0).sum())
    nconf = t.groupby(["target", "controls"]).ngroups
    out = ["## Tests multiples et Clark-West", "",
           f"**Multiplicité** : {n} tests DM vs RW dans `results_v2.csv` ({t.model.nunique()} modèles × "
           f"{t.horizon.nunique()} horizons × {nconf} configurations cible/contrôles). Sous H0, on attend "
           f"≈ {0.025 * n:.1f} faux « gains » à p < 0,05 (bilatéral) ; observés : {gains} gain(s), {losses} perte(s) "
           f"significative(s). Après Holm : {len(rej)} rejet(s), dont {rej_g} gain(s)"
           + (" (pertes : " + ", ".join(f"{r.model} {r.horizon} {r.target}{'' if r.controls else ' sans contrôles'}"
                                     for r in rej[rej.dm_stat > 0].itertuples()) + ")"
              if len(rej) > rej_g else "") + ".", ""]
    cws = []
    for (target, ctl), _ in t.groupby(["target", "controls"]):
        pr = load_predictions(target, bool(ctl))
        if pr is not None:
            cws.append(clark_west(pr).assign(config=f"{target}" + ("" if ctl else " sans contrôles")))
    if not cws:
        return out
    cw = pd.concat(cws, ignore_index=True)
    cw["holm"] = holm(cw.cw_p.to_numpy())
    sig = cw[cw.cw_p < 0.05].sort_values("cw_p")
    out += [f"**Clark-West** (test adapté aux modèles qui emboîtent la RW, unilatéral, HAC Bartlett h−1) : {len(cw)} "
            f"tests, {len(sig)} à p < 0,05 non corrigé, **{int((cw.holm < 0.05).sum())} après Holm**.", "",
            "| configuration | horizon | CW p < 0,05 (non corrigé) | p min (modèle) | p Holm min |", "|---|---|---|---|---|"]
    order = {h: i for i, h in enumerate(HORIZONS)}
    for (cfg, lab), g in sorted(cw.groupby(["config", "horizon"]), key=lambda kv: (kv[0][0], order.get(kv[0][1], 9))):
        b = g.sort_values("cw_p").iloc[0]
        s = g[g.cw_p < 0.05].sort_values("cw_p")
        out.append(f"| {cfg} | {lab} | {', '.join(s.model) or '—'} | {_fmt_p(b.cw_p)} ({b.model}) | "
                   f"{_fmt_p(g.holm.min())} |")
    out += ["", "Une p-value isolée < 0,05 parmi ces tests ne prouve rien ; aucune ne survit à la correction."
            if (cw.holm < 0.05).sum() == 0 else
            "Survivent à Holm : " + ", ".join(f"{r.config} {r.model} {r.horizon}" for r in cw[cw.holm < 0.05].itertuples())
            + ".", ""]
    return out


def mlp_fix_lines(allres: pd.DataFrame) -> list[str]:
    """MLP avant/après le correctif d'arrêt précoce (si la copie d'avant correctif existe)."""
    if not PRE_FIX.exists():
        return []
    old = read_results(PRE_FIX)
    key = ["target", "controls", "horizon"]
    a = old[old.model == "mlp"].set_index(key)
    b = allres[allres.model == "mlp"].set_index(key)
    j = a.join(b, lsuffix="_av", rsuffix="_ap", how="inner").reset_index()
    if j.empty:
        return []
    order = {h: i for i, h in enumerate(HORIZONS)}
    j = j.sort_values(["target", "controls", "horizon"], key=lambda c: c.map(order) if c.name == "horizon" else c,
                      ascending=[True, False, True])
    out = ["## MLP avant / après le correctif d'arrêt précoce", "",
           "| cible | contrôles | horizon | RMSE/RW avant | DM p avant | RMSE/RW après | DM p après | MCS après |",
           "|---|---|---|---|---|---|---|---|"]
    for r in j.itertuples():
        out.append(f"| {r.target} | {'oui' if r.controls else 'non'} | {r.horizon} | {r.rmse_ratio_rw_av:.3f} | "
                   f"{_fmt_p(r.dm_pvalue_av)} | {r.rmse_ratio_rw_ap:.3f} | {_fmt_p(r.dm_pvalue_ap)} | "
                   f"{'oui' if r.in_mcs_ap else 'non'} |")
    return out + [""]


def cmd_summary() -> int:
    path = OUT_DIR / "results_v2.csv"
    if not path.exists():
        raise SystemExit("reports/ml/results_v2.csv absent : lancer `run` d'abord")
    allres = read_results(path)
    res = allres[allres.controls].copy()
    order = {h: i for i, h in enumerate(HORIZONS)}
    lines = ["# Synthèse L10 — ML v2 (point mort DE 10y)", ""]
    lines += [f"Hold-out {res.test_start.min()} → {res.test_end.max()} (inchangé v1), walk-forward mensuel à fenêtre "
              "croissante, réglage TimeSeriesSplit (5 plis, gap = h) avant le hold-out. `--market-lag 1` : toute série "
              "de marché relevée, ou supposée relevée, après la Bundesbank décalée d'un jour. 17 modèles (RW, AR, ridge, lasso, LightGBM "
              "v1, elastic net, random forest, extra trees, LightGBM réglé, SVR, MLP, MS-AR 2 régimes, ECM Brent, ECM "
              "Brent+TTF, VECM, moyenne, stacking méta-ridge sur prévisions hors échantillon). DM vs RW (HAC h−1, "
              "HLN), MCS de Hansen (α = 10 %, perte quadratique, bootstrap par blocs de max(h, 5) jours / 4 semaines). "
              "Features de marché et contrôles winsorisés 1 %/99 % aux quantiles du train de chaque pli. Contrôles "
              "du panel v2 en features (`vix_l1`, `lp_eurusd_ny_l1`, `de_nom10y`, `de_nom5y` ; les `us_*_l1` et "
              "`lp_wti_l1` doublonnent des features v1 déjà décalées). Protocole complet (grilles v2, réestimation "
              "mensuelle de tous les modèles).", "",
              "Correctifs de l'audit (ml-fix, 2026-12-01). **MLP** : l'arrêt précoce de sklearn validait sur un "
              "tirage mélangé, inopérant avec des cibles qui se chevauchent (audit P2). Il valide désormais sur les "
              "derniers 15 % du train de chaque pli, après un trou de h observations (la cible du dernier point "
              "d'apprentissage est réalisée avant la première date de validation). Règle d'arrêt inchangée : 20 "
              "époques sans gain de R² de validation > 1e−4, poids de la meilleure époque. Cette option a été "
              "préférée à `early_stopping=False` avec `max_iter` réglé en CV : elle n'ajoute aucune dimension de "
              "réglage, garde la grille v2 telle quelle et ne coûte qu'un ajustement par pli. Le hold-out n'entre "
              "dans aucun choix. **MS-AR** : graine fixe pour la recherche des valeurs initiales (`rng = SEED`), "
              "deux runs donnent les mêmes prévisions (et donc les mêmes `avg` et `stack`).", ""]
    preds_ctl = {}
    for target, gt in sorted(res.groupby("target"), key=lambda kv: (kv[0] != DEFAULT_TARGET, kv[0])):
        lines += [f"## Cible `{target}`", "", f"{gt.panel.iloc[0]}.", "",
                  "| horizon | RMSE RW (bp) | meilleur modèle | RMSE/RW | DM p | ECM RMSE/RW | modèles dans le MCS |",
                  "|---|---|---|---|---|---|---|"]
        for lab, g in sorted(gt.groupby("horizon"), key=lambda kv: order.get(kv[0], 9)):
            nb = g[g.model != "rw"].sort_values("rmse_ratio_rw").iloc[0]
            ecm = g[g.model == "ecm"].iloc[0]
            inc = g[g.in_mcs].sort_values("rmse_ratio_rw").model.tolist()
            mcs_txt = f"{len(inc)}/{len(g)} : " + ", ".join(inc) if len(inc) < len(g) else f"tous ({len(g)})"
            lines.append(f"| {lab} | {g[g.model == 'rw'].rmse.iloc[0]:.2f} | {nb.model} | {nb.rmse_ratio_rw:.3f} | "
                         f"{_fmt_p(nb.dm_pvalue)} | {ecm.rmse_ratio_rw:.3f} (p {_fmt_p(ecm.dm_pvalue)}) | {mcs_txt} |")
        win = gt[(gt.model != "rw") & (gt.dm_stat < 0) & (gt.dm_pvalue < 0.05)]
        lose = gt[(gt.model != "rw") & (gt.dm_stat > 0) & (gt.dm_pvalue < 0.05)]
        lines.append("")
        if win.empty:
            lines.append("**Aucun modèle ne bat la marche aléatoire** (aucun DM < 0 avec p < 0,05).")
        else:
            lines.append("Battent la RW (DM < 0, p < 0,05) : " + ", ".join(
                f"{r.model} {r.horizon} ({r.rmse_ratio_rw:.3f}, p={_fmt_p(r.dm_pvalue)})" for r in win.itertuples()) +
                f" — sur {len(gt[gt.model != 'rw'])} tests sans correction multiple.")
        if not lose.empty:
            lines.append("Significativement pires que la RW : " + ", ".join(
                f"{r.model} {r.horizon}" for r in lose.itertuples()) + ".")
        rw_out = gt[(gt.model == "rw") & ~gt.in_mcs]
        lines.append("La RW est dans le MCS à tous les horizons." if rw_out.empty else
                     "La RW est exclue du MCS à : " + ", ".join(rw_out.horizon) + ".")
        lines.append("")
        pr = load_predictions(target)
        if pr is not None:
            preds_ctl[target] = pr
            lines += half_lines(target, half_metrics(pr))
    lines += multiplicity_lines(allres)
    lines += mlp_fix_lines(allres)
    lines += comparison_lines(allres)
    ecms = sorted(WORK_DIR.glob("ecm_summary_v2_*.json"))
    if ecms:
        lines += ["## ECM", ""]
        for p in ecms:
            d = json.loads(p.read_text())
            tg = p.stem.replace("ecm_summary_v2_", "")
            a1 = d.get("1|ecm", {})
            lines.append(f"- `{tg}` : α (h=1) {a1.get('alpha', np.nan):+.4f}/jour, demi-vie ≈ "
                         f"{a1.get('hl', np.nan):.0f} jours ouvrés ; RMSE/RW à 5 j {d.get('5|ecm', {}).get('ratio', np.nan):.3f}, "
                         f"à 21 j {d.get('21|ecm', {}).get('ratio', np.nan):.3f}, hebdo {d.get('1w|ecm', {}).get('ratio', np.nan):.3f}.")
        bb = []
        for t in sorted(res.target.unique()):
            f = OUT_DIR / f"ecm_params_v2_{t}.csv"
            if f.exists():
                e = pd.read_csv(f)
                e = e[e.model == "ecm"]
                bb.append(f"`{t}` {e.b_brent.min():.2f}–{e.b_brent.max():.2f} sur les {len(e)} réestimations des 4 horizons")
        lines.append("Lecture : la relation de long terme existe (b ≈ 1,5 bp de point mort par +1 % de Brent, "
                     "sur le pool) mais elle se corrige trop lentement (demi-vie de plusieurs mois) pour peser à "
                     "≤ 21 jours. Hors échantillon, b reste stable (b Brent de l'ECM : " + "; ".join(bb) + ") : la "
                     "perte de l'ECM face à la RW ne vient pas d'une instabilité de la relation de long terme, "
                     "le terme de correction n'apporte simplement pas d'information exploitable à ces horizons.")
        lines.append("")
    fails = {t: json.loads((OUT_DIR / f"hyperparams_v2_{t}.json").read_text())["fails"]
             for t in res.target.unique() if (OUT_DIR / f"hyperparams_v2_{t}.json").exists()}
    ms = "; ".join(msar_fail_text(t, f) for t, f in fails.items())
    lines += ["## Limites",
              "- Un seul hold-out de 2 ans, ~480-500 points journaliers chevauchants à h=21 (~23 blocs indépendants) "
              "et ~100 semaines : faible puissance, MCS large.",
              f"- Échecs de convergence MS-AR (prévision RW ces mois-là) : {ms}.",
              "- Stacking : méta-ridge à poids positifs, entraîné sur les prévisions hors échantillon des plis de "
              "réglage puis des blocs du hold-out déjà réalisés.",
              "- Détails : `reports/ml/importance_v2.md`, `reports/ml/results_v2.csv`, `data/work/ml/tuning_v2_*.csv`."]
    out = OUT_DIR / "summary_v2.md"
    out.write_text("\n".join(lines) + "\n")
    print("\n".join(lines))
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m src.ml_v2")
    ap.add_argument("cmd", choices=["run", "explain", "summary"])
    ap.add_argument("--target", default=DEFAULT_TARGET)
    ap.add_argument("--market-lag", type=int, default=DEFAULT_MARKET_LAG)
    ap.add_argument("--horizons", default=",".join(HORIZONS))
    ap.add_argument("--no-controls", action="store_true", help="sans les contrôles du panel v2 (comparaison)")
    a = ap.parse_args(argv)
    if a.cmd == "run":
        return cmd_run(a.target, a.market_lag, tuple(a.horizons.split(",")), controls=not a.no_controls)
    if a.cmd == "explain":
        return cmd_explain(a.target, a.market_lag)
    return cmd_summary()


if __name__ == "__main__":
    sys.exit(main())
