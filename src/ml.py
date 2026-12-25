"""L6 — prévision ML de Δ(point mort) à 1, 5 et 21 jours ouvrés TARGET.

y(t, h) = cible(t+h) − cible(t), en bp. Features datées t uniquement (transformations
causales du panel L4 : différences retardées, moyennes mobiles passées, filtre récursif).
Hold-out = 2 dernières années, jamais vu pendant le choix des hyperparamètres
(TimeSeriesSplit, gap = h, sur la partie antérieure). Walk-forward à fenêtre croissante,
réestimation mensuelle, sur le hold-out.

Commandes :
    uv run python -m src.ml features [--target be_10y]
    uv run python -m src.ml run      [--target be_10y] [--market-lag 0]
    uv run python -m src.ml explain  [--target be_10y]
    uv run python -m src.ml summary

Cible : nom d'une colonne de niveau (en %) du panel (`be_10y`, `be_5y`) ou, plus tard,
`data/raw/swap/<target>.csv` (colonnes `date, value`, en %), aligné sur le calendrier
du panel sans forward-fill.
"""
from __future__ import annotations

import argparse
import itertools
import json
import re
import sys
import warnings
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pandas as pd
from scipy import stats as sst
from scipy.signal import lfilter
from sklearn.base import BaseEstimator, TransformerMixin
from sklearn.linear_model import Lasso, LinearRegression, Ridge
from sklearn.model_selection import TimeSeriesSplit
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import StandardScaler

from src.panel import target_days

try:  # LightGBM (libomp requis sur macOS) ; repli sklearn sinon
    from lightgbm import LGBMRegressor

    GBM_BACKEND = "lightgbm"
except Exception as exc:  # pragma: no cover - dépend de l'environnement
    from sklearn.ensemble import HistGradientBoostingRegressor

    GBM_BACKEND = f"sklearn-hgb (lightgbm indisponible : {exc})"

ROOT = Path(__file__).resolve().parents[1]
PANEL_PATH = ROOT / "data/processed/panel.parquet"
SWAP_DIR = ROOT / "data/raw/swap"
OUT_DIR = ROOT / "reports/ml"
WORK_DIR = ROOT / "data/work/ml"

DEFAULT_TARGET = "be_10y"
HORIZONS = (1, 5, 21)
HOLDOUT_YEARS = 2
N_CV_SPLITS = 5
N_LAGS = 10                # Δcible retardés l0..l9
LEVEL_FFILL = 5            # forward-fill (causal) du niveau de la cible pour les features
SURPRISE_HALFLIFE = 5      # jours ouvrés
MIN_COVERAGE = 0.90        # 1re date où ≥ 90 % des features sont non nulles
WINSOR_Q = 0.01            # winsorisation 1 %/99 % des features de marché, quantiles du fold
WINSOR_PREFIX = ("mkt_",)
FORBIDDEN = "flash"        # aucune colonne contenant ce mot n'entre dans X (look-ahead)
COMMODITIES = ("brent", "brent_fut", "wti", "ttf", "wheat", "copper", "gold", "eurusd")
US_RATES = ("us_be10y", "us_be5y")
MODELS = ("rw", "ar", "ridge", "lasso", "lgbm")
SEED = 0


# ---------------------------------------------------------------------------
# Cible
# ---------------------------------------------------------------------------
def load_panel() -> pd.DataFrame:
    return pd.read_parquet(PANEL_PATH)


def target_level(panel: pd.DataFrame, target: str) -> pd.Series:
    """Niveau de la cible (en %) sur le calendrier du panel, sans forward-fill."""
    if target in panel.columns:
        return panel[target].astype(float)
    csv = SWAP_DIR / f"{target}.csv"
    if csv.exists():
        df = pd.read_csv(csv, parse_dates=["date"])
        s = df.set_index("date")["value"].astype(float).sort_index()
        s.index = s.index.as_unit("ns")
        return s.reindex(panel.index)
    raise SystemExit(f"cible inconnue : {target!r} (ni colonne du panel, ni {csv})")


def make_target(level: pd.Series, h: int) -> pd.Series:
    """y(t, h) = level(t+h) − level(t) en bp ; t+h = h-ième jour ouvré TARGET suivant.

    Indexation positionnelle explicite (pas de décalage négatif sur une feature)."""
    v = level.to_numpy(dtype=float)
    out = np.full(len(v), np.nan)
    if h < len(v):
        out[: len(v) - h] = (v[h:] - v[: len(v) - h]) * 100.0
    return pd.Series(out, index=level.index, name=f"y_h{h}")


def _tenor_aux(target: str) -> tuple[str | None, str | None]:
    m = re.fullmatch(r"be_(\d+y)", target)
    if not m:
        return None, None
    return f"be_ecb_{m.group(1)}", f"be_gap_{m.group(1)}"


