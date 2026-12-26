"""Analyse statistique (L5) : point mort DE vs commodités et publications macro.

Usage :
    uv run python -m src.stats                 # tout (descriptive → summary)
    uv run python -m src.stats descriptive|cointegration|passthrough|events|summary

Sorties : reports/stats/*.md, *.png, results.json (chiffres clés relus par `summary`).
Décisions appliquées (2026-11-30) : cible = point mort DE 10y (5y exploratoire) ;
tout résultat journalier est doublé en hebdo (W-FRI) ; flashs = erreur de mesure, rapportés à part ;
TTF winsorisé 1/99 % (spécification principale) et comparé aux données brutes.
"""
from __future__ import annotations

import json
import sys
import warnings
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402
import statsmodels.api as sm  # noqa: E402
from scipy import stats as sps  # noqa: E402
from statsmodels.tsa.api import VAR  # noqa: E402
from statsmodels.tsa.stattools import adfuller, coint, kpss  # noqa: E402
from statsmodels.tsa.vector_ar.vecm import coint_johansen  # noqa: E402

from src import panel as P  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "reports/stats"
RESULTS = OUT / "results.json"

TARGET = "10y"
TENORS = ("10y", "5y")
COMM = ["brent", "ttf", "wheat", "copper", "gold", "eurusd"]  # eurusd = contrôle de marché
LABEL = {"brent": "Brent", "ttf": "TTF", "wheat": "Blé", "copper": "Cuivre", "gold": "Or", "eurusd": "EURUSD"}
COLOR = {"brent": "#257de0", "ttf": "#f47230", "wheat": "#00b894", "copper": "#f2a600",
         "gold": "#ee7fac", "eurusd": "#008a17"}
INK, INK2, GRID = "#191919", "#666666", "#e6e6e6"
PERIODS = {
    "avant 2021": (None, "2020-12-31"),
    "2021-2023": ("2021-01-01", "2023-12-31"),
    "après 2023": ("2024-01-01", None),
}
TTF_START = pd.Timestamp("2017-10-23")
MIN_OBS = 500
WINSOR = (0.01, 0.99)

warnings.filterwarnings("ignore", category=FutureWarning)
warnings.filterwarnings("ignore", message=".*InterpolationWarning.*")
# coint_johansen caste des valeurs propres complexes à partie imaginaire nulle (vérifié : max |imag| = 0)
warnings.filterwarnings("ignore", category=np.exceptions.ComplexWarning)


# ---------------------------------------------------------------------------
# Utilitaires
# ---------------------------------------------------------------------------
def md_table(df: pd.DataFrame, floatfmt: str = "{:.3f}") -> str:
    def fmt(v):
        if isinstance(v, (float, np.floating)):
            return "–" if not np.isfinite(v) else floatfmt.format(v)
        return str(v)
    cols = [str(c) for c in df.columns]
    lines = ["| " + " | ".join(cols) + " |", "|" + "---|" * len(cols)]
    for _, row in df.iterrows():
        lines.append("| " + " | ".join(fmt(v) for v in row.values) + " |")
    return "\n".join(lines)


def pfmt(p: float) -> str:
    if not np.isfinite(p):
        return "–"
    return "<0.001" if p < 0.001 else f"{p:.3f}"


def stars(p: float) -> str:
    return "***" if p < 0.01 else "**" if p < 0.05 else "*" if p < 0.1 else ""


def load_panel() -> pd.DataFrame:
    if not P.PANEL_PATH.exists():
        raise SystemExit("panel absent : lancer `uv run python -m src.panel build`")
    return pd.read_parquet(P.PANEL_PATH)


def winsorize(s: pd.Series, q=WINSOR) -> pd.Series:
    lo, hi = s.quantile(q[0]), s.quantile(q[1])
    return s.clip(lo, hi)


def daily_frame(panel: pd.DataFrame, ttf: str = "w") -> pd.DataFrame:
    """Δbe en bp, rendements en % ; TTF winsorisé (`w`) ou brut (`raw`)."""
    d = pd.DataFrame(index=panel.index)
    for t in TENORS:
        d[f"be_{t}"] = panel[f"be_{t}"]
        d[f"dbe_{t}"] = panel[f"dbe_{t}"]
    for c in COMM:
        d[f"lp_{c}"] = panel[f"lp_{c}"]
        r = panel[f"r_{c}"] * 100.0
        if c == "ttf" and ttf == "w":
            r = winsorize(r)
        d[f"r_{c}"] = r
    return d


def weekly_frame(panel: pd.DataFrame, ttf: str = "w") -> pd.DataFrame:
    """Hebdo W-FRI : dernière valeur de la semaine ; Δbe en bp, rendements log en %."""
    lv = panel[[f"be_{t}" for t in TENORS] + [f"lp_{c}" for c in COMM]].resample("W-FRI").last()
    w = pd.DataFrame(index=lv.index)
    for t in TENORS:
        w[f"be_{t}"] = lv[f"be_{t}"]
        w[f"dbe_{t}"] = lv[f"be_{t}"].diff() * 100.0
    for c in COMM:
        w[f"lp_{c}"] = lv[f"lp_{c}"]
        r = lv[f"lp_{c}"].diff() * 100.0
        if c == "ttf" and ttf == "w":
            r = winsorize(r)
        w[f"r_{c}"] = r
    return w


def period_slice(df: pd.DataFrame, name: str) -> pd.DataFrame:
    a, b = PERIODS[name]
    return df.loc[a:b]


def load_results() -> dict:
    return json.loads(RESULTS.read_text()) if RESULTS.exists() else {}


def save_results(key: str, value) -> None:
    res = load_results()
    res[key] = value
    RESULTS.write_text(json.dumps(res, indent=1, default=float, ensure_ascii=False))


def style_ax(ax):
    ax.grid(True, color=GRID, linewidth=0.8)
    ax.set_axisbelow(True)
    for s in ("top", "right"):
        ax.spines[s].set_visible(False)
    for s in ("left", "bottom"):
        ax.spines[s].set_color(INK2)
    ax.tick_params(colors=INK2, labelsize=8)


