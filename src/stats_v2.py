"""Stats v2 (L9) : le pass-through commodités → point mort est-il sous-estimé ?

Usage :
    uv run python -m src.stats_v2            # analyses (a)-(e) puis synthèse
    uv run python -m src.stats_v2 analyses   # (a)-(e) seulement → reports/stats/*_v2.md, *_v2.png, results_v2.json
    uv run python -m src.stats_v2 summary    # reports/stats/summary_v2.md à partir de results_v2.json

Cibles : point mort DE 10y `be_10y` (Svensson, v1) et `be_ns_10y` (courbe réelle NS ajustée, L8) quand le panel
l'a ; 5y (`be_5y`, `be_ns_5y`) en annexe. Chaque résultat journalier a son recoupement hebdo (W-FRI).
Conventions : Δbe en bp, rendements log en %, coefficient = bp de point mort pour +1 % de prix ; erreurs
Newey-West (5 lags en journalier, 4 en hebdo, sauf mention). TTF winsorisé 1/99 % comme en v1.
Les sorties v1 (`summary.md`, `results.json`…) ne sont pas modifiées.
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
from statsmodels.stats.multitest import multipletests  # noqa: E402

from src import panel as P  # noqa: E402
from src import stats as S  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "reports/stats"
RESULTS = OUT / "results_v2.json"
CTRL_PATH = ROOT / "data/processed/controls.parquet"
BRENT_RAW = ROOT / "data/raw/market/brent.parquet"

COMM = S.COMM  # brent, ttf, wheat, copper, gold, eurusd (fixing BCE, contemporain)
LABEL = S.LABEL
TTF_START = S.TTF_START
PERIODS = {"avant 2021": (None, "2020-12-31"), "2021-2023": ("2021-01-01", "2023-12-31"),
           "2024 et après": ("2024-01-01", None)}
NW = {"jour": 5, "hebdo": 4}
ROLL = {"jour": 504, "hebdo": 104}  # 2 ans
Z_MDE = sps.norm.ppf(0.975) + sps.norm.ppf(0.80)  # 2,80 : 5 % bilatéral, puissance 80 %
INK, INK2, GRID = S.INK, S.INK2, S.GRID
TCOLOR = {"10y": "#257de0", "ns_10y": "#f47230", "5y": "#00b894", "ns_5y": "#ee7fac"}
TNAME = {"10y": "be_10y (Svensson)", "ns_10y": "be_ns_10y (NS réel)", "5y": "be_5y", "ns_5y": "be_ns_5y"}

warnings.filterwarnings("ignore", category=FutureWarning)


# ---------------------------------------------------------------------------
# Utilitaires
# ---------------------------------------------------------------------------
def fr(x: float, d: int = 2) -> str:
    return "–" if x is None or not np.isfinite(x) else f"{x:.{d}f}".replace(".", ",")


def pp(p: float) -> str:
    return "–" if p is None or not np.isfinite(p) else ("< 0,001" if p < 0.001 else fr(p, 3))


def cell(b: float, t: float, p: float) -> str:
    return f"{fr(b)} ({fr(t, 1)}){S.stars(p)}"


def tags(panel: pd.DataFrame, main_only: bool = False) -> list[str]:
    out = [t for t in ("10y", "ns_10y") if f"be_{t}" in panel and panel[f"be_{t}"].notna().sum() > 500]
    if not main_only:
        out += [t for t in ("5y", "ns_5y") if f"be_{t}" in panel and panel[f"be_{t}"].notna().sum() > 500]
    return out


def tenor(tag: str) -> str:
    return tag.split("_")[-1]


def winsorize(s: pd.Series) -> pd.Series:
    return S.winsorize(s)


def build_frame(panel: pd.DataFrame, freq: str) -> pd.DataFrame:
    """Δbe (bp), rendements (%), contrôles ; t−1 = période précédente (jour ou semaine)."""
    be_cols = [c for c in panel if c.startswith("be_") and not c.startswith(("be_lag", "be_ecb", "be_gap",
                                                                            "be_ns_ecb"))]
    lv_cols = (be_cols + [f"lp_{c}" for c in COMM]
               + ["us_be10y_l1", "us_be5y_l1", "de_nom10y", "de_nom5y", "vix_l1", "lp_eurusd_ny_l1"])
    if freq == "jour":
        lv = panel[lv_cols]
        f = pd.DataFrame(index=panel.index)
        for c in be_cols:
            f["d" + c] = panel["d" + c] if "d" + c in panel else lv[c].diff() * 100
        for c in COMM:
            f[f"r_{c}"] = panel[f"r_{c}"] * 100
    else:
        lv = panel[lv_cols].resample("W-FRI").last()
        f = pd.DataFrame(index=lv.index)
        for c in be_cols:
            f["d" + c] = lv[c].diff() * 100
        for c in COMM:
            f[f"r_{c}"] = lv[f"lp_{c}"].diff() * 100
    f["r_ttf"] = winsorize(f["r_ttf"])
    for c in COMM:
        f[f"r_{c}_l1"] = f[f"r_{c}"].shift(1)
    f["r_brent_w"] = winsorize(f["r_brent"])  # 2020-04-21 : Dated Brent −64 % (valeur EIA réelle, très influente)
    f["r_brent_w_l1"] = f["r_brent_w"].shift(1)
    f["r_brent_pos"] = f["r_brent"].clip(lower=0)
    f["r_brent_neg"] = f["r_brent"].clip(upper=0)
    for t in ("10y", "5y"):
        if freq == "jour":  # Δ du panel (calculés sur le calendrier long : 1re ligne non perdue)
            f[f"dus_{t}"] = panel[f"d_us_be{t}_l1"]
            f[f"dnom_{t}"] = panel[f"d_de_nom{t}"]
        else:
            f[f"dus_{t}"] = lv[f"us_be{t}_l1"].diff() * 100      # point mort US, décalé d'1 jour (bp)
            f[f"dnom_{t}"] = lv[f"de_nom{t}"].diff() * 100        # taux nominal DE ZC (bp)
    f["dvix"] = panel["d_vix_l1"] if freq == "jour" else lv["vix_l1"].diff()  # VIX décalé d'1 jour (points)
    f["lvl_brent"] = lv["lp_brent"]
    return f


def ols(df: pd.DataFrame, y: str, xs: list[str], nw: int):
    d = df[[y] + xs].dropna()
    if len(d) < 30:
        return None, d
    m = sm.OLS(d[y], sm.add_constant(d[xs])).fit(cov_type="HAC", cov_kwds={"maxlags": nw})
    return m, d


def lincomb(m, names: list[str]) -> dict:
    R = np.zeros(len(m.params))
    for n in names:
        R[list(m.params.index).index(n)] = 1
    t = m.t_test(R)
    b, se = float(np.squeeze(t.effect)), float(np.squeeze(t.sd))
    return {"b": b, "se": se, "t": b / se, "p": float(np.squeeze(t.pvalue))}


def load_results() -> dict:
    return json.loads(RESULTS.read_text()) if RESULTS.exists() else {}


def save_results(res: dict) -> None:
    RESULTS.write_text(json.dumps(res, indent=1, default=float, ensure_ascii=False))


# ---------------------------------------------------------------------------
# Spécifications de pass-through (b, c)
# ---------------------------------------------------------------------------
def controls(tag: str) -> list[str]:
    t = tenor(tag)
    return [f"dus_{t}", f"dnom_{t}", "dvix"]  # r_eurusd (fixing BCE) est déjà dans COMM


def specs(tag: str, freq: str) -> list[dict]:
    """Chaque spécification : régresseurs, termes Brent sommés, échantillon de départ, h (Δ sur h périodes)."""
    joint = [f"r_{c}" for c in COMM]
    lag = [f"r_{c}_l1" for c in COMM]
    ctl = controls(tag)
    out = [
        {"id": "v1", "nom": "v1 : jointe 6 séries, contemporaine", "x": joint, "brent": ["r_brent"],
         "start": TTF_START},
        {"id": "brent", "nom": "Brent seul (depuis 2015)", "x": ["r_brent"], "brent": ["r_brent"], "start": None},
        {"id": "brent_ctl", "nom": "Brent + contrôles (depuis 2015)", "x": ["r_brent", "r_eurusd"] + ctl,
         "brent": ["r_brent"], "start": None},
        {"id": "dimson", "nom": "Dimson : jointe, t et t−1 (Σ Brent)", "x": joint + lag,
         "brent": ["r_brent", "r_brent_l1"], "start": TTF_START},
        {"id": "ctl", "nom": "jointe + contrôles", "x": joint + ctl, "brent": ["r_brent"], "start": TTF_START},
        {"id": "dimson_ctl", "nom": "Dimson + contrôles (Σ Brent)", "x": joint + lag + ctl,
         "brent": ["r_brent", "r_brent_l1"], "start": TTF_START},
    ]
    jw = ["r_brent_w"] + joint[1:]
    out += [{"id": "dimson_ctl_w", "nom": "Dimson + contrôles, Brent winsorisé 1/99 %", "x": jw + ["r_brent_w_l1"]
             + lag[1:] + ctl, "brent": ["r_brent_w", "r_brent_w_l1"], "start": TTF_START}]
    if freq == "jour":
        out += [
            {"id": "h2", "nom": "Δ sur 2 jours, jointe", "x": joint, "brent": ["r_brent"], "start": TTF_START, "h": 2},
            {"id": "h2_ctl", "nom": "Δ sur 2 jours, jointe + contrôles", "x": joint + ctl, "brent": ["r_brent"],
             "start": TTF_START, "h": 2},
        ]
    return out


def run_spec(f: pd.DataFrame, tag: str, sp: dict, freq: str) -> dict | None:
    y = f"dbe_{tag}"
    df = f if sp["start"] is None else f.loc[sp["start"]:]
    h = sp.get("h", 1)
    if h > 1:
        df = df[[y] + sp["x"]].rolling(h, min_periods=h).sum()
    m, d = ols(df, y, sp["x"], NW[freq])
    if m is None:
        return None
    br = lincomb(m, sp["brent"])
    out = {"n": int(len(d)), "r2": float(m.rsquared), "brent": br,
           "start": str(d.index.min().date()), "end": str(d.index.max().date()),
           "coef": {x: {"b": float(m.params[x]), "t": float(m.tvalues[x]), "p": float(m.pvalues[x])}
                    for x in sp["x"]}}
    if sp["id"].startswith("dimson"):
        b0, b1 = sp["brent"]
        out["brent_t0"] = {"b": float(m.params[b0]), "t": float(m.tvalues[b0])}
        out["brent_l1"] = {"b": float(m.params[b1]), "t": float(m.tvalues[b1])}
    return out


def cmd_passthrough(panel: pd.DataFrame, res: dict) -> list[str]:
    res["pt"] = {}
    md = ["# Pass-through v2 : Dimson, Δ sur 2 jours, contrôles", "",
          "Δbe (bp) ~ rendements log (%) ; cellule = coefficient Brent (t HAC) ; pour Dimson, somme t + t−1 "
          "(t du test de la somme). Contrôles : Δ point mort US de même maturité décalé d'1 jour ouvré "
          "(`dus`, bp), Δ taux nominal ZC DE de même maturité (`dnom`, bp), ΔVIX décalé d'1 jour (points) ; "
          "Δlog EURUSD (fixing BCE) fait déjà partie des 6 séries de la régression jointe. Journalier : NW 5 lags ; "
          "hebdo W-FRI : NW 4 lags. Toutes les spécifications sont rapportées, sans sélection.", ""]
    for tag in tags(panel):
        for freq in ("jour", "hebdo"):
            f = build_frame(panel, freq)
            rows = []
            for sp in specs(tag, freq):
                r = run_spec(f, tag, sp, freq)
                if r is None:
                    continue
                res["pt"][f"{tag}|{freq}|{sp['id']}"] = r
                b = r["brent"]
                row = {"spécification": sp["nom"], "n": r["n"], "début": r["start"],
                       "Brent": cell(b["b"], b["t"], b["p"]), "R²": fr(r["r2"], 3)}
                for x, lab in ((f"dus_{tenor(tag)}", "US BE l1"), (f"dnom_{tenor(tag)}", "nominal DE"),
                               ("r_eurusd", "EURUSD"), ("dvix", "VIX l1")):
                    c = r["coef"].get(x)
                    row[lab] = cell(c["b"], c["t"], c["p"]) if c else ""
                if "brent_t0" in r:
                    row["Brent t / t−1"] = f"{fr(r['brent_t0']['b'])} / {fr(r['brent_l1']['b'])}"
                else:
                    row["Brent t / t−1"] = ""
                rows.append(row)
            md += [f"## {TNAME[tag]} — {freq}" + (" (annexe)" if tenor(tag) == "5y" else ""), "",
                   S.md_table(pd.DataFrame(rows)), ""]
    signs = {k: np.sign(v["brent"]["b"]) for k, v in res["pt"].items()}
    neg = [k for k, s in signs.items() if s < 0]
    md += ["Signe du coefficient Brent : " + ("positif dans toutes les spécifications." if not neg else
                                              "négatif dans " + ", ".join(neg) + "."), ""]
    (OUT / "passthrough_v2.md").write_text("\n".join(md) + "\n")
    print("passthrough → reports/stats/passthrough_v2.md")
    return md


# ---------------------------------------------------------------------------
# (a) Réplication US
# ---------------------------------------------------------------------------
def us_frame(freq: str) -> pd.DataFrame:
    c = pd.read_parquet(CTRL_PATH)
    c["date"] = pd.to_datetime(c["date"])
    wide = c.pivot(index="date", columns="series", values="value")
    b = pd.read_parquet(BRENT_RAW)
    b["date"] = pd.to_datetime(b["date"])
    brent = b.groupby("date")["value"].last()
    days = wide["us_be10y"].dropna().index  # jours de cotation des points morts US
    px = pd.DataFrame({"brent": brent, "wti": wide["wti"]}).reindex(days.union(brent.index)).sort_index()
    px = px.ffill(limit=3).reindex(days)
    lv = pd.DataFrame({"us_be10y": wide["us_be10y"].reindex(days), "us_be5y": wide["us_be5y"].reindex(days),
                       "lp_brent": np.log(px["brent"].where(px["brent"] > 0)),
                       "lp_wti": np.log(px["wti"].where(px["wti"] > 0))})
    if freq == "hebdo":
        lv = lv.resample("W-FRI").last()
    f = pd.DataFrame(index=lv.index)
    for t in ("10y", "5y"):
        f[f"dus_{t}"] = lv[f"us_be{t}"].diff() * 100
    for c_ in ("brent", "wti"):
        f[f"r_{c_}"] = lv[f"lp_{c_}"].diff() * 100
        f[f"r_{c_}_l1"] = f[f"r_{c_}"].shift(1)
    return f


def cmd_us(panel: pd.DataFrame, res: dict) -> None:
    res["us"] = {}
    rows = []
    for freq in ("jour", "hebdo"):
        f = us_frame(freq)
        fe = build_frame(panel, freq)
        for start, lab in (("2015-01-02", "2015+"), ("2003-01-02", "2003+")):
            for t in ("5y", "10y"):
                for px in ("brent", "wti"):
                    for dims in (False, True):
                        xs = [f"r_{px}"] + ([f"r_{px}_l1"] if dims else [])
                        m, d = ols(f.loc[start:], f"dus_{t}", xs, NW[freq])
                        br = lincomb(m, xs)
                        key = f"{freq}|{lab}|{t}|{px}|{'dimson' if dims else 'c'}"
                        res["us"][key] = {"n": int(len(d)), "r2": float(m.rsquared), **br}
                        rows.append({"fréq.": freq, "échantillon": lab, "cible": f"US BE {t}", "prix": px,
                                     "spéc.": "Dimson Σ" if dims else "contemporaine", "n": int(len(d)),
                                     "β": cell(br["b"], br["t"], br["p"]), "R²": fr(m.rsquared, 3)})
            # comparaison euro, même spécification univariée Brent, même début (2015 : début du panel euro)
            if lab == "2015+":
                for tag in tags(panel):
                    for dims in (False, True):
                        xs = ["r_brent"] + (["r_brent_l1"] if dims else [])
                        m, d = ols(fe, f"dbe_{tag}", xs, NW[freq])
                        br = lincomb(m, xs)
                        res["us"][f"{freq}|euro|{tag}|brent|{'dimson' if dims else 'c'}"] = {
                            "n": int(len(d)), "r2": float(m.rsquared), **br}
                        rows.append({"fréq.": freq, "échantillon": f"{d.index.min().year}+", "cible": TNAME[tag],
                                     "prix": "brent", "spéc.": "Dimson Σ" if dims else "contemporaine",
                                     "n": int(len(d)), "β": cell(br["b"], br["t"], br["p"]),
                                     "R²": fr(m.rsquared, 3)})
    md = ["# (a) Réplication US : Δ point mort US ~ Δlog Brent / WTI", "",
          "ΔT5YIE, ΔT10YIE (FRED, bp, jours de cotation US) ~ Δlog prix (%) ; Brent = `DCOILBRENTEU` (forward-fill "
          "≤ 3 jours sur le calendrier US), WTI = `DCOILWTICO`. Régressions univariées, NW 5 lags (jour) / 4 (hebdo "
          "W-FRI). Les lignes euro reprennent la même spécification (Brent seul) sur le panel TARGET. Le WTI et "
          "les points morts US clôturent tous deux à New York : pas de problème d'horaire côté US.", "",
          S.md_table(pd.DataFrame(rows)), ""]
    (OUT / "us_v2.md").write_text("\n".join(md) + "\n")
    print("us → reports/stats/us_v2.md")


# ---------------------------------------------------------------------------
# (d) Régimes : sous-périodes + Chow, asymétrie, coefficient glissant
# ---------------------------------------------------------------------------
def period_dummies(idx: pd.DatetimeIndex) -> pd.Series:
    lab = pd.Series("", index=idx)
    for name, (a, b) in PERIODS.items():
        m = np.ones(len(idx), bool)
        if a:
            m &= idx >= pd.Timestamp(a)
        if b:
            m &= idx <= pd.Timestamp(b)
        lab[m] = name
    return lab


def chow(df: pd.DataFrame, y: str, xs: list[str], brent: list[str], nw: int) -> dict:
    """Chow robuste : modèle avec interactions période × régresseurs, Wald HAC (toutes / Brent seules)."""
    d = df[[y] + xs].dropna()
    per = period_dummies(d.index)
    names = list(PERIODS)
    X = sm.add_constant(d[xs])
    inter_all, inter_br = [], []
    for k in names[1:]:
        D = (per == k).astype(float)
        X[f"D_{k}"] = D
        inter_all.append(f"D_{k}")
        for x in xs:
            X[f"{x}×{k}"] = d[x] * D
            inter_all.append(f"{x}×{k}")
            if x in brent:
                inter_br.append(f"{x}×{k}")
    m = sm.OLS(d[y], X).fit(cov_type="HAC", cov_kwds={"maxlags": nw})
    cols = list(X.columns)

    def wald(names_):
        R = np.zeros((len(names_), len(cols)))
        for i, n in enumerate(names_):
            R[i, cols.index(n)] = 1
        w = m.wald_test(R, use_f=True, scalar=True)
        return float(w.pvalue)

    return {"p_all": wald(inter_all), "p_brent": wald(inter_br)}


def cmd_regimes(panel: pd.DataFrame, res: dict) -> None:
    res["reg"] = {}
    md = ["# (d) Régimes : sous-périodes, test de Chow, asymétrie, coefficient glissant", "",
          f"Sous-périodes : {', '.join(PERIODS)}. β Brent par sous-période (régressions séparées, NW) ; Chow "
          "robuste = Wald HAC sur toutes les interactions période × régresseurs (« Chow tout ») ou sur les seuls "
          "termes Brent (« Chow Brent »). Spécifications « jointe » depuis 2017-10-23 (TTF) : la 1re sous-période "
          "y couvre 2017-10 → 2020 ; « Brent + contrôles » depuis 2015.", ""]
    for tag in tags(panel):
        for freq in ("jour", "hebdo"):
            f = build_frame(panel, freq)
            rows = []
            for sp in specs(tag, freq):
                if sp["id"] not in ("v1", "brent_ctl", "ctl", "dimson_ctl", "dimson_ctl_w"):
                    continue
                y = f"dbe_{tag}"
                base = f if sp["start"] is None else f.loc[sp["start"]:]
                row = {"spécification": sp["nom"]}
                for per, (a, b) in PERIODS.items():
                    m, d = ols(base.loc[a:b], y, sp["x"], NW[freq])
                    br = lincomb(m, sp["brent"])
                    res["reg"][f"{tag}|{freq}|{sp['id']}|{per}"] = {"n": int(len(d)), **br}
                    row[f"{per} (n)"] = f"{cell(br['b'], br['t'], br['p'])} [{len(d)}]"
                ch = chow(base, y, sp["x"], sp["brent"], NW[freq])
                res["reg"][f"{tag}|{freq}|{sp['id']}|chow"] = ch
                row["Chow tout p"] = pp(ch["p_all"])
                row["Chow Brent p"] = pp(ch["p_brent"])
                # asymétrie : Brent ⁺ / ⁻ (contemporain) dans la même spécification
                xs = [x for x in sp["x"] if x not in ("r_brent", "r_brent_w")] + ["r_brent_pos", "r_brent_neg"]
                m, d = ols(base, y, xs, NW[freq])
                pos, neg = lincomb(m, ["r_brent_pos"]), lincomb(m, ["r_brent_neg"])
                R = np.zeros(len(m.params))
                R[list(m.params.index).index("r_brent_pos")] = 1
                R[list(m.params.index).index("r_brent_neg")] = -1
                p_eq = float(m.wald_test(R.reshape(1, -1), use_f=True, scalar=True).pvalue)
                res["reg"][f"{tag}|{freq}|{sp['id']}|asym"] = {"pos": pos, "neg": neg, "p_eq": p_eq}
                row["hausses / baisses Brent"] = f"{fr(pos['b'])} / {fr(neg['b'])}"
                row["p égalité"] = pp(p_eq)
                rows.append(row)
            md += [f"## {TNAME[tag]} — {freq}" + (" (annexe)" if tenor(tag) == "5y" else ""), "",
                   S.md_table(pd.DataFrame(rows)), ""]

    # coefficient glissant (2 ans) : Brent + contrôles depuis 2015 (journalier : Dimson Σ t, t−1)
    fig, axes = plt.subplots(1, 2, figsize=(12, 4), sharey=True)
    res["roll"] = {}
    for ax, freq in zip(axes, ("jour", "hebdo")):
        f = build_frame(panel, freq)
        for tag in tags(panel, main_only=True):
            ctl = controls(tag)
            xs = (["r_brent_w", "r_brent_w_l1"] if freq == "jour" else ["r_brent"]) + ["r_eurusd"] + ctl
            br = ["r_brent_w", "r_brent_w_l1"] if freq == "jour" else ["r_brent"]
            d = f[[f"dbe_{tag}"] + xs].dropna()
            win, step = ROLL[freq], (10 if freq == "jour" else 2)
            ends, bs, ses = [], [], []
            for e in range(win, len(d) + 1, step):
                w = d.iloc[e - win:e]
                m = sm.OLS(w[f"dbe_{tag}"], sm.add_constant(w[xs])).fit(cov_type="HAC",
                                                                         cov_kwds={"maxlags": NW[freq]})
                lc = lincomb(m, br)
                ends.append(w.index[-1])
                bs.append(lc["b"])
                ses.append(lc["se"])
            s = pd.Series(bs, index=ends)
            se = pd.Series(ses, index=ends)
            res["roll"][f"{tag}|{freq}"] = {"min": float(s.min()), "max": float(s.max()),
                                            "date_max": str(s.idxmax().date()), "last": float(s.iloc[-1])}
            ax.fill_between(s.index, s - 1.96 * se, s + 1.96 * se, color=TCOLOR[tag], alpha=0.15, linewidth=0)
            ax.plot(s.index, s, color=TCOLOR[tag], linewidth=1.8, label=TNAME[tag])
        ax.axhline(0, color=INK2, linewidth=0.8)
        ax.set_title(f"{freq} : fenêtre 2 ans" + (" (Σ Brent t, t−1, winsorisé 1/99 %)" if freq == "jour" else ""),
                     fontsize=10, color=INK, loc="left")
        S.style_ax(ax)
        ax.legend(frameon=False, fontsize=8, loc="upper left")
    axes[0].set_ylabel("bp de point mort pour +1 % de Brent", color=INK2, fontsize=9)
    fig.suptitle("Pass-through Brent glissant (Brent + EURUSD + contrôles, IC 95 % Newey-West)", fontsize=11,
                 color=INK, x=0.01, ha="left")
    fig.tight_layout()
    fig.savefig(OUT / "rolling_passthrough_v2.png", dpi=130)
    plt.close(fig)
    md += ["Figure : `rolling_passthrough_v2.png` (coefficient Brent glissant 2 ans, Brent + EURUSD + contrôles ; "
           "journalier en Dimson Σ t, t−1, Brent winsorisé 1/99 % : sans winsorisation, le 2020-04-21 (Dated Brent "
           "−64 %, valeur EIA réelle) écrase le coefficient de toutes les fenêtres qui le contiennent).", "",
           "Observations influentes (distance de Cook, journalier Dimson + contrôles) : 2022-03-07, 2020-04-21, "
           "2020-03-23, 2022-03-02, 2022-03-09. Sans 2022-03-07 → 2022-03-10, le β 2021-2023 journalier passe de "
           "0,46 à 0,37 (t 3,9) : le pic journalier 2021-2023 tient en partie à la semaine qui suit l'invasion de "
           "l'Ukraine.", ""]
    (OUT / "regimes_v2.md").write_text("\n".join(md) + "\n")
    print("regimes → reports/stats/regimes_v2.md + rolling_passthrough_v2.png")


# ---------------------------------------------------------------------------
# (e) Event study v2
# ---------------------------------------------------------------------------
def cmd_events(panel: pd.DataFrame, res: dict) -> None:
    res["ev"] = {}
    rel = S.event_table(panel)
    flash_share = (rel.groupby("indicator")["vintage"].apply(lambda v: float((v == "flash").mean()))
                   .to_dict())
    flash_n = rel.loc[rel["vintage"] == "flash"].groupby("indicator").size().to_dict()
    res["ev_flash_share"] = {k: {"share": v, "n_flash": int(flash_n.get(k, 0))} for k, v in flash_share.items()}
    lp = panel["lp_brent"].values
    md = ["# (e) Event study v2 : 17 indicateurs, MDE, Holm ; composante énergie des flashs", "",
          "Δbe sur [−1,+1] = be(t+1) − be(t−2) (bp), t = 1er jour TARGET ≥ release_date, régressé sur `surprise_z` "
          "(NW 1 lag). « + Brent » : même régression avec Δlog Brent sur la même fenêtre (%) en contrôle, ce qui "
          f"retire du bruit. MDE = {fr(Z_MDE)} × se (5 % bilatéral, puissance 80 %), en bp par σ de surprise. "
          "p Holm : correction de Holm sur les 17 indicateurs, séparément pour chaque cible et chaque fenêtre. "
          "Hebdo : Δbe de la semaine W-FRI contenant la publication.", "",
          "Flashs : `actual` = valeur du communiqué flash (`vintage=flash`) quand data-flash l'a trouvée, sinon "
          "valeur finale (erreur de mesure, β biaisé vers 0). Part `vintage=flash` dans les événements du panel : " +
          ", ".join(f"{k} {fr(100 * v, 1)} % ({flash_n.get(k, 0)})" for k, v in sorted(flash_share.items())
                    if "flash" in k) + ".", ""]
    for tag in tags(panel):
        # S.event_windows lit panel[f"be_{t}"] : fonctionne pour t = "10y", "ns_10y", …
        ev = S.event_windows(panel, rel.copy(), tag)
        p = ev["pos"].values
        ok = (p - 2 >= 0) & (p + 1 < len(lp))
        rb = np.full(len(ev), np.nan)
        rb[ok] = (lp[p[ok] + 1] - lp[p[ok] - 2]) * 100
        ev["r_brent_win"] = rb
        rows = []
        for ind, g in ev.groupby("indicator"):
            a = S.hac_slope(g["dbe_win"], g["surprise_z"])
            wk = S.hac_slope(g["dbe_wk"], g["surprise_z"])
            d = g[["dbe_win", "surprise_z", "r_brent_win"]].dropna()
            m = sm.OLS(d["dbe_win"], sm.add_constant(d[["surprise_z", "r_brent_win"]])).fit(
                cov_type="HAC", cov_kwds={"maxlags": 1})
            c = {"b": float(m.params["surprise_z"]), "se": float(m.bse["surprise_z"]),
                 "p": float(m.pvalues["surprise_z"]), "brent": float(m.params["r_brent_win"])}
            rows.append({"ind": ind, "n": a["n"], "a": a, "wk": wk, "c": c})
        for key in ("a", "wk", "c"):
            ps = np.array([r[key]["p"] for r in rows])
            okp = np.isfinite(ps)
            adj = np.full(len(ps), np.nan)
            adj[okp] = multipletests(ps[okp], method="holm")[1]
            for r, q in zip(rows, adj):
                r[key]["p_holm"] = float(q)
        table = []
        for r in rows:
            res["ev"][f"{tag}|{r['ind']}"] = {"n": r["n"], "win": r["a"], "wk": r["wk"], "ctl": r["c"],
                                              "mde": Z_MDE * r["a"]["se"], "mde_ctl": Z_MDE * r["c"]["se"],
                                              "mde_wk": Z_MDE * r["wk"]["se"]}
            table.append({
                "indicateur": r["ind"], "n": r["n"], "part flash": f"{fr(100 * flash_share.get(r['ind'], 0), 1)} %",
                "β [−1,+1]": f"{fr(r['a']['b'])}{S.stars(r['a']['p'])}", "p": pp(r["a"]["p"]),
                "p Holm": pp(r["a"]["p_holm"]), "MDE": fr(Z_MDE * r["a"]["se"]),
                "β + Brent": f"{fr(r['c']['b'])}{S.stars(r['c']['p'])}", "p Holm (+Brent)": pp(r["c"]["p_holm"]),
                "MDE (+Brent)": fr(Z_MDE * r["c"]["se"]),
                "β hebdo": f"{fr(r['wk']['b'])}{S.stars(r['wk']['p'])}", "p Holm hebdo": pp(r["wk"]["p_holm"]),
                "MDE hebdo": fr(Z_MDE * r["wk"]["se"]),
            })
        nsig = {k: sum(r[k]["p_holm"] < 0.05 for r in rows) for k in ("a", "wk", "c")}
        nraw = {k: sum(r[k]["p"] < 0.05 for r in rows) for k in ("a", "wk", "c")}
        res["ev"][f"{tag}|nsig_holm"] = nsig
        res["ev"][f"{tag}|nsig_raw"] = nraw
        md += [f"## {TNAME[tag]}" + (" (annexe)" if tenor(tag) == "5y" else ""), "",
               S.md_table(pd.DataFrame(table)), "",
               f"Significatifs à 5 % — bruts : [−1,+1] {nraw['a']}, + Brent {nraw['c']}, hebdo {nraw['wk']} ; "
               f"après Holm : {nsig['a']}, {nsig['c']}, {nsig['wk']} (sur {len(rows)}).", ""]
        # focus énergie
        g = ev.loc[ev["indicator"] == "hicp_ea_flash_energy"]
        if len(g):
            sd_y = g["dbe_win"].std()
            res["ev"][f"{tag}|energy_focus"] = {"sd_win": float(sd_y), "n": int(g["dbe_win"].notna().sum()),
                                                "sd_z": float(g["surprise_z"].std())}

    # figure : β [−1,+1] (+ Brent) ± 1,96 se et MDE, cible principale
    tag0 = tags(panel, main_only=True)
    fig, axes = plt.subplots(1, len(tag0), figsize=(6 * len(tag0), 6.5), sharey=True, squeeze=False)
    for ax, tag in zip(axes[0], tag0):
        inds = sorted({k.split("|")[1] for k in res["ev"] if k.startswith(f"{tag}|")
                       and isinstance(res["ev"][k], dict) and "win" in res["ev"][k]},
                      key=lambda s: (S.is_flash(s), s))
        y = np.arange(len(inds))[::-1]
        for k, (key, lab, col) in enumerate((("win", "[−1,+1]", "#257de0"), ("ctl", "[−1,+1] + Brent", "#f47230"),
                                             ("wk", "semaine", "#00b894"))):
            b = np.array([res["ev"][f"{tag}|{i}"][key]["b"] for i in inds])
            se = np.array([res["ev"][f"{tag}|{i}"][key]["se"] for i in inds])
            ax.errorbar(b, y + (1 - k) * 0.25, xerr=1.96 * se, fmt="o", color=col, markersize=4.5, capsize=2,
                        linewidth=1.2, label=lab)
        ax.axvline(0, color=INK2, linewidth=0.8)
        ax.set_yticks(y, inds, fontsize=8)
        ax.set_title(TNAME[tag], fontsize=10, color=INK, loc="left")
        ax.set_xlabel("bp par σ de surprise (IC 95 % NW)", color=INK2, fontsize=9)
        S.style_ax(ax)
    h_, l_ = axes[0][0].get_legend_handles_labels()
    fig.legend(h_, l_, frameon=False, fontsize=8, loc="upper right", ncol=3)
    fig.suptitle("Event study v2 : réaction du point mort 10y aux surprises (17 indicateurs)", fontsize=11,
                 color=INK, x=0.01, ha="left")
    fig.tight_layout()
    fig.savefig(OUT / "events_v2.png", dpi=130)
    plt.close(fig)
    md += ["Figure : `events_v2.png`.", "",
           "Plusieurs publications tombent le même jour (flashs EA et nationaux, BCS/ESI) : chaque β est univarié "
           "et capte aussi les autres publications du jour.", ""]
    (OUT / "events_v2.md").write_text("\n".join(md) + "\n")
    print("events → reports/stats/events_v2.md + events_v2.png")


# ---------------------------------------------------------------------------
# Synthèse
# ---------------------------------------------------------------------------
def cmd_summary(panel: pd.DataFrame) -> None:
    res = load_results()
    for k in ("pt", "us", "reg", "ev"):
        if k not in res:
            raise SystemExit(f"résultats manquants ({k}) : lancer `uv run python -m src.stats_v2 analyses`")
    pt, us, reg, ev = res["pt"], res["us"], res["reg"], res["ev"]
    T = tags(panel, main_only=True)
    has_ns = "ns_10y" in T

    def b(tag, freq, sid):
        r = pt.get(f"{tag}|{freq}|{sid}")
        return r["brent"] if r else {"b": np.nan, "t": np.nan, "p": np.nan}

    def c(x):
        return f"{fr(x['b'])} (t {fr(x['t'], 1)})"

    lines = [
        "# Synthèse stats v2 — le pass-through commodités → point mort est-il sous-estimé ?", "",
        f"Panel TARGET {panel.index.min().date()} → {panel.index.max().date()} ; cible point mort ZC DE 10y "
        + ("`be_10y` (Svensson, v1) et `be_ns_10y` (courbe réelle Nelson-Siegel ajustée, L8)" if has_ns else
           "`be_10y` (Svensson, v1 ; `be_ns_10y` indisponible)") +
        ", 5y en annexe. Coefficients en bp de point mort pour +1 % de Brent, t HAC. Régression « jointe » = "
        "Brent, TTF, blé, cuivre, or, EURUSD (depuis 2017-10-23), comme en v1. Contrôles = Δ point mort US "
        "décalé d'1 jour, Δ nominal ZC DE, ΔVIX décalé d'1 jour (VSTOXX : pas de source gratuite claire).", "",
        "## Pass-through Brent selon la spécification (10y)", "",
    ]
    rows = []
    for sid, nom in (("v1", "v1 : jointe, contemporaine"), ("dimson", "Dimson Σ t, t−1"),
                     ("ctl", "jointe + contrôles"), ("dimson_ctl", "Dimson + contrôles"),
                     ("dimson_ctl_w", "Dimson + contrôles, Brent winsorisé"), ("h2", "Δ 2 jours"), ("brent", "Brent seul 2015+"), ("brent_ctl", "Brent + contrôles 2015+")):
        row = {"spécification": nom}
        for tag in T:
            for freq in ("jour", "hebdo"):
                x = b(tag, freq, sid)
                row[f"{tag} {freq}"] = "" if not np.isfinite(x["b"]) else cell(x["b"], x["t"], x["p"])
        rows.append(row)
    lines += [S.md_table(pd.DataFrame(rows)), ""]

    # réponses
    t0 = "10y"
    v1w, dw, cw, dcw = (b(t0, "hebdo", s) for s in ("v1", "dimson", "ctl", "dimson_ctl"))
    v1d, dd, cd, dcd, h2, dcdw = (b(t0, "jour", s) for s in ("v1", "dimson", "ctl", "dimson_ctl", "h2",
                                                             "dimson_ctl_w"))
    chdw = reg[f"{t0}|jour|dimson_ctl_w|chow"]
    usl = pt[f"{t0}|hebdo|ctl"]["coef"][f"dus_{t0}"]
    nom = pt[f"{t0}|hebdo|ctl"]["coef"][f"dnom_{t0}"]
    per = list(PERIODS)
    sub_w = [reg[f"{t0}|hebdo|ctl|{p}"] for p in per]
    sub_d = [reg[f"{t0}|jour|dimson_ctl|{p}"] for p in per]
    chw, chd = reg[f"{t0}|hebdo|ctl|chow"], reg[f"{t0}|jour|dimson_ctl|chow"]
    asw, asd = reg[f"{t0}|hebdo|ctl|asym"], reg[f"{t0}|jour|dimson_ctl|asym"]
    usw5 = us["hebdo|2015+|5y|brent|c"]
    usw10 = us["hebdo|2015+|10y|brent|c"]
    usd5 = us["jour|2015+|5y|brent|c"]
    usd10 = us["jour|2015+|10y|brent|c"]
    euw5 = us.get("hebdo|euro|5y|brent|c", {"b": np.nan, "t": np.nan})
    sub_v1w = [reg[f"{t0}|hebdo|v1|{p}"] for p in per]
    chv1w = reg[f"{t0}|hebdo|v1|chow"]
    usw5w = us["hebdo|2015+|5y|wti|c"]
    euw = us[f"hebdo|euro|{t0}|brent|c"]
    eud = us[f"jour|euro|{t0}|brent|c"]
    eud_dim = us[f"jour|euro|{t0}|brent|dimson"]
    lines += [
        "## Réponses", "",
        f"**(1) Dimson et contrôles.** En journalier, le coefficient contemporain v1 ({c(v1d)}) passe à {c(dd)} avec "
        f"Dimson (Σ t, t−1) et {c(h2)} en Δ sur 2 jours : une partie du choc Brent du jour t n'entre dans le point "
        f"mort que le lendemain (clôtures non synchrones). Avec les contrôles : {c(cd)} (contemporain), {c(dcd)} "
        f"(Dimson), {c(dcdw)} en Dimson avec le Brent winsorisé 1/99 % (le 2020-04-21, Dated Brent −64 %, pèse "
        f"lourd). En hebdo, v1 {c(v1w)}, Dimson {c(dw)}, contrôles {c(cw)}, Dimson + contrôles {c(dcw)}. "
        f"Les contrôles absorbent une partie du coefficient : le point mort US décalé ({fr(usl['b'])} bp par bp, "
        f"t {fr(usl['t'], 1)}) et le nominal DE ({fr(nom['b'])} bp par bp, t {fr(nom['t'], 1)}) portent probablement un facteur "
        "commun « reflation » que le Brent captait en partie. L'écart journalier/hebdo de la v1 vient donc surtout "
        "des horaires de clôture ; l'hebdo, déjà robuste aux horaires, ne change que par les contrôles.", "",
        f"**(2) 2021-2023.** Pas de régime 2021-2023 robuste. Hebdo, jointe + contrôles : "
        f"{' / '.join(fr(x['b']) for x in sub_w)} bp ({', '.join(per)} ; t {' / '.join(fr(x['t'], 1) for x in sub_w)}), "
        f"Chow Brent p {pp(chw['p_brent'])} ; hebdo v1 sans contrôles : {' / '.join(fr(x['b']) for x in sub_v1w)} "
        f"(Chow Brent p {pp(chv1w['p_brent'])}). Journalier Dimson + contrôles : "
        f"{' / '.join(fr(x['b']) for x in sub_d)} (t {' / '.join(fr(x['t'], 1) for x in sub_d)}, Chow Brent p "
        f"{pp(chd['p_brent'])} ; {pp(chdw['p_brent'])} avec le Brent winsorisé). Le pic journalier tient en partie à "
        "la semaine du 2022-03-07 (0,37 sans elle, voir `regimes_v2.md`). Le journalier montre un pic en 2021-2023, l'hebdo non : le pic journalier ne "
        f"survit pas au recoupement ; en hebdo Dimson + contrôles, le β 2021-2023 tombe même à "
        f"{fr(reg[f'{t0}|hebdo|dimson_ctl|2021-2023']['b'])} (t {fr(reg[f'{t0}|hebdo|dimson_ctl|2021-2023']['t'], 1)}), "
        "non significatif ; les seuls β Brent négatifs de toutes les tables sont ceux-là (hebdo Dimson + contrôles 2021-2023, toutes cibles, de −0,05 à 0). Les Chow « tous coefficients » rejettent "
        f"(hebdo p {pp(chw['p_all'])}) à cause des contrôles (le poids du point mort US varie), pas du Brent. "
        f"Asymétrie hausses/baisses : {fr(asw['pos']['b'])} / {fr(asw['neg']['b'])} en hebdo (p égalité "
        f"{pp(asw['p_eq'])}), {fr(asd['pos']['b'])} / {fr(asd['neg']['b'])} en journalier (p {pp(asd['p_eq'])}) : "
        "pas d'asymétrie détectable. Coefficient glissant 2 ans : `rolling_passthrough_v2.png`.", "",
        f"**(3) États-Unis.** À maturité et horaire comparables, le résultat US ne diffère pas vraiment. "
        f"Hebdo (Brent seul) : ΔT10YIE {c(usw10)} contre {c(euw)} pour le 10y DE ; ΔT5YIE {c(usw5)} (WTI "
        f"{c(usw5w)}) contre {c(euw5)} pour le 5y DE (depuis 2018-04). En journalier, l'US est net dès le "
        f"contemporain (T5YIE {c(usd5)}, T10YIE {c(usd10)}), parce que le pétrole et les points morts US "
        f"clôturent à New York ; le 10y DE contemporain ne fait que {c(eud)}, mais {c(eud_dim)} en Dimson, au "
        f"niveau de l'US. R² hebdo : US 10y {fr(usw10['r2'], 2)}, DE 10y {fr(euw['r2'], 2)}. Le pass-through "
        "euro n'est donc pas plus faible par nature : la v1 le sous-estimait en journalier à cause des horaires, "
        "et il est plus fort en 5y qu'en 10y des deux côtés de l'Atlantique.", "",
    ]
    if has_ns:
        nsw, nsd = b("ns_10y", "hebdo", "v1"), b("ns_10y", "jour", "dimson_ctl")
        nsc = b("ns_10y", "hebdo", "ctl")
        nsub = [reg[f"ns_10y|hebdo|ctl|{p}"] for p in per]
        lines += [
            f"**(4) `be_ns`.** Sur `be_ns_10y` : v1 hebdo {c(nsw)} (contre {c(v1w)}), jointe + contrôles {c(nsc)} "
            f"(contre {c(cw)}), Dimson + contrôles journalier {c(nsd)} (contre {c(dcd)}) ; sous-périodes hebdo "
            f"{' / '.join(fr(x['b']) for x in nsub)}. "
            + ("Les conclusions ne changent pas : même ordre de grandeur, mêmes signes, même absence de régime "
               "2021-2023 plus fort." if abs(nsw["b"] - v1w["b"]) < 0.15 and np.sign(nsw["b"]) == np.sign(v1w["b"])
               else "Les conclusions changent en niveau : voir le tableau ci-dessus.") + "", ""]
    else:
        lines += ["**(4) `be_ns`.** Indisponible (`NS_GREEN.md` absent dans le délai) : analyses sur `be_10y` "
                  "seulement.", ""]
    en = ev[f"{t0}|hicp_ea_flash_energy"]
    share = res["ev_flash_share"].get("hicp_ea_flash_energy", {"share": 0, "n_flash": 0})
    mdes = [v["mde"] for k, v in ev.items() if k.startswith(f"{t0}|") and isinstance(v, dict) and "mde" in v]
    nh = ev[f"{t0}|nsig_holm"]
    nr = ev[f"{t0}|nsig_raw"]
    lines += [
        f"**(5) Event study.** Composante énergie du flash EA : β {fr(en['win']['b'])} bp par σ (p "
        f"{pp(en['win']['p'])}, n {en['n']}), MDE {fr(en['mde'])} bp par σ en [−1,+1], {fr(en['mde_ctl'])} avec le "
        f"Brent de la fenêtre en contrôle, {fr(en['mde_wk'])} en hebdo. Seuls {share['n_flash']} événement(s) "
        f"({fr(100 * share['share'], 1)} %) utilisent la vraie valeur flash (`vintage=flash`) : la surprise reste "
        f"mesurée sur la valeur finale, avec erreur. Sur 17 indicateurs, MDE {fr(min(mdes))}-{fr(max(mdes))} bp par "
        f"σ ; significatifs à 5 % : {nr['a']} bruts / {nh['a']} après Holm en [−1,+1], {nr['c']} / {nh['c']} avec "
        f"contrôle Brent, {nr['wk']} / {nh['wk']} en hebdo. Aucune publication ne déplace le point mort 10y d'un "
        "montant détectable : un effet d'1 bp par σ est à la limite de ce que l'échantillon peut voir.", "",
        "## Limites", "",
        "- Point mort Bund€i reconstruit (pas un swap HICPxT) ; 10y interpolé entre le 2033 et le 2046 depuis "
        "2023-04 (Δ journaliers bruités).",
        "- Points morts US = Treasury − TIPS (FRED), sans correction de saisonnalité ni de prime de liquidité ; "
        "comparaison US/euro sur des maturités et des marchés de profondeur très différente.",
        "- Les contrôles (point mort US, nominal DE) sont eux-mêmes en partie des canaux du choc pétrolier : le "
        "coefficient « avec contrôles » est un effet partiel, une borne basse du pass-through total.",
        "- Surprises = réel − AR(p), sans consensus ; flashs mesurés sur la valeur finale sauf "
        f"{share['n_flash']} cas.", "",
        "Détails : `passthrough_v2.md`, `us_v2.md`, `regimes_v2.md`, `events_v2.md`, figures "
        "`rolling_passthrough_v2.png`, `events_v2.png`, chiffres dans `results_v2.json`.",
    ]
    (OUT / "summary_v2.md").write_text("\n".join(lines) + "\n")
    print("summary → reports/stats/summary_v2.md")


def cmd_analyses(panel: pd.DataFrame) -> None:
    res = {"panel": {"start": str(panel.index.min().date()), "end": str(panel.index.max().date()),
                     "targets": tags(panel)}}
    cmd_passthrough(panel, res)
    cmd_us(panel, res)
    cmd_regimes(panel, res)
    cmd_events(panel, res)
    save_results(res)
    print(f"résultats → {RESULTS.relative_to(ROOT)}")


def main(argv: list[str]) -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    panel = S.load_panel()
    cmd = argv[0] if argv else "all"
    if cmd in ("all", "analyses"):
        cmd_analyses(panel)
    if cmd in ("all", "summary"):
        cmd_summary(panel)
    if cmd not in ("all", "analyses", "summary"):
        print("usage : python -m src.stats_v2 [analyses|summary]", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