# ---------------------------------------------------------------------------
# Calendrier des flashs HICP EA (règle seule, aucune valeur)
# ---------------------------------------------------------------------------
def _hicp_ea_first_release_dates(start: pd.Timestamp, end: pd.Timestamp) -> pd.DatetimeIndex:
    """Règle du calendrier Eurostat utilisée par data-macro (`rule_flash_ea`) :
    dernier jour ouvré TARGET du mois m ; m = décembre → 4e jour ouvré TARGET de janvier."""
    cal = target_days(start - pd.DateOffset(months=2), end + pd.DateOffset(months=3))
    out = []
    for per in pd.period_range(start - pd.DateOffset(months=1), end + pd.DateOffset(months=1), freq="M"):
        if per.month == 12:
            jan = cal[(cal.year == per.year + 1) & (cal.month == 1)]
            out.append(jan[3])
        else:
            mo = cal[(cal.year == per.year) & (cal.month == per.month)]
            out.append(mo[-1])
    return pd.DatetimeIndex(sorted(set(out))).as_unit("ns")


def bdays_to_next_hicp_ea_release(index: pd.DatetimeIndex) -> pd.Series:
    """Jours ouvrés TARGET jusqu'à la prochaine 1re publication (flash) du HICP EA, 0 le jour même.

    Fonction de la date seule (calendrier annoncé à l'avance) : aucune donnée publiée."""
    start, end = index.min(), index.max()
    rel = _hicp_ea_first_release_dates(start, end)
    cal = target_days(start - pd.DateOffset(months=2), end + pd.DateOffset(months=3))
    pos_d = cal.searchsorted(index.as_unit("ns"), side="left")
    nxt = rel[rel.searchsorted(index.as_unit("ns"), side="left")]
    pos_r = cal.searchsorted(nxt, side="left")
    return pd.Series((pos_r - pos_d).astype(float), index=index)


# ---------------------------------------------------------------------------
# Features
# ---------------------------------------------------------------------------
@dataclass
class FeatureSpec:
    name: str
    formula: str
    lag: str


def _build(panel: pd.DataFrame, target: str, market_lag: int = 0) -> tuple[pd.DataFrame, list[FeatureSpec]]:
    idx = panel.index
    F: dict[str, pd.Series] = {}
    specs: list[FeatureSpec] = []

    def add(name: str, s, formula: str, lag: str) -> None:
        F[name] = pd.Series(np.asarray(s, dtype=float), index=idx)
        specs.append(FeatureSpec(name, formula, lag))

    raw = target_level(panel, target)
    lvl = raw.ffill(limit=LEVEL_FFILL)  # causal : dernière valeur ≤ t, au plus 5 j
    d = lvl.diff() * 100.0
    T = "L(t)"  # niveau de la cible, ffill ≤ 5 j
    for k in range(N_LAGS):
        add(f"tgt_dbe_l{k}", d.shift(k), f"(L(t−{k}) − L(t−{k + 1}))·100, L = {target} ffill ≤ {LEVEL_FFILL} j",
            f"t−{k}")
    for w in (5, 21):
        add(f"tgt_chg_{w}d", (lvl - lvl.shift(w)) * 100.0, f"({T} − L(t−{w}))·100", f"t, t−{w}")
    for w in (20, 60, 250):
        ma = lvl.rolling(w, min_periods=int(0.8 * w)).mean()
        add(f"tgt_dev_ma{w}", (lvl - ma) * 100.0, f"({T} − moyenne(L(t−{w - 1}..t)))·100", f"t−{w - 1}..t")
    ecb, gap = _tenor_aux(target)
    if ecb in panel.columns:
        spread = ((panel[target] - panel[ecb]) * 100.0).ffill(limit=LEVEL_FFILL)
        add("tgt_ecb_spread_l1", spread.shift(1),
            f"({target} − {ecb})(t−1)·100 : courbe BCE publiée le lendemain → retard d'1 j", "t−1")
    if gap in panel.columns:
        add("tgt_bracket_gap", panel[gap].ffill(limit=LEVEL_FFILL), f"{gap}(t) : écart (ans) des titres encadrants", "t")

    ml = market_lag
    for c in COMMODITIES:
        lp = panel[f"lp_{c}"].shift(ml)
        tag = f"t−{ml}" if ml else "t"
        add(f"mkt_{c}_r1", (lp - lp.shift(1)) * 100.0, f"(lp_{c}(t) − lp_{c}(t−1))·100", tag)
        add(f"mkt_{c}_r5", (lp - lp.shift(5)) * 100.0, f"(lp_{c}(t) − lp_{c}(t−5))·100", tag)
        add(f"mkt_{c}_r21", (lp - lp.shift(21)) * 100.0, f"(lp_{c}(t) − lp_{c}(t−21))·100", tag)
        ma = lp.rolling(20, min_periods=16).mean()
        add(f"mkt_{c}_dev_ma20", (lp - ma) * 100.0, f"(lp_{c}(t) − moyenne(lp_{c}(t−19..t)))·100", tag)
    for c in US_RATES:
        x = panel[c].shift(ml)
        tag = f"t−{ml}" if ml else "t"
        for w in (1, 5, 21):
            add(f"us_{c[3:]}_d{w}", (x - x.shift(w)) * 100.0, f"({c}(t) − {c}(t−{w}))·100 (bp)", tag)

    lam = 0.5 ** (1.0 / SURPRISE_HALFLIFE)
    for col in sorted(c for c in panel.columns if c.startswith("surp_z_") and FORBIDDEN not in c):
        z = panel[col].fillna(0.0).to_numpy(dtype=float)
        s = lfilter([1.0], [1.0, -lam], z)
        add(f"surp_{col[len('surp_z_'):]}_ewm", s,
            f"S(t) = {col}(t) + {lam:.4f}·S(t−1) (demi-vie {SURPRISE_HALFLIFE} j)", "≤ t (récursif)")

    for m in range(1, 13):
        add(f"cal_month_{m:02d}", (idx.month == m).astype(float), f"1 si mois(t) = {m}", "date t")
    add("cal_bdays_to_hicp_ea_first_release", bdays_to_next_hicp_ea_release(idx),
        "jours ouvrés TARGET jusqu'au prochain flash HICP EA (règle de calendrier, aucune valeur)", "date t")

    X = pd.DataFrame(F, index=idx)
    return X, specs