# ---------------------------------------------------------------------------
# 3. Descriptif et stationnarité
# ---------------------------------------------------------------------------
def unit_root(s: pd.Series) -> dict:
    s = s.dropna()
    if len(s) < MIN_OBS:
        return {"n": len(s), "adf": np.nan, "adf_p": np.nan, "kpss": np.nan, "kpss_p": np.nan}
    adf = adfuller(s.values, autolag="AIC")
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        kp = kpss(s.values, regression="c", nlags="auto")
    return {"n": len(s), "adf": adf[0], "adf_p": adf[1], "kpss": kp[0], "kpss_p": kp[1]}


def cmd_descriptive(panel: pd.DataFrame) -> None:
    d, w = daily_frame(panel), weekly_frame(panel)
    rows = []
    for name, s in [(f"be_{t}", d[f"be_{t}"]) for t in TENORS] + [(f"lp_{c}", d[f"lp_{c}"]) for c in COMM]:
        for kind, x in (("niveau", s), ("Δ", s.diff())):
            u = unit_root(x)
            verdict = ("I(0)" if u["adf_p"] < 0.05 and u["kpss_p"] > 0.05 else
                       "racine unitaire" if u["adf_p"] > 0.05 and u["kpss_p"] < 0.05 else "ambigu")
            rows.append({"série": name, "forme": kind, "n": u["n"], "ADF": u["adf"], "p ADF": pfmt(u["adf_p"]),
                         "KPSS": u["kpss"], "p KPSS": ("<0.01" if u["kpss_p"] <= 0.01 else
                                                       ">0.10" if u["kpss_p"] >= 0.1 else f"{u['kpss_p']:.3f}"),
                         "verdict (5 %)": verdict})
    ur = pd.DataFrame(rows)

    # statistiques descriptives des Δ
    desc = []
    for name, s, unit in ([(f"dbe_{t}", d[f"dbe_{t}"], "bp") for t in TENORS]
                          + [(f"r_{c}", panel[f"r_{c}"] * 100, "%") for c in COMM]):
        s = s.dropna()
        desc.append({"série (jour)": name, "unité": unit, "n": len(s), "moyenne": s.mean(), "σ": s.std(),
                     "p1": s.quantile(0.01), "p99": s.quantile(0.99), "|x|>10 % (rend.)":
                     int((s.abs() > 10).sum()) if unit == "%" else "–"})
    desc = pd.DataFrame(desc)

    # corrélations par sous-période (pas d'agrégat unique) : Δ journalier, Δ hebdo, niveaux
    corr_rows = []
    for t in TENORS:
        for per in PERIODS:
            dd, ww = period_slice(d, per), period_slice(w, per)
            for c in COMM:
                corr_rows.append({
                    "tenor": t, "période": per, "commodité": LABEL[c],
                    "Δ jour": dd[f"dbe_{t}"].corr(dd[f"r_{c}"]),
                    "Δ jour (TTF brut)": (dd[f"dbe_{t}"].corr(period_slice(daily_frame(panel, "raw"), per)["r_ttf"])
                                          if c == "ttf" else np.nan),
                    "Δ hebdo": ww[f"dbe_{t}"].corr(ww[f"r_{c}"]),
                    "niveau (be vs log-prix)": dd[f"be_{t}"].corr(dd[f"lp_{c}"]),
                    "n jours": int(dd[[f"dbe_{t}", f"r_{c}"]].dropna().shape[0]),
                })
    corr = pd.DataFrame(corr_rows)

    # corrélations glissantes 1 an (252 j / 52 sem.)
    roll_d = {c: d[f"dbe_{TARGET}"].rolling(252, min_periods=200).corr(d[f"r_{c}"]) for c in COMM}
    roll_w = {c: w[f"dbe_{TARGET}"].rolling(52, min_periods=40).corr(w[f"r_{c}"]) for c in COMM}
    roll_l = {c: d[f"be_{TARGET}"].rolling(252, min_periods=200).corr(d[f"lp_{c}"]) for c in COMM}

    fig, axes = plt.subplots(2, 3, figsize=(12, 6.5), sharex=True, sharey=True)
    for ax, c in zip(axes.flat, COMM):
        ax.axhline(0, color=INK2, linewidth=0.8)
        ax.plot(roll_d[c].index, roll_d[c], color=COLOR[c], linewidth=1.2, alpha=0.55, label="Δ jour (252 j)")
        ax.plot(roll_w[c].index, roll_w[c], color=COLOR[c], linewidth=2, label="Δ hebdo (52 sem.)")
        ax.set_title(LABEL[c], fontsize=10, color=INK, loc="left")
        style_ax(ax)
    axes[0, 0].legend(fontsize=8, frameon=False, loc="lower left")
    axes[0, 0].set_ylim(-0.6, 0.8)
    fig.suptitle(f"Corrélation glissante 1 an : Δ point mort DE {TARGET} vs rendements log "
                 "(TTF winsorisé 1/99 %)", fontsize=11, color=INK, x=0.01, ha="left")
    fig.tight_layout()
    fig.savefig(OUT / "rolling_corr_changes.png", dpi=130)
    plt.close(fig)

    fig, axes = plt.subplots(2, 3, figsize=(12, 6.5), sharex=True, sharey=True)
    for ax, c in zip(axes.flat, COMM):
        ax.axhline(0, color=INK2, linewidth=0.8)
        ax.plot(roll_l[c].index, roll_l[c], color=COLOR[c], linewidth=2)
        ax.set_title(LABEL[c], fontsize=10, color=INK, loc="left")
        style_ax(ax)
    fig.suptitle(f"Corrélation glissante 1 an (252 j) en niveau : point mort DE {TARGET} vs log-prix "
                 "(attention : corrélation de séries non stationnaires)", fontsize=11, color=INK, x=0.01, ha="left")
    fig.tight_layout()
    fig.savefig(OUT / "rolling_corr_levels.png", dpi=130)
    plt.close(fig)

    # séries en niveau
    fig, ax = plt.subplots(figsize=(10, 3.5))
    for t, col in (("10y", "#257de0"), ("5y", "#f47230")):
        ax.plot(panel.index, panel[f"be_{t}"], color=col, linewidth=1.5, label=f"DE {t}")
    ax.legend(frameon=False, fontsize=8)
    ax.set_ylabel("%", color=INK2)
    ax.set_title("Point mort zéro-coupon DE (Bund€i vs Svensson Bundesbank, saisonnalité corrigée)",
                 fontsize=10, color=INK, loc="left")
    style_ax(ax)
    fig.tight_layout()
    fig.savefig(OUT / "breakeven_levels.png", dpi=130)
    plt.close(fig)

    text = [
        "# Statistiques descriptives et stationnarité",
        "",
        f"Panel : {panel.index.min().date()} → {panel.index.max().date()} (jours ouvrés TARGET). "
        "Δbe en bp, rendements log en %. TTF winsorisé au 1/99 % sauf mention « brut ».",
        "",
        "## ADF / KPSS (niveaux et Δ, journalier)",
        "",
        "ADF : H0 racine unitaire (lags par AIC). KPSS : H0 stationnarité (constante). "
        "Verdict « I(0) » si ADF rejette et KPSS ne rejette pas à 5 %.",
        "",
        md_table(ur),
        "",
        "## Distribution des variations journalières",
        "",
        md_table(desc),
        "",
        "## Corrélations par sous-période (Δ journalier, Δ hebdo W-FRI, niveaux)",
        "",
        "Rapportées par sous-période, sans agrégat unique (corrélations instables). "
        "Les corrélations en niveau portent sur des séries I(1) : indicatives seulement.",
        "",
        md_table(corr),
        "",
        "Figures : `rolling_corr_changes.png` (Δ, journalier et hebdo), `rolling_corr_levels.png` (niveaux), "
        "`breakeven_levels.png`.",
    ]
    (OUT / "descriptive.md").write_text("\n".join(text) + "\n")

    c10 = corr.loc[corr["tenor"] == TARGET].set_index(["commodité", "période"])
    save_results("descriptive", {
        "unit_root": {f"{r['série']}|{r['forme']}": r["verdict (5 %)"] for r in rows},
        "corr": {f"{k[0]}|{k[1]}": {"d": v["Δ jour"], "w": v["Δ hebdo"], "lvl": v["niveau (be vs log-prix)"]}
                 for k, v in c10.iterrows()},
    })
    print("descriptive → reports/stats/descriptive.md + 3 figures")


# ---------------------------------------------------------------------------
# 4. Cointégration et Granger
# ---------------------------------------------------------------------------
def aic_lags(df: pd.DataFrame, maxlags: int) -> int:
    sel = VAR(df.values).select_order(maxlags=maxlags, trend="c")
    return max(int(sel.aic), 1)


def eg_test(df: pd.DataFrame, y: str, xs: list[str], maxlag: int) -> dict:
    t, p, _ = coint(df[y].values, df[xs].values, trend="c", autolag="aic", maxlag=maxlag)
    ols = sm.OLS(df[y], sm.add_constant(df[xs])).fit()
    return {"t": t, "p": p, "beta": {x: ols.params[x] for x in xs}}


def johansen_test(df: pd.DataFrame, maxlags: int) -> dict:
    p = aic_lags(df, maxlags)
    j = coint_johansen(df.values, det_order=0, k_ar_diff=max(p - 1, 0))
    trace = j.lr1
    if p == 1:
        # statsmodels 0.15.0 prend y_t au lieu de y_{t−1} sans différence retardée (statsmodels#10807) :
        # trace recalculée par les corrélations canoniques entre Δy_t et y_{t−1}, centrés
        q0, q1 = (np.linalg.qr(m - m.mean(axis=0))[0] for m in (np.diff(df.values, axis=0), df.values[:-1]))
        r = np.linalg.svd(q0.T @ q1, compute_uv=False)
        trace = -len(q0) * np.log1p(-r**2)[::-1].cumsum()[::-1]
    rank = 0
    for i in range(df.shape[1]):
        if trace[i] > j.cvt[i, 1]:
            rank = i + 1
        else:
            break
    return {"lags_var": p, "trace": list(trace), "cv95": list(j.cvt[:, 1]), "rank95": rank}


def granger(df: pd.DataFrame, y: str, x: str, maxlags: int) -> dict:
    """y ~ const + Σ y_{t−k} + Σ x_{t−k}, k = 1..p (p par AIC sur le VAR bivarié).

    F classique et Wald HAC (Newey-West, p lags) sur les lags de x.
    """
    sub = df[[y, x]].dropna()
    p = aic_lags(sub, maxlags)
    X = pd.concat({f"{c}_l{k}": sub[c].shift(k) for c in (y, x) for k in range(1, p + 1)}, axis=1)
    data = pd.concat([sub[y], X], axis=1).dropna()
    exog = sm.add_constant(data.drop(columns=y))
    names = [f"{x}_l{k}" for k in range(1, p + 1)]
    R = np.zeros((p, exog.shape[1]))
    for i, n in enumerate(names):
        R[i, list(exog.columns).index(n)] = 1
    ols = sm.OLS(data[y], exog).fit()
    hac = sm.OLS(data[y], exog).fit(cov_type="HAC", cov_kwds={"maxlags": p})
    f = ols.f_test(R)
    wh = hac.wald_test(R, use_f=True, scalar=True)
    return {"lags": p, "n": len(data), "F": float(f.fvalue), "p_F": float(f.pvalue),
            "p_HAC": float(wh.pvalue), "sum_coef": float(ols.params[names].sum())}