def build_features(panel: pd.DataFrame, target: str = DEFAULT_TARGET, market_lag: int = 0) -> pd.DataFrame:
    X, _ = _build(panel, target, market_lag)
    bad = [c for c in X.columns if FORBIDDEN in c]
    if bad:
        raise ValueError(f"features interdites (look-ahead flash) : {bad}")
    return X


def feature_specs(panel: pd.DataFrame, target: str = DEFAULT_TARGET, market_lag: int = 0) -> list[FeatureSpec]:
    return _build(panel, target, market_lag)[1]


def coverage_start(X: pd.DataFrame, min_cov: float = MIN_COVERAGE) -> pd.Timestamp:
    ok = X.notna().mean(axis=1) >= min_cov
    if not ok.any():
        raise SystemExit("aucune date avec ≥ 90 % de features non nulles")
    return ok.idxmax()


# ---------------------------------------------------------------------------
# Données par horizon et découpages
# ---------------------------------------------------------------------------
@dataclass
class HorizonData:
    h: int
    X: pd.DataFrame          # lignes utilisables (y non NaN, date ≥ début de couverture)
    y: pd.Series
    pos: np.ndarray          # position de chaque ligne dans le calendrier TARGET du panel
    calendar: pd.DatetimeIndex
    holdout_start: pd.Timestamp


def holdout_start_date(level: pd.Series) -> pd.Timestamp:
    last = level.dropna().index.max()
    cut = last - pd.DateOffset(years=HOLDOUT_YEARS)
    return level.index[level.index > cut][0]


def prepare(panel: pd.DataFrame, target: str, h: int, market_lag: int = 0) -> HorizonData:
    X = build_features(panel, target, market_lag)
    level = target_level(panel, target)
    y = make_target(level, h)
    start = coverage_start(X.loc[level.notna()])
    keep = (X.index >= start) & y.notna().to_numpy()
    pos = np.flatnonzero(keep)
    return HorizonData(h, X.loc[keep], y.loc[keep], pos, panel.index, holdout_start_date(level))


def tuning_rows(hd: HorizonData) -> np.ndarray:
    """Lignes du pool de tuning : t + h < 1re date du hold-out (cible connue avant le hold-out)."""
    p_hold = hd.calendar.searchsorted(hd.holdout_start)
    return np.flatnonzero(hd.pos < p_hold - hd.h)


def tuning_splits(hd: HorizonData) -> list[tuple[np.ndarray, np.ndarray]]:
    """TimeSeriesSplit(gap = h) sur le pool ; indices de lignes de hd."""
    rows = tuning_rows(hd)
    tss = TimeSeriesSplit(n_splits=N_CV_SPLITS, gap=hd.h)
    return [(rows[a], rows[b]) for a, b in tss.split(rows)]


def walk_forward_splits(hd: HorizonData) -> list[tuple[np.ndarray, np.ndarray]]:
    """Blocs mensuels du hold-out ; train = toutes les lignes avec pos ≤ pos(1re date du bloc) − h − 1."""
    dates = hd.X.index
    test_rows = np.flatnonzero(dates >= hd.holdout_start)
    months = dates[test_rows].to_period("M")
    out = []
    for m in months.unique():
        blk = test_rows[months == m]
        p0 = hd.pos[blk[0]]
        train = np.flatnonzero(hd.pos < p0 - hd.h)
        out.append((train, blk))
    return out