def cmd_cointegration(panel: pd.DataFrame) -> None:
    out = ["# Cointégration et causalité de Granger", "",
           "Point mort en %, log-prix ; lags choisis par AIC sur un VAR en niveaux (max 10 en journalier, "
           "8 en hebdo). Johansen : constante non restreinte (det_order=0), k_ar_diff = p − 1, trace à 95 %.",
           ""]
    res = {"eg": {}, "johansen": {}, "granger": {}}
    excluded = []
    for t in TENORS:
        for freq, frame, maxl in (("jour", daily_frame(panel), 10), ("hebdo", weekly_frame(panel), 8)):
            eg_rows, jo_rows = [], []
            for name, xs in (("Brent", ["lp_brent"]), ("TTF", ["lp_ttf"]), ("Brent + TTF", ["lp_brent", "lp_ttf"])):
                df = frame[[f"be_{t}"] + xs].dropna()
                flag = ""
                if len(df) < MIN_OBS:
                    if freq == "jour":
                        excluded.append(f"{t} {freq} {name} ({len(df)} obs)")
                        continue
                    flag = f" (n={len(df)} < {MIN_OBS} : indicatif)"
                eg = eg_test(df, f"be_{t}", xs, maxl)
                jo = johansen_test(df, maxl)
                eg_rows.append({"système": name + flag, "période": f"{df.index.min().date()} → {df.index.max().date()}",
                                "n": len(df), "t EG": eg["t"], "p EG": pfmt(eg["p"]),
                                "β (bp de be par +1 % de prix)": ", ".join(f"{x[3:]} {v:.2f}" for x, v in eg["beta"].items()),
                                })
                jo_rows.append({"système": name + flag, "lags VAR (AIC)": jo["lags_var"],
                                "trace r=0": jo["trace"][0], "cv95 r=0": jo["cv95"][0],
                                "trace r≤1": jo["trace"][1], "cv95 r≤1": jo["cv95"][1],
                                "rang (95 %)": jo["rank95"]})
                res["eg"][f"{t}|{freq}|{name}"] = {"p": eg["p"], "n": len(df)}
                res["johansen"][f"{t}|{freq}|{name}"] = jo["rank95"]
            out += [f"## Point mort DE {t} — {freq}", "", "### Engle-Granger (H0 : pas de cointégration)", "",
                    md_table(pd.DataFrame(eg_rows), "{:.2f}"), "", "### Johansen (trace)", "",
                    md_table(pd.DataFrame(jo_rows), "{:.2f}"), ""]

    out += ["## Granger : Δlog commodité → Δbe", "",
            "Régression Δbe ~ constante + p lags de Δbe + p lags de Δlog prix (p par AIC sur le VAR bivarié). "
            "p F = test F classique ; p HAC = Wald avec erreurs Newey-West (p lags). "
            "Σ coef = somme des coefficients des lags du prix (bp de be pour +1 % cumulé).", ""]
    for t in TENORS:
        for freq, mk, maxl in (("jour", daily_frame, 10), ("hebdo", weekly_frame, 8)):
            rows = []
            for ttf in ("w", "raw"):
                frame = mk(panel, ttf)
                for c in COMM:
                    if ttf == "raw" and c != "ttf":
                        continue
                    sub = frame[[f"dbe_{t}", f"r_{c}"]].dropna()
                    if freq == "jour" and len(sub) < MIN_OBS:
                        excluded.append(f"Granger {t} {freq} {c} ({len(sub)} obs)")
                        continue
                    g = granger(frame, f"dbe_{t}", f"r_{c}", maxl)
                    lab = LABEL[c] + (" (brut)" if ttf == "raw" else "")
                    rows.append({"commodité": lab, "lags": g["lags"], "n": g["n"], "F": g["F"],
                                 "p F": pfmt(g["p_F"]), "p HAC": pfmt(g["p_HAC"]), "Σ coef": g["sum_coef"]})
                    res["granger"][f"{t}|{freq}|{lab}"] = {"p_F": g["p_F"], "p_HAC": g["p_HAC"],
                                                           "lags": g["lags"], "sum": g["sum_coef"]}
            out += [f"### DE {t} — {freq}", "", md_table(pd.DataFrame(rows), "{:.3f}"), ""]
    out += ["## Exclusions et remarques", "",
            ("- Séries exclues (< 500 obs après `dropna()` sur l'intersection) : " + "; ".join(excluded))
            if excluded else "- Aucune série exclue en journalier (toutes ≥ 500 obs après `dropna()`).",
            "- En hebdo, les systèmes avec TTF (depuis 2017-10) et le 5y (depuis 2018-04) ont < 500 semaines : "
            "conservés comme recoupement, marqués « indicatif ».",
            "- Les points morts sont jugés I(1) ou proches (voir `descriptive.md`) ; une cointégration avec les "
            "log-prix ne dit rien du sens de causalité et est sensible aux ruptures (2021-2022).",
            ]
    (OUT / "cointegration.md").write_text("\n".join(out) + "\n")
    save_results("cointegration", res)
    print("cointegration → reports/stats/cointegration.md")


# ---------------------------------------------------------------------------
# 5. Pass-through
# ---------------------------------------------------------------------------
def hsum(df: pd.DataFrame, cols: list[str], h: int) -> pd.DataFrame:
    return df[cols].rolling(h, min_periods=h).sum()


def passthrough_reg(frame: pd.DataFrame, t: str, regs: list[str], h: int, nw: int) -> dict | None:
    y = frame[f"dbe_{t}"].rolling(h, min_periods=h).sum().rename("y")
    X = hsum(frame, [f"r_{c}" for c in regs], h)
    data = pd.concat([y, X], axis=1).dropna()
    if len(data) < 30:
        return None
    m = sm.OLS(data["y"], sm.add_constant(data.drop(columns="y"))).fit(cov_type="HAC", cov_kwds={"maxlags": nw})
    return {"n": int(len(data)), "r2": float(m.rsquared),
            "b": {c: float(m.params[f"r_{c}"]) for c in regs},
            "t": {c: float(m.tvalues[f"r_{c}"]) for c in regs},
            "p": {c: float(m.pvalues[f"r_{c}"]) for c in regs}}