# ---------------------------------------------------------------------------
# Modèles
# ---------------------------------------------------------------------------
class Prep(BaseEstimator, TransformerMixin):
    """Winsorisation (quantiles du fold) des features de marché, puis imputation médiane du fold."""

    def __init__(self, cols=None, winsor_q: float = WINSOR_Q, impute: bool = True):
        self.cols = cols
        self.winsor_q = winsor_q
        self.impute = impute

    def fit(self, X, y=None):
        X = self._select(X)
        self.columns_ = list(X.columns)
        self.wcols_ = [c for c in X.columns if c.startswith(WINSOR_PREFIX)]
        self.lo_ = X[self.wcols_].quantile(self.winsor_q)
        self.hi_ = X[self.wcols_].quantile(1 - self.winsor_q)
        self.med_ = self._clip(X).median().fillna(0.0)
        return self

    def _select(self, X):
        X = pd.DataFrame(X)
        return X[list(self.cols)] if self.cols is not None else X

    def _clip(self, X):
        X = X.copy()
        if self.wcols_:
            X[self.wcols_] = X[self.wcols_].clip(self.lo_, self.hi_, axis=1)
        return X

    def transform(self, X):
        X = self._clip(self._select(X)[self.columns_])
        return X.fillna(self.med_) if self.impute else X


def make_model(name: str, params: dict, y_scale: float = 1.0):
    if name == "ar":
        cols = [f"tgt_dbe_l{k}" for k in range(params["p"])]
        return Pipeline([("prep", Prep(cols=cols)), ("lr", LinearRegression())])
    if name == "ridge":
        return Pipeline([("prep", Prep()), ("sc", StandardScaler()), ("m", Ridge(alpha=params["alpha"]))])
    if name == "lasso":
        return Pipeline([("prep", Prep()), ("sc", StandardScaler()),
                         ("m", Lasso(alpha=params["c"] * y_scale, max_iter=50_000))])
    if name == "lgbm":
        if GBM_BACKEND == "lightgbm":
            m = LGBMRegressor(objective="l2", subsample=0.8, subsample_freq=1, colsample_bytree=0.8,
                              reg_lambda=1.0, random_state=SEED, n_jobs=4, verbose=-1, **params)
        else:  # pragma: no cover
            m = HistGradientBoostingRegressor(max_iter=params["n_estimators"], learning_rate=params["learning_rate"],
                                              max_leaf_nodes=params["num_leaves"],
                                              min_samples_leaf=params["min_child_samples"], random_state=SEED)
        return Pipeline([("prep", Prep(impute=False)), ("m", m)])
    raise ValueError(name)


GRIDS: dict[str, list[dict]] = {
    "ar": [{"p": p} for p in (1, 2, 3, 5, 10)],
    "ridge": [{"alpha": float(a)} for a in np.logspace(0, 5, 11)],
    "lasso": [{"c": float(c)} for c in np.logspace(-3, 0, 10)],  # alpha = c · σ(y_train)
    "lgbm": [dict(zip(("num_leaves", "n_estimators", "learning_rate", "min_child_samples"), v))
             for v in itertools.product((7, 15), (100, 300), (0.02,), (50, 200))],
}


def fit_predict(name: str, params: dict, Xtr, ytr, Xte) -> np.ndarray:
    if name == "rw":
        return np.zeros(len(Xte))
    model = make_model(name, params, y_scale=float(np.std(ytr)))
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        model.fit(Xtr, ytr)
        return model.predict(Xte)


def tune(hd: HorizonData) -> tuple[dict[str, dict], pd.DataFrame]:
    """Choix des hyperparamètres par MSE moyenne en CV (TimeSeriesSplit, gap = h) avant le hold-out."""
    splits = tuning_splits(hd)
    rows, best = [], {}
    for name, grid in GRIDS.items():
        scores = []
        for params in grid:
            mse = [np.mean((hd.y.iloc[te].to_numpy() - fit_predict(name, params, hd.X.iloc[tr], hd.y.iloc[tr],
                                                                     hd.X.iloc[te])) ** 2) for tr, te in splits]
            scores.append(float(np.mean(mse)))
            rows.append({"horizon": hd.h, "model": name, "params": json.dumps(params), "cv_mse": scores[-1]})
        best[name] = grid[int(np.argmin(scores))]
    rw = float(np.mean([np.mean(hd.y.iloc[te].to_numpy() ** 2) for _, te in splits]))
    rows.append({"horizon": hd.h, "model": "rw", "params": "{}", "cv_mse": rw})
    best["rw"] = {}
    return best, pd.DataFrame(rows)


def walk_forward(hd: HorizonData, params: dict[str, dict]) -> pd.DataFrame:
    preds = []
    for tr, te in walk_forward_splits(hd):
        Xtr, ytr, Xte = hd.X.iloc[tr], hd.y.iloc[tr], hd.X.iloc[te]
        block = pd.DataFrame({"date": hd.X.index[te], "y_true": hd.y.iloc[te].to_numpy(),
                              "train_end": hd.X.index[tr[-1]]})
        for name in MODELS:
            b = block.copy()
            b["model"] = name
            b["y_pred"] = fit_predict(name, params[name], Xtr, ytr, Xte)
            preds.append(b)
    out = pd.concat(preds, ignore_index=True)
    out["horizon"] = hd.h
    return out


# ---------------------------------------------------------------------------
# Métriques
# ---------------------------------------------------------------------------
def nw_variance(x: np.ndarray, lags: int) -> float:
    """Variance de long terme Newey-West (noyau de Bartlett)."""
    x = x - x.mean()
    n = len(x)
    v = x @ x / n
    for k in range(1, lags + 1):
        v += 2 * (1 - k / (lags + 1)) * (x[k:] @ x[:-k]) / n
    return float(v)


def diebold_mariano(e_model: np.ndarray, e_bench: np.ndarray, h: int) -> tuple[float, float]:
    """DM sur perte quadratique, d = e_model² − e_bench² (stat < 0 : le modèle bat le benchmark).

    Variance HAC Bartlett à h−1 retards (cibles chevauchantes), correction de petit
    échantillon Harvey-Leybourne-Newbold, p-value bilatérale t(n−1)."""
    d = e_model ** 2 - e_bench ** 2
    n = len(d)
    if n < 10 or np.allclose(d, 0):
        return np.nan, np.nan
    v = nw_variance(d, h - 1)
    if v <= 0:
        return np.nan, np.nan
    stat = d.mean() / np.sqrt(v / n)
    stat *= np.sqrt((n + 1 - 2 * h + h * (h - 1) / n) / n)
    return float(stat), float(2 * sst.t.sf(abs(stat), df=n - 1))


def metrics(pred: pd.DataFrame) -> pd.DataFrame:
    rows = []
    for (h, name), g in pred.groupby(["horizon", "model"], sort=False):
        rw = pred[(pred.horizon == h) & (pred.model == "rw")].set_index("date").loc[g.date]
        e = (g.y_true - g.y_pred).to_numpy()
        e_rw = (rw.y_true - rw.y_pred).to_numpy()
        nz = g.y_true.to_numpy() != 0
        hit = np.nan if name == "rw" else float(np.mean(np.sign(g.y_pred.to_numpy()[nz]) == np.sign(g.y_true.to_numpy()[nz])))
        dm, p = (np.nan, np.nan) if name == "rw" else diebold_mariano(e, e_rw, int(h))
        rows.append({"model": name, "horizon": int(h), "rmse": float(np.sqrt(np.mean(e ** 2))),
                     "mae": float(np.mean(np.abs(e))), "hit_rate": hit, "dm_stat": dm, "dm_pvalue": p,
                     "n_test": len(g), "r2_oos_vs_rw": float(1 - np.sum(e ** 2) / np.sum(e_rw ** 2)),
                     "test_start": g.date.min().date().isoformat(), "test_end": g.date.max().date().isoformat()})
    return pd.DataFrame(rows)


# ---------------------------------------------------------------------------
# Sorties
# ---------------------------------------------------------------------------
def suffix(target: str, market_lag: int = 0) -> str:
    s = "" if target == DEFAULT_TARGET else f"_{target}"
    return s + (f"_mlag{market_lag}" if market_lag else "")


def _md_table(df: pd.DataFrame, floatfmt: str = "{:.3f}") -> str:
    cols = list(df.columns)
    lines = ["| " + " | ".join(cols) + " |", "|" + "---|" * len(cols)]
    for _, r in df.iterrows():
        cells = []
        for c in cols:
            v = r[c]
            if isinstance(v, (float, np.floating)):
                cells.append("" if np.isnan(v) else floatfmt.format(v))
            else:
                cells.append(str(v))
        lines.append("| " + " | ".join(cells) + " |")
    return "\n".join(lines)


def cmd_features(target: str, market_lag: int) -> int:
    panel = load_panel()
    X, specs = _build(panel, target, market_lag)
    level = target_level(panel, target)
    start = coverage_start(X.loc[level.notna()])
    src_txt = Path(__file__).read_text()
    neg_shift = re.findall(r"shift\(\s*-", src_txt)
    flash = [c for c in X.columns if FORBIDDEN in c]
    Xs = X.loc[X.index >= start]
    lines = [
        f"# Features ML — cible `{target}`" + (f" (market_lag={market_lag})" if market_lag else ""),
        "",
        f"- {len(specs)} features, toutes datées ≤ t (certaines sont connues après le prix be(t) : `docs/assumptions.md`). Panel {X.index.min().date()} → {X.index.max().date()}.",
        f"- Cible : y(t, h) = ({target}(t+h) − {target}(t))·100 bp, h ∈ {list(HORIZONS)} jours ouvrés TARGET "
        "(indexation positionnelle, NaN si l'un des deux niveaux manque).",
        f"- Début d'échantillon : {start.date()} = 1re date où ≥ {MIN_COVERAGE:.0%} des features sont non nulles "
        "(les NaN restants sont imputés par la médiane du fold pour AR/ridge/lasso ; LightGBM les gère nativement).",
        f"- Contrôle statique : `shift(−k)` (k > 0) dans `src/ml.py` : {len(neg_shift)} occurrence(s). "
        f"Colonnes contenant `{FORBIDDEN}` dans X : {len(flash)}.",
        f"- Indicateurs `*_flash` exclus (look-ahead : `actual` = valeur finale). Surprises retenues : "
        f"{', '.join(s.name[5:-4] for s in specs if s.name.startswith('surp_'))}.",
        f"- Winsorisation {WINSOR_Q:.0%}/{1 - WINSOR_Q:.0%} des features `mkt_*` (dont TTF) avec les quantiles "
        "du train de chaque fold (transformateur `Prep` dans le pipeline), jamais sur l'échantillon complet.",
        "- Heures de relevé : les points morts US sont relevés après la Bundesbank, les futures Yahoo sont supposés l'être ; "
        "leur valeur de t peut donc être postérieure à be(t). Contrôle de robustesse : `run --market-lag 1` décale toutes les "
        "features `mkt_*`/`us_*` d'un jour de plus.",
        "- `tgt_ecb_spread_l1` : la courbe BCE du jour t est publiée le lendemain → retard d'un jour.",
        "- `cal_bdays_to_hicp_ea_first_release` = jours jusqu'au prochain flash HICP EA, calculé par la seule règle "
        "de calendrier (dernier jour ouvré TARGET du mois, décembre → 4e jour ouvré de janvier) : aucune valeur "
        "de flash, d'où un nom sans `flash`.",
        "",
        "| feature | formule | décalage | % NaN (≥ début) |",
        "|---|---|---|---|",
    ]
    for s in specs:
        lines.append(f"| `{s.name}` | {s.formula} | {s.lag} | {Xs[s.name].isna().mean():.1%} |")
    WORK_DIR.mkdir(parents=True, exist_ok=True)
    path = WORK_DIR / f"features{suffix(target, market_lag)}.md"
    path.write_text("\n".join(lines) + "\n")
    print(f"{len(specs)} features ; début {start.date()} ; shift(−k) : {len(neg_shift)} ; colonnes flash : {len(flash)}")
    print(f"→ {path.relative_to(ROOT)}")
    return 0 if not neg_shift and not flash else 1