def cmd_passthrough(panel: pd.DataFrame) -> None:
    res = {}
    out = ["# Pass-through : Δbe sur h périodes ~ Σ Δlog commodités", "",
           "Δbe(t−h→t) en bp régressé sur les rendements log cumulés sur la même fenêtre (en %), tous les "
           "régresseurs ensemble ; coefficient = bp de point mort pour +1 % de prix. Fenêtres chevauchantes, "
           "erreurs Newey-West avec h lags (hebdo : h lags, h ∈ {1, 4} semaines). Échantillon à partir du "
           "2017-10-23 (début du TTF). Sous-périodes : avant 2021 / 2021-2023 / après 2023. "
           "Cellule = coefficient (t HAC) et étoiles (10/5/1 %).", "",
           "Timing : les futures Yahoo sont supposés relevés après la Bundesbank ; en journalier h=1, une partie du "
           "rendement de t serait alors postérieure au be(t), ce qui peut atténuer le coefficient (non testé) ; l'hebdo est la référence.", ""]
    specs = [("jour", lambda tt: daily_frame(panel, tt), [1, 5, 21], lambda h: h),
             ("hebdo", lambda tt: weekly_frame(panel, tt), [1, 4], lambda h: max(h, 1))]
    for t in TENORS:
        for ttf in ("w", "raw"):
            tag = "TTF winsorisé 1/99 %" if ttf == "w" else "TTF brut"
            if t == "5y" and ttf == "raw":
                continue
            out += [f"## DE {t} — {tag}", ""]
            for freq, mk, hs, nwf in specs:
                frame = mk(ttf).loc[TTF_START:]
                rows = []
                for h in hs:
                    for per in ["toute la période"] + list(PERIODS):
                        f = frame if per == "toute la période" else period_slice(frame, per)
                        r = passthrough_reg(f, t, COMM, h, nwf(h))
                        if r is None:
                            continue
                        row = {"h": h, "période": per, "n": r["n"], "R²": f"{r['r2']:.3f}"}
                        for c in COMM:
                            row[LABEL[c]] = f"{r['b'][c]:.2f} ({r['t'][c]:.1f}){stars(r['p'][c])}"
                        rows.append(row)
                        res[f"{t}|{ttf}|{freq}|h{h}|{per}"] = r
                out += [f"### {freq}", "", md_table(pd.DataFrame(rows)), ""]
    # sans TTF, depuis 2015 (10y) : historique plus long
    rows = []
    regs = [c for c in COMM if c != "ttf"]
    for freq, mk, hs, nwf in specs:
        frame = mk("w")
        for h in hs:
            r = passthrough_reg(frame, TARGET, regs, h, nwf(h))
            row = {"fréq.": freq, "h": h, "n": r["n"], "R²": f"{r['r2']:.3f}"}
            for c in regs:
                row[LABEL[c]] = f"{r['b'][c]:.2f} ({r['t'][c]:.1f}){stars(r['p'][c])}"
            rows.append(row)
            res[f"{TARGET}|noTTF|{freq}|h{h}|2015+"] = r
    out += [f"## DE {TARGET} sans TTF, depuis 2015", "", md_table(pd.DataFrame(rows)), ""]
    (OUT / "passthrough.md").write_text("\n".join(out) + "\n")
    save_results("passthrough", res)

    # figure : coefficient Brent et TTF par sous-période, hebdo h=4 vs jour h=21
    fig, axes = plt.subplots(1, 2, figsize=(11, 3.8), sharey=True)
    pers = list(PERIODS)
    for ax, c in zip(axes, ("brent", "ttf")):
        for k, (lab, key, alpha) in enumerate((("jour, h=21", "jour|h21", 0.55), ("hebdo, h=4", "hebdo|h4", 1.0))):
            b = [res[f"{TARGET}|w|{key.split('|')[0]}|{key.split('|')[1]}|{p}"]["b"][c] for p in pers]
            tv = [res[f"{TARGET}|w|{key.split('|')[0]}|{key.split('|')[1]}|{p}"]["t"][c] for p in pers]
            se = [abs(bb / tt) if tt else np.nan for bb, tt in zip(b, tv)]
            x = np.arange(len(pers)) + (k - 0.5) * 0.3
            ax.errorbar(x, b, yerr=1.96 * np.array(se), fmt="o", color=COLOR[c], alpha=alpha,
                        markersize=7, capsize=3, linewidth=1.5, label=lab)
        ax.axhline(0, color=INK2, linewidth=0.8)
        ax.set_xticks(range(len(pers)), pers)
        ax.set_title(f"{LABEL[c]} : bp de point mort {TARGET} pour +1 %", fontsize=10, color=INK, loc="left")
        style_ax(ax)
        ax.legend(frameon=False, fontsize=8)
    fig.suptitle("Pass-through par sous-période (régression jointe, IC 95 % Newey-West)", fontsize=11,
                 color=INK, x=0.01, ha="left")
    fig.tight_layout()
    fig.savefig(OUT / "passthrough.png", dpi=130)
    plt.close(fig)
    print("passthrough → reports/stats/passthrough.md + passthrough.png")


# ---------------------------------------------------------------------------
# 6. Event study
# ---------------------------------------------------------------------------
def event_table(panel: pd.DataFrame) -> pd.DataFrame:
    rel = pd.read_parquet(P.REL_PATH)
    rel["release_date"] = pd.to_datetime(rel["release_date"]).dt.as_unit("ns")
    cal = panel.index
    # publications antérieures au panel : sinon rattachées par erreur à son 1er jour
    rel = rel.loc[rel["release_date"] >= cal.min()].copy()
    rel["day"] = P.next_target_day(rel["release_date"], cal)
    rel = rel.dropna(subset=["day", "surprise_z"])
    rel = rel.loc[(rel["day"] >= cal.min()) & (rel["day"] <= cal.max())]
    pos = pd.Series(np.arange(len(cal)), index=cal)
    rel["pos"] = pos.loc[rel["day"]].values
    return rel