def cmd_run(target: str, market_lag: int) -> int:
    panel = load_panel()
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    WORK_DIR.mkdir(parents=True, exist_ok=True)
    preds, cv, hyper = [], [], {}
    for h in HORIZONS:
        hd = prepare(panel, target, h, market_lag)
        best, cvt = tune(hd)
        hyper[str(h)] = best
        cv.append(cvt)
        p = walk_forward(hd, best)
        preds.append(p)
        print(f"h={h:>2} : train {hd.X.index[0].date()} → ; hold-out {hd.holdout_start.date()} → "
              f"{p.date.max().date()} ; n_test={p.date.nunique()} ; best={best}", flush=True)
    pred = pd.concat(preds, ignore_index=True)
    res = metrics(pred)
    res.insert(0, "target", target)
    res["market_lag"] = market_lag
    sfx = suffix(target, market_lag)
    res.to_csv(OUT_DIR / f"results{sfx}.csv", index=False)
    pred.to_parquet(OUT_DIR / f"predictions{sfx}.parquet", index=False)
    (OUT_DIR / f"hyperparams{sfx}.json").write_text(json.dumps(
        {"target": target, "market_lag": market_lag, "gbm_backend": GBM_BACKEND, "params": hyper}, indent=2))
    cvd = pd.concat(cv, ignore_index=True)
    cvd.to_csv(WORK_DIR / f"tuning{sfx}.csv", index=False)
    with pd.option_context("display.width", 200, "display.max_columns", 20):
        print(res[["model", "horizon", "rmse", "mae", "hit_rate", "dm_stat", "dm_pvalue", "n_test", "r2_oos_vs_rw"]]
              .round(4).to_string(index=False))
    print(f"→ reports/ml/results{sfx}.csv")
    return 0


def cmd_explain(target: str, market_lag: int) -> int:
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from sklearn.inspection import permutation_importance

    sfx = suffix(target, market_lag)
    hp_path = OUT_DIR / f"hyperparams{sfx}.json"
    if not hp_path.exists():
        raise SystemExit(f"{hp_path} absent : lancer `run` d'abord")
    hyper = json.loads(hp_path.read_text())["params"]
    panel = load_panel()
    lines = [f"# Interprétation — cible `{target}`" + (f" (market_lag={market_lag})" if market_lag else ""), "",
             "Modèles ajustés sur tout le pool de tuning (t + h < début du hold-out) avec les hyperparamètres retenus. "
             "Coefficients ridge/lasso = coefficients sur features standardisées (bp de Δcible par écart-type). "
             "Importance LightGBM = hausse de MSE (bp²) quand la feature est permutée sur le hold-out "
             "(10 répétitions, modèle jamais réestimé sur le test).", ""]
    coef_all, perm_all = [], []
    for h in HORIZONS:
        hd = prepare(panel, target, h, market_lag)
        tr = tuning_rows(hd)
        te = np.flatnonzero(hd.X.index >= hd.holdout_start)
        Xtr, ytr, Xte, yte = hd.X.iloc[tr], hd.y.iloc[tr], hd.X.iloc[te], hd.y.iloc[te]
        lines.append(f"## h = {h}")
        for name in ("ridge", "lasso"):
            m = make_model(name, hyper[str(h)][name], y_scale=float(np.std(ytr)))
            with warnings.catch_warnings():
                warnings.simplefilter("ignore")
                m.fit(Xtr, ytr)
            coef = pd.Series(m.named_steps["m"].coef_, index=m.named_steps["prep"].columns_)
            coef_all.append(pd.DataFrame({"horizon": h, "model": name, "feature": coef.index, "coef_std": coef.values}))
            top = coef.reindex(coef.abs().sort_values(ascending=False).index).head(12)
            top = top[top != 0]
            lines += ["", f"**{name}** ({hyper[str(h)][name]}, {int((coef != 0).sum())} coefficients non nuls) : " +
                      ", ".join(f"`{k}` {v:+.3f}" for k, v in top.items())]
        g = make_model("lgbm", hyper[str(h)]["lgbm"])
        g.fit(Xtr, ytr)
        pi = permutation_importance(g, Xte, yte, scoring="neg_mean_squared_error", n_repeats=10,
                                    random_state=SEED, n_jobs=1)
        imp = pd.DataFrame({"horizon": h, "feature": Xte.columns, "mse_increase": pi.importances_mean,
                            "std": pi.importances_std}).sort_values("mse_increase", ascending=False)
        perm_all.append(imp)
        base = float(np.mean((yte.to_numpy() - g.predict(Xte)) ** 2))
        lines += ["", f"**LightGBM** permutation (MSE test du modèle fixe = {base:.2f} bp²) : " +
                  ", ".join(f"`{r.feature}` {r.mse_increase:+.3f}" for r in imp.head(12).itertuples()), ""]
    pd.concat(coef_all).to_csv(OUT_DIR / f"importance_coefs{sfx}.csv", index=False)
    pd.concat(perm_all).to_csv(OUT_DIR / f"importance_perm{sfx}.csv", index=False)

    # figure : meilleur modèle (hors RW) à h = 5
    res = pd.read_csv(OUT_DIR / f"results{sfx}.csv")
    r5 = res[(res.horizon == 5) & (res.model != "rw")].sort_values("rmse")
    best = r5.iloc[0]
    pred = pd.read_parquet(OUT_DIR / f"predictions{sfx}.parquet")
    p5 = pred[(pred.horizon == 5) & (pred.model == best.model)].sort_values("date")
    fig, ax = plt.subplots(figsize=(10, 4))
    ax.plot(p5.date, p5.y_true, lw=0.8, color="0.55", label="réalisé Δ5j")
    ax.plot(p5.date, p5.y_pred, lw=1.4, color="#1f5fa8", label=f"prévision {best.model}")
    ax.axhline(0, color="0.3", lw=0.6)
    ax.set_ylabel("bp")
    ax.set_title(f"{target} : Δ à 5 jours ouvrés, hold-out walk-forward — {best.model} "
                 f"(RMSE {best.rmse:.2f} vs RW {res[(res.horizon == 5) & (res.model == 'rw')].rmse.iloc[0]:.2f} bp)")
    ax.legend(frameon=False)
    fig.tight_layout()
    fig_path = OUT_DIR / f"forecast_vs_actual_h5{sfx}.png"
    fig.savefig(fig_path, dpi=130)
    lines += [f"Figure : `{fig_path.relative_to(ROOT)}` (meilleur modèle hors RW à h = 5 : {best.model}).",
              f"Tableaux complets : `reports/ml/importance_coefs{sfx}.csv`, `reports/ml/importance_perm{sfx}.csv`."]
    out = OUT_DIR / f"importance{sfx}.md"
    out.write_text("\n".join(lines) + "\n")
    print(f"→ {out.relative_to(ROOT)} ; {fig_path.relative_to(ROOT)}")
    return 0


def _verdict(res: pd.DataFrame) -> list[str]:
    win = res[(res.model != "rw") & (res.dm_stat < 0) & (res.dm_pvalue < 0.05)]
    lose = res[(res.model != "rw") & (res.dm_stat > 0) & (res.dm_pvalue < 0.05)]
    out = []
    if win.empty:
        out.append("**Aucun modèle ne bat la marche aléatoire** (aucun DM < 0 avec p < 0,05).")
    else:
        out.append("Battent la RW (DM < 0, p < 0,05) : " + ", ".join(
            f"{r.model} h={r.horizon} (RMSE {r.rmse:.2f} vs {r.rmse_rw:.2f} bp, p={r.dm_pvalue:.3f})"
            for r in win.itertuples()) + ".")
    if not lose.empty:
        out.append("Significativement pires que la RW : " + ", ".join(
            f"{r.model} h={r.horizon} (p={r.dm_pvalue:.3f})" for r in lose.itertuples()) + ".")
    return out