def event_windows(panel: pd.DataFrame, rel: pd.DataFrame, t: str) -> pd.DataFrame:
    be = panel[f"be_{t}"].values
    n = len(be)
    p = rel["pos"].values
    ok = (p - 2 >= 0) & (p + 1 < n)
    win = np.full(len(rel), np.nan)
    d0 = np.full(len(rel), np.nan)
    win[ok] = (be[p[ok] + 1] - be[p[ok] - 2]) * 100  # [−1,+1] : be(t+1) − be(t−2)
    d0[ok] = (be[p[ok]] - be[p[ok] - 1]) * 100
    # hebdo : Δbe de la semaine W-FRI qui contient le jour de publication
    wk = panel[f"be_{t}"].resample("W-FRI").last()
    dwk = (wk.diff() * 100)
    wkey = rel["day"].apply(lambda d: d + pd.offsets.Week(weekday=4) if d.weekday() != 4 else d)
    out = rel.assign(dbe_win=win, dbe_d0=d0, dbe_wk=dwk.reindex(wkey.values).values)
    return out


def hac_slope(y: pd.Series, x: pd.Series, lags: int = 1) -> dict:
    d = pd.concat([y.rename("y"), x.rename("x")], axis=1).dropna()
    if len(d) < 20:
        return {"n": len(d), "b": np.nan, "se": np.nan, "p": np.nan, "r2": np.nan}
    m = sm.OLS(d["y"], sm.add_constant(d["x"])).fit(cov_type="HAC", cov_kwds={"maxlags": lags})
    return {"n": int(len(d)), "b": float(m.params["x"]), "se": float(m.bse["x"]), "p": float(m.pvalues["x"]),
            "r2": float(m.rsquared)}


def is_flash(ind: str) -> bool:
    return "flash" in ind


def cmd_events(panel: pd.DataFrame) -> None:
    rel = event_table(panel)
    res = {}
    out = ["# Event study : Δbe autour des publications vs surprise_z", "",
           "Par indicateur : Δbe sur [−1,+1] = be(t+1) − be(t−2) en bp (t = 1er jour TARGET ≥ release_date), "
           "régressé sur `surprise_z` avec erreurs Newey-West (1 lag). Recoupement hebdo : Δbe de la semaine W-FRI "
           "contenant la publication. β en bp de point mort par écart-type de surprise. "
           "EMD 80 % = effet minimal détectable (5 % bilatéral, puissance 80 %) ≈ 2,8 × se. "
           "Fenêtre fixée ex ante, non modifiée a posteriori.", "",
           "**Avertissement flashs** : pour les flashs HICP (EA et nationaux), `actual` = valeur finale (le flash "
           "n'est pas archivé publiquement) et la date est reconstruite par règle (±1-2 jours ouvrés) : la surprise "
           "flash est une variable mesurée avec erreur, et le β est biaisé vers 0. Résultats donnés à part.", "",
           "Surprise = réel − AR(p) (pas de consensus de marché) : une partie de la « surprise » était anticipée "
           "par les économistes, ce qui biaise aussi les β vers 0.", ""]
    for t in TENORS:
        ev = event_windows(panel, rel, t)
        dbe = panel[f"dbe_{t}"]
        rows = {False: [], True: []}
        for ind, g in ev.groupby("indicator"):
            a = hac_slope(g["dbe_win"], g["surprise_z"])
            wkr = hac_slope(g["dbe_wk"], g["surprise_z"])
            d0r = hac_slope(g["dbe_d0"], g["surprise_z"])
            days = pd.DatetimeIndex(g["day"].unique())
            on = dbe.reindex(days).abs().dropna()
            off = dbe.drop(days, errors="ignore").abs().dropna()
            tt = sps.ttest_ind(on, off, equal_var=False) if len(on) > 5 else None
            exact = (g["date_source"] == "exact").mean() * 100
            rows[is_flash(ind)].append({
                "indicateur": ind, "n év.": a["n"], "% dates exactes": f"{exact:.0f}",
                "σ z": f"{g['surprise_z'].std():.2f}",
                "β [−1,+1]": f"{a['b']:.2f}{stars(a['p'])}", "se": f"{a['se']:.2f}", "p": pfmt(a["p"]),
                "EMD 80 %": f"{2.8 * a['se']:.2f}",
                "β jour 0": f"{d0r['b']:.2f}{stars(d0r['p'])}",
                "β hebdo": f"{wkr['b']:.2f}{stars(wkr['p'])}", "p hebdo": pfmt(wkr["p"]),
                "|Δbe| publ. / autres (bp)": f"{on.mean():.2f} / {off.mean():.2f}",
                "p Welch": pfmt(tt.pvalue) if tt is not None else "–",
            })
            res[f"{t}|{ind}"] = {"win": a, "wk": wkr, "d0": d0r, "abs_on": float(on.mean()),
                                 "abs_off": float(off.mean()), "p_abs": float(tt.pvalue) if tt else np.nan,
                                 "flash": is_flash(ind), "exact_pct": float(exact)}
        # tous indicateurs confondus : |Δbe| jours avec au moins une publication
        any_days = pd.DatetimeIndex(ev["day"].unique())
        on = dbe.reindex(any_days).abs().dropna()
        off = dbe.drop(any_days, errors="ignore").abs().dropna()
        tt = sps.ttest_ind(on, off, equal_var=False)
        res[f"{t}|any"] = {"abs_on": float(on.mean()), "abs_off": float(off.mean()), "p": float(tt.pvalue),
                           "n_on": int(len(on)), "n_off": int(len(off))}
        out += [f"## DE {t}{' (exploratoire)' if t != TARGET else ''}", "",
                "### Indicateurs hors flash", "", md_table(pd.DataFrame(rows[False])), "",
                "### Flashs (erreur de mesure, voir avertissement)", "", md_table(pd.DataFrame(rows[True])), "",
                f"Jours avec au moins une publication : |Δbe| moyen {on.mean():.2f} bp (n={len(on)}) vs "
                f"{off.mean():.2f} bp les autres jours (n={len(off)}), p Welch {pfmt(tt.pvalue)}.", ""]
    out += ["Plusieurs publications tombent le même jour (flashs nationaux et EA, BCS/ESI) : chaque β est "
            "univarié et capte aussi les autres publications du jour.", ""]
    (OUT / "events.md").write_text("\n".join(out) + "\n")
    save_results("events", res)

    # figure : β [−1,+1] et β hebdo ± 1,96 se, 10y
    inds = sorted({k.split("|")[1] for k in res if k.startswith(f"{TARGET}|") and not k.endswith("|any")},
                  key=lambda s: (is_flash(s), s))
    fig, ax = plt.subplots(figsize=(10, 6.5))
    y = np.arange(len(inds))[::-1]
    for k, (key, lab, col) in enumerate((("win", "[−1,+1] jours", "#257de0"), ("wk", "semaine W-FRI", "#f47230"))):
        b = np.array([res[f"{TARGET}|{i}"][key]["b"] for i in inds])
        se = np.array([res[f"{TARGET}|{i}"][key]["se"] for i in inds])
        ax.errorbar(b, y + (0.5 - k) * 0.3, xerr=1.96 * se, fmt="o", color=col, markersize=6, capsize=2,
                    linewidth=1.5, label=lab)
    ax.axvline(0, color=INK2, linewidth=0.8)
    nflash = sum(not is_flash(i) for i in inds)
    ax.axhline(y[nflash - 1] - 0.5, color=INK2, linewidth=0.8, linestyle="--")
    ax.text(ax.get_xlim()[1], y[nflash - 1] - 0.7, "flashs : erreur de mesure ↓", ha="right", va="top",
            fontsize=8, color=INK2)
    ax.set_yticks(y, inds)
    ax.set_xlabel("bp de point mort DE 10y par écart-type de surprise (IC 95 % Newey-West)", color=INK2)
    ax.set_title("Event study : réaction du point mort DE 10y aux surprises macro", fontsize=11, color=INK,
                 loc="left")
    style_ax(ax)
    ax.legend(frameon=False, fontsize=8, loc="lower right")
    fig.tight_layout()
    fig.savefig(OUT / "events.png", dpi=130)
    plt.close(fig)
    print("events → reports/stats/events.md + events.png")