def cmd_summary() -> int:
    main = OUT_DIR / "results.csv"
    if not main.exists():
        raise SystemExit("reports/ml/results.csv absent : lancer `run` d'abord")
    res = pd.read_csv(main)
    rw = res[res.model == "rw"].set_index("horizon").rmse
    res["rmse_rw"] = res.horizon.map(rw)
    hp = json.loads((OUT_DIR / "hyperparams.json").read_text())
    lines = [
        f"# Synthèse L6 — prévision de Δ{DEFAULT_TARGET} (point mort DE 10y)",
        "",
        f"Hold-out {res.test_start.min()} → {res.test_end.max()} (2 dernières années, jamais vu pendant le tuning), "
        "walk-forward à fenêtre croissante, réestimation mensuelle, train ≤ 1re date du bloc − h − 1. "
        f"Hyperparamètres choisis par TimeSeriesSplit (5 plis, gap = h) avant le hold-out. GBM : {hp['gbm_backend']}. "
        "DM : perte quadratique vs RW, variance HAC Bartlett h−1 retards, correction HLN.",
        "",
        _md_table(res[["model", "horizon", "rmse", "mae", "hit_rate", "dm_stat", "dm_pvalue", "r2_oos_vs_rw", "n_test"]]),
        "",
        "## Verdict",
        *_verdict(res),
    ]
    best = res[res.model != "rw"].assign(ratio=lambda d: d.rmse / d.rmse_rw).sort_values("ratio").iloc[0]
    lines.append(f"Meilleur ratio RMSE/RW : {best.model} h={best.horizon} "
                 f"({best.rmse:.2f} vs {best.rmse_rw:.2f} bp, DM p={best.dm_pvalue:.3f}, hit rate {best.hit_rate:.2f}).")
    mlag = OUT_DIR / "results_mlag1.csv"
    if mlag.exists():
        r1 = pd.read_csv(mlag).set_index(["model", "horizon"])
        win = res[(res.model != "rw") & (res.dm_stat < 0) & (res.dm_pvalue < 0.05)]
        gone = [f"{r.model} h={r.horizon} (p={r1.loc[(r.model, r.horizon), 'dm_pvalue']:.2f}, "
                f"R² {r1.loc[(r.model, r.horizon), 'r2_oos_vs_rw']:+.3f})"
                for r in win.itertuples() if not (r1.loc[(r.model, r.horizon), "dm_stat"] < 0
                                                   and r1.loc[(r.model, r.horizon), "dm_pvalue"] < 0.05)]
        if gone:
            lines.append(
                "**Lecture** : ce gain est compatible avec un décalage des heures de relevé (`docs/assumptions.md`). "
                "Les features dominantes sont `us_be10y_d1`, "
                "`us_be5y_d1` et `mkt_brent_fut_r1` (voir `importance.md`). Les points morts US (FRED) sont "
                "relevés après la Bundesbank, les futures Yahoo sont supposés l'être : leur mouvement de t peut contenir "
                "une information postérieure à be(t). Le constat n'établit pas la cause, car retarder d'un jour enlève "
                "aussi une éventuelle information réelle. Avec ces features décalées d'un jour, le gain disparaît : " + ", ".join(gone) + ".")
    for path, label in ((OUT_DIR / "results_mlag1.csv", "Robustesse — features de marché décalées d'un jour de plus "
                         "(relevées, ou supposées relevées, après la Bundesbank)"),
                        (OUT_DIR / "results_be_5y.csv", "Exploratoire — point mort DE 5y")):
        if path.exists():
            r = pd.read_csv(path)
            r["rmse_rw"] = r.horizon.map(r[r.model == "rw"].set_index("horizon").rmse)
            lines += ["", f"## {label}", *_verdict(r)]
            short = r[r.model != "rw"].assign(ratio=lambda d: d.rmse / d.rmse_rw)
            lines.append("RMSE/RW par horizon (meilleur modèle) : " + ", ".join(
                f"h={h} {g.sort_values('ratio').iloc[0].model} {g.ratio.min():.3f}" for h, g in short.groupby("horizon")) + ".")
    lines += ["", "## Limites",
              "- Δ journaliers du 10y bruités (interpolation 2033-2046 depuis 2023-04). Pourtant, le retour à la moyenne "
              "(AR, écarts aux moyennes mobiles) n'apporte rien hors échantillon : l'AR ne bat la RW à aucun horizon.",
              "- Un seul hold-out de 2 ans (2024-11 → 2026-11), 15 tests DM sans correction multiple : le lasso à h=5 "
              "(p≈0,05) est fragile.",
              "- Surprises = écart à un AR (pas de consensus) ; flashs exclus (valeurs finales, look-ahead).",
              "- Détails : `reports/ml/importance.md`, `reports/ml/forecast_vs_actual_h5.png`, `data/work/ml/`."]
    out = OUT_DIR / "summary.md"
    out.write_text("\n".join(lines) + "\n")
    print("\n".join(lines))
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m src.ml")
    ap.add_argument("cmd", choices=["features", "run", "explain", "summary"])
    ap.add_argument("--target", default=DEFAULT_TARGET)
    ap.add_argument("--market-lag", type=int, default=0)
    a = ap.parse_args(argv)
    if a.cmd == "features":
        return cmd_features(a.target, a.market_lag)
    if a.cmd == "run":
        return cmd_run(a.target, a.market_lag)
    if a.cmd == "explain":
        return cmd_explain(a.target, a.market_lag)
    return cmd_summary()


if __name__ == "__main__":
    sys.exit(main())