# ---------------------------------------------------------------------------
# 7. Synthèse
# ---------------------------------------------------------------------------
def cmd_summary(panel: pd.DataFrame) -> None:
    res = load_results()
    missing = [k for k in ("descriptive", "cointegration", "passthrough", "events") if k not in res]
    if missing:
        raise SystemExit(f"résultats manquants : {missing} — lancer d'abord `python -m src.stats {' '.join(missing)}`")
    pt, co, de, ev = res["passthrough"], res["cointegration"], res["descriptive"], res["events"]
    T = TARGET
    full = "toute la période"

    def ptc(ttf, freq, h, per, c):
        r = pt[f"{T}|{ttf}|{freq}|h{h}|{per}"]
        return r["b"][c], r["t"][c], r["p"][c]

    bw = ptc("w", "hebdo", 1, full, "brent")
    bd = ptc("w", "jour", 1, full, "brent")
    b21 = ptc("w", "jour", 21, full, "brent")
    bsub = [ptc("w", "hebdo", 4, p, "brent") for p in PERIODS]
    tw = ptc("w", "hebdo", 1, full, "ttf")
    tw4 = ptc("w", "hebdo", 4, full, "ttf")
    t21 = ptc("w", "jour", 21, full, "ttf")
    t21raw = ptc("raw", "jour", 21, full, "ttf")
    cw = ptc("w", "hebdo", 1, full, "copper")
    r2w = pt[f"{T}|w|hebdo|h4|{full}"]["r2"]

    cb = [de["corr"][f"Brent|{p}"] for p in PERIODS]
    egb_d, egb_w = co["eg"][f"{T}|jour|Brent"]["p"], co["eg"][f"{T}|hebdo|Brent"]["p"]
    egt_d, egt_w = co["eg"][f"{T}|jour|TTF"]["p"], co["eg"][f"{T}|hebdo|TTF"]["p"]
    jb, jt = co["johansen"][f"{T}|jour|Brent"], co["johansen"][f"{T}|jour|TTF"]
    gr = co["granger"]
    g_w = {c: gr[f"{T}|hebdo|{LABEL[c]}"]["p_HAC"] for c in ("brent", "copper", "ttf")}
    n_sig_d = sum(gr[f"{T}|jour|{LABEL[c]}"]["p_HAC"] < 0.05 for c in COMM)

    nonflash = {k.split("|")[1]: v for k, v in ev.items()
                if k.startswith(f"{T}|") and not k.endswith("|any") and not v["flash"]}
    flash = {k.split("|")[1]: v for k, v in ev.items()
             if k.startswith(f"{T}|") and not k.endswith("|any") and v["flash"]}
    minp_nf = min(v["win"]["p"] for v in nonflash.values())
    nsig_nf = sum(v["win"]["p"] < 0.1 for v in nonflash.values())
    emd = [2.8 * v["win"]["se"] for v in nonflash.values()]
    n_ev = [v["win"]["n"] for v in nonflash.values()]
    nsig_wk = [k for k, v in nonflash.items() if v["wk"]["p"] < 0.1]
    any_ = ev[f"{T}|any"]
    fc = flash["hicp_ea_flash_core"]
    nsig_flash = sum(v["win"]["p"] < 0.1 for v in flash.values())

    def f(x, d=2):
        return f"{x:.{d}f}".replace(".", ",")

    def pp(p):
        return "< 0,001" if p < 0.001 else f(p, 3)

    lines = [
        "# Synthèse L5 — point mort DE 10y vs commodités et publications",
        "",
        f"Panel {panel.index.min().date()} → {panel.index.max().date()} (jours TARGET) ; cible point mort ZC DE 10y "
        "(5y exploratoire, résultats dans chaque rapport). Pass-through et TTF à partir du 2017-10-23. "
        "Chaque résultat journalier est recoupé en hebdo (W-FRI) ; TTF winsorisé 1/99 % (brut en comparaison).",
        "",
        "## Cinq résultats",
        "",
        f"1. **Le pétrole passe dans le point mort 10y : ~{f(bw[0])} bp pour +1 % de Brent** (hebdo, régression jointe, "
        f"t HAC {f(bw[1], 1)}) ; {f(b21[0])} bp sur 21 jours (t {f(b21[1], 1)}). En journalier h=1, seulement "
        f"{f(bd[0])} bp (t {f(bd[1], 1)}) ; explications possibles, non testées : bruit du point mort, clôtures non synchrones. Par sous-période (hebdo, "
        f"h=4 sem.) : {f(bsub[0][0])} / {f(bsub[1][0])} (n.s., p {pp(bsub[1][2])}) / {f(bsub[2][0])} bp avant 2021 / "
        f"2021-2023 / après 2023. Le cuivre ajoute {f(cw[0])} bp par % (t {f(cw[1], 1)}) ; R² hebdo h=4 = {f(r2w)}.",
        f"2. **Le gaz TTF pèse peu une fois le Brent contrôlé** : {f(tw[0])} bp par % en hebdo (t {f(tw[1], 1)}), "
        f"{f(tw4[0])} sur 4 semaines (t {f(tw4[1], 1)}), {f(t21[0])} sur 21 jours (t {f(t21[1], 1)}). "
        f"Winsorisé ou brut, même conclusion (21 j brut : {f(t21raw[0])}, t {f(t21raw[1], 1)}).",
        f"3. **Cointégration point mort–Brent ; point mort 10y–TTF, pas établie au seuil de 5 %** : Engle-Granger p {pp(egb_d)} (jour) / "
        f"{pp(egb_w)} (hebdo), Johansen rang {jb} ; avec le TTF, p {pp(egt_d)} / {pp(egt_w)}, rang {jt}. "
        f"Granger en hebdo (Wald HAC) : Brent p {pp(g_w['brent'])}, cuivre p {pp(g_w['copper'])}, "
        f"TTF p {pp(g_w['ttf'])}. En journalier, {n_sig_d}/6 séries « causent » Δbe à 5 %, ce qui peut venir en "
        "partie de relevés non synchrones (futures supposés relevés après la Bundesbank) et du bruit du point mort.",
        f"4. **Les corrélations sont instables et nettement plus fortes en hebdo** : Δbe–Brent "
        f"{f(cb[0]['d'])} / {f(cb[1]['d'])} / {f(cb[2]['d'])} en journalier contre {f(cb[0]['w'])} / {f(cb[1]['w'])} / "
        f"{f(cb[2]['w'])} en hebdo (avant 2021 / 2021-2023 / après 2023). À rapporter par sous-période, jamais en "
        "un seul chiffre.",
        (f"5. **Aucune réaction significative du point mort aux surprises macro (hors flash)** : sur {len(nonflash)} "
         f"indicateurs, aucun β [−1,+1] significatif à 10 % (p min {pp(minp_nf)}) ; " if nsig_nf == 0 else
         f"5. **Réaction faible du point mort aux surprises macro (hors flash)** : {nsig_nf}/{len(nonflash)} β [−1,+1] "
         f"significatifs à 10 % (p min {pp(minp_nf)}) ; ") +
        f"{min(n_ev)}-{max(n_ev)} événements "
        f"par indicateur, effet minimal détectable {f(min(emd), 1)}-{f(max(emd), 1)} bp par σ de surprise. "
        f"|Δbe| moyen les jours de publication : {f(any_['abs_on'])} bp contre {f(any_['abs_off'])} bp "
        f"(p {pp(any_['p'])}). En hebdo, seul " + (", ".join(nsig_wk) if nsig_wk else "aucun") +
        f" ressort à 10 %. Flashs (erreur de mesure) : {nsig_flash}/7 à 10 %, dont le core EA "
        f"({f(fc['win']['b'])} bp par σ, p {pp(fc['win']['p'])} ; hebdo {f(fc['wk']['b'])}, p {pp(fc['wk']['p'])}).",
        "",
        "## Limites",
        "",
        "- **Proxy** : point mort Bund€i reconstruit, pas un swap HICPxT ; prime de liquidité, marché étroit. "
        "Depuis 2023-04 le 10y est interpolé entre le 2033 et le 2046 : Δ journaliers bruités (corrélation 0,53 avec "
        "le contrôle BCE), d'où l'hebdo comme référence. Sensibilité aux commodités attendue plus faible qu'en 1y.",
        "- **Surprises** : réel − AR(p), sans consensus ; une partie était anticipée, ce qui biaise les β vers 0.",
        "- **Dates `rule`** (flashs, PPI, enquêtes de la Commission) : ±1-2 jours ouvrés ; la fenêtre [−1,+1] "
        "n'absorbe que ±1 jour. Flashs : `actual` = valeur finale (erreur de mesure).",
        "- **Prix** : futures Yahoo non ajustés du roll (TTF : 114 jours avec |r| > 10 %, winsorisés), supposés "
        "relevés après la Bundesbank ; régressions contemporaines, sans identification causale.",
        "",
        "Détails : `descriptive.md`, `cointegration.md`, `passthrough.md`, `events.md` et figures PNG dans "
        "`reports/stats/`.",
    ]
    (OUT / "summary.md").write_text("\n".join(lines) + "\n")
    print("summary → reports/stats/summary.md")


COMMANDS = {
    "descriptive": cmd_descriptive,
    "cointegration": cmd_cointegration,
    "passthrough": cmd_passthrough,
    "events": cmd_events,
    "summary": cmd_summary,
}


def main(argv: list[str]) -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    panel = load_panel()
    cmds = argv or list(COMMANDS)
    if cmds == ["all"]:
        cmds = list(COMMANDS)
    for c in cmds:
        if c not in COMMANDS:
            print(f"commande inconnue : {c} (attendu : {', '.join(COMMANDS)} ou all)", file=sys.stderr)
            return 2
        COMMANDS[c](panel)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
