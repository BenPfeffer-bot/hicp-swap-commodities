"""Valeur relative Bund : écart de chaque titre fédéral à la courbe du jour, z-score, carry/roll 3 mois, trades de courbe,
backtest de retour à la moyenne. Données publiques Bundesbank uniquement.

Formes :
- brut  `data/raw/egb/bbssy_bunds.parquet` : date, isin, title, item (KCP prix clean | KDP prix sale | REN
  rendement ISMA %), value
- titres `bonds(raw)` : date, isin, coupon (%), maturity, green, clean, dirty (NaN avant 2022-06), ren
- panneau `rv(bonds, sv)` : + years, yield, model (%), resid_bp (coté − courbe du jour : > 0 = bon marché), z,
  carry_bp, roll_bp (gain en bp de rendement d'un titre détenu 3 mois, financé au taux zéro 3 mois, courbe inchangée)
- trades `trades(sv)` : date, trade, value_bp (sur taux zéro), z, carry_bp, roll_bp (pour la position gagnante si value monte)
Sources, choix de courbe et limites : `docs/assumptions.md`, section « Valeur relative Bund ».
Usage : python -m src.bund_rv {fetch|build|screen|backtest [--costs | --hedged [--track]]}
        (après `python -m src.breakeven fetch`)
"""
from __future__ import annotations

import sys

import numpy as np
import pandas as pd
import requests

from src import breakeven as B
from src import egb as E

RAW = E.RAW_DIR / "bbssy_bunds.parquet"
PANEL = B.ROOT / "data" / "processed" / "bund_rv.parquet"
TRADES_OUT = B.ROOT / "data" / "processed" / "bund_rv_trades.parquet"
SNAPSHOT = "bund_rv_observations.csv"
START = "2015-01-02"   # règlement T+2 depuis 2014-10 ; avant, moins de 30 titres dans BBSSY
# Fixés avant tout résultat : fenêtre du z-score, seuil d'entrée, plafond de détention (observations), horizon carry.
W, Z_IN, N_MAX, H = 60, 2.0, 20, 0.25
BAD = 1e-4             # écart toléré (1 bp) entre rendement recalculé du prix et rendement publié ; au-delà, cotation rejetée
TENORS = (2, 5, 10, 30)
TRADES = {"2s10s": {10: 1, 2: -1}, "5s30s": {30: 1, 5: -1}, "2s5s10s": {5: 2, 2: -1, 10: -1}}


# ---------------------------------------------------------------- titres
def titles(raw: pd.DataFrame) -> pd.DataFrame:
    """isin, coupon, year (échéance), green, depuis le libellé « ISIN / Kurs / 1,800 / Anl.v.2022 (2053) » ;
    sans les rendements « jüngste » (ISIN 000000WT…) ni les indexés."""
    t = raw.drop_duplicates("isin")[["isin", "title"]]
    t = t[~t["isin"].str.startswith("000000") & ~t["title"].str.contains("Inflationsindex")]
    year = t["title"].str.findall(r"\((\d{2}|\d{4})\)").str[-1].astype(int)
    return pd.DataFrame({"isin": t["isin"], "coupon": t["title"].str.split("/").str[2].str.strip().str.replace(",", ".")
                         .astype(float), "year": year.where(year > 100, 2000 + year),
                         "green": t["title"].str.contains("grün", case=False)}).reset_index(drop=True)


def coupon_dates(mat: pd.Timestamp) -> np.ndarray:
    # shortcut: une échéance un 29 février lèverait ValueError ; aucun titre fédéral n'en a.
    return np.array([f"{mat.year - k:04d}-{mat.month:02d}-{mat.day:02d}" for k in range(60, -1, -1)], dtype="datetime64[D]")


def flows(c: float, cd: np.ndarray, s: pd.Timestamp):
    """Comme B.cashflows, sur des dates de coupon précalculées : (t act/365.25, flux, coupon couru, exposants ISMA)."""
    s = np.datetime64(s.date())
    i = np.searchsorted(cd, s, side="right")
    days = (cd[i:] - s).astype(float)
    period = float((cd[i] - cd[i - 1]).astype(float))
    cf = np.full(len(days), float(c))
    cf[-1] += 100.0
    return days / 365.25, cf, c * (period - days[0]) / period, days[0] / period + np.arange(len(days))


def _yield(cf: np.ndarray, e: np.ndarray, dirty: float, y: float) -> float:
    """Rendement ISMA (décimal) du prix sale, Newton depuis y (écart attendu de quelques bp)."""
    with np.errstate(invalid="ignore"):  # cotation aberrante : NaN, rejetée par l'appelant
        for _ in range(4):
            d = (1 + y) ** -e
            y += ((cf * d).sum() - dirty) * (1 + y) / (e * cf * d).sum()
    return y


def infer_maturity(c: float, year: int, q: pd.DataFrame, accrued: bool) -> pd.Timestamp:
    """BBSSY ne donne que l'année d'échéance. Jour retenu sur les cotations q (date, clean, dirty, ren), erreur médiane :
    accrued -> celui qui redonne le coupon couru publié (dirty − clean), à n'utiliser qu'après un détachement de coupon ;
    sinon -> le rendement publié depuis le prix, 1er coupon corrigé du couru publié s'il est connu (moins net)."""
    s = [B._settle(d) for d in q["date"]]
    days = [m for m in pd.date_range(f"{year}-01-01", f"{year}-12-31") if (m.month, m.day) != (2, 29) and m > max(s)]
    err = []
    for m in days:
        cd = coupon_dates(m)
        e = []
        for si, clean, dirty, ren in zip(s, q["clean"], q["dirty"], q["ren"]):
            _, cf, ai, x = flows(c, cd, si)
            adj = 0.0 if np.isnan(dirty) else dirty - clean - ai
            cf[0] += adj
            e.append(abs(adj) if accrued else abs(_yield(cf, x, clean + ai + adj, ren / 100) - ren / 100))
        err.append(np.median(e))
    return days[int(np.argmin(err))]


def bonds(raw: pd.DataFrame) -> pd.DataFrame:
    meta = titles(raw)
    w = raw.pivot_table(index=["date", "isin"], columns="item", values="value").reset_index()
    w = w.dropna(subset=["KCP", "REN"]).rename(columns={"KCP": "clean", "KDP": "dirty", "REN": "ren"})
    w = w.merge(meta, on="isin").sort_values("date")
    mats = {}
    for (isin, c, year), g in w.groupby(["isin", "coupon", "year"]):
        g = g[g["date"] < pd.Timestamp(year, 1, 1)]  # année d'échéance écartée : cotations parfois aberrantes
        regular = g[((g["dirty"] - g["clean"]).diff() < 0).cumsum() > 0]  # après le 1er détachement de coupon vu
        # rendement : rien à moins d'un an de l'échéance, où la convention BBSSY s'écarte de l'ISMA
        q = regular if c > 0 and not regular.empty else g[g["date"] < pd.Timestamp(year - 1, 1, 1)]
        if not q.empty:
            mats[isin] = infer_maturity(c, year, q.tail(15), accrued=q is regular)
    w["maturity"] = w["isin"].map(mats)
    w = w.dropna(subset=["maturity"])
    return w[["date", "isin", "coupon", "maturity", "green", "clean", "dirty", "ren"]].sort_values(["isin", "date"],
                                                                                                    ignore_index=True)


# ---------------------------------------------------------------- écart à la courbe, carry, roll
def zscore(x: pd.Series) -> pd.Series:
    """(x − moyenne) / écart-type sur les W dernières observations valides, celle du jour comprise : rien après t.
    Une cotation rejetée (NaN) compte comme absente."""
    v = x.dropna()
    r = v.rolling(W)
    return ((v - r.mean()) / r.std()).reindex(x.index)


def _row(c, cd, d, clean, dirty, ren, par):
    s = B._settle(d)
    t, cf, ai, e = flows(c, cd, s)
    # 1re période irrégulière (nouvelle émission) : le couru publié diffère du couru régulier d'autant que le 1er coupon.
    adj = 0.0 if np.isnan(dirty) else dirty - clean - ai
    cf[0] += adj
    dirty = clean + ai + adj
    y = _yield(cf, e, dirty, ren / 100)
    if not abs(y - ren / 100) < BAD:
        return t[-1], np.nan, np.nan, np.nan, np.nan, np.nan
    z = lambda u: B.svensson(par, u) / 100  # noqa: E731
    ym = _yield(cf, e, (cf * np.exp(-z(t) * t)).sum(), y)
    s2 = s + pd.DateOffset(months=3)
    h = (s2 - s).days / 365.25
    r = z(np.array([h]))[0]  # shortcut: zéro Bund 3 mois comme taux de pension (GC) ; pas de spécialités de repo.
    paid = t <= h
    fwd = dirty * np.exp(r * h) - (cf[paid] * np.exp(r * (h - t[paid]))).sum()
    t2, cf2, _, e2 = flows(c, cd, s2)
    if len(cf2) == len(cf):
        cf2[0] += adj
    yf = _yield(cf2, e2, fwd, y)
    ym2 = _yield(cf2, e2, (cf2 * np.exp(-z(t2) * t2)).sum(), ym)
    return t[-1], 100 * y, 100 * ym, 1e4 * (y - ym), 1e4 * (yf - y), 1e4 * (ym - ym2)


def rv(bonds: pd.DataFrame, sv: pd.DataFrame) -> pd.DataFrame:
    """Par titre et par jour (titres à plus d'un an) : écart en bp à la courbe Svensson Bundesbank du jour décalée de
    la médiane des écarts du jour, z-score, carry et roll 3 mois. Cotation dont le prix ne redonne pas le rendement
    publié à 1 bp près : NaN."""
    par = dict(zip(sv["date"], sv[B.SV_COLS].to_numpy(dtype=float)))
    b = bonds[bonds["date"].isin(par) & (bonds["maturity"] > bonds["date"] + pd.DateOffset(years=1))]
    b = b.sort_values(["isin", "date"], ignore_index=True)
    cds = {m: coupon_dates(m) for m in b["maturity"].unique()}
    out = [_row(r.coupon, cds[r.maturity], r.date, r.clean, r.dirty, r.ren, par[r.date]) for r in b.itertuples()]
    res = pd.DataFrame(out, columns=["years", "yield", "model", "resid_bp", "carry_bp", "roll_bp"], index=b.index)
    res = b.join(res)
    # Niveau du jour : la courbe Bundesbank passe de 3 à 5 bp au-dessus de ces cotations depuis 2022 ; un décalage
    # parallèle par date (médiane des écarts) le retire. Reste un effet coupon (bas coupons chers), voir assumptions.
    shift = res.groupby("date")["resid_bp"].transform("median")
    res["resid_bp"] -= shift
    res["model"] += shift / 100
    res.insert(res.columns.get_loc("carry_bp"), "z", res.groupby("isin")["resid_bp"].transform(zscore))
    return res


def trades(sv: pd.DataFrame) -> pd.DataFrame:
    """2s10s, 5s30s, 2s5s10s sur taux zéro Svensson (bp). Carry/roll 3 mois de la position qui gagne si value monte
    (DV01 neutre) : − Σ poids × (roll + carry) des points, avec roll = z(T) − z(T−h), carry = (z(T) − z(h))·h/(T−h)."""
    T = np.array(TENORS, dtype=float)
    rows = []
    for d, p in zip(sv["date"], sv[B.SV_COLS].to_numpy(dtype=float)):
        z, zh, r = B.svensson(p, T), B.svensson(p, T - H), B.svensson(p, np.array([H]))[0]
        roll, carry = dict(zip(TENORS, z - zh)), dict(zip(TENORS, (z - r) * H / (T - H)))
        z = dict(zip(TENORS, z))
        for name, w in TRADES.items():
            rows.append((d, name, 100 * sum(k * z[t] for t, k in w.items()),
                         -100 * sum(k * carry[t] for t, k in w.items()), -100 * sum(k * roll[t] for t, k in w.items())))
    df = pd.DataFrame(rows, columns=["date", "trade", "value_bp", "carry_bp", "roll_bp"])
    df.insert(3, "z", df.groupby("trade")["value_bp"].transform(zscore))
    return df


# ---------------------------------------------------------------- backtest
def backtest(x: pd.Series, z: pd.Series, delay: int = 0) -> list[tuple]:
    """Règle : |z| > Z_IN à la clôture t -> position −signe(z) sur x à l'observation suivante ; sortie à l'observation qui
    suit le premier changement de signe de z (ou z NaN), ou N_MAX observations après l'entrée. Trade encore ouvert en fin
    d'échantillon : écarté. delay (diagnostic) : entrée retardée d'autant d'observations, sortie comptée depuis elle.
    Retour : (signal, entrée, sortie, sens, gain en bp de x)."""
    xv, zv, d = x.to_numpy(dtype=float), z.to_numpy(dtype=float), x.index
    out, i, n = [], 0, len(xv)
    while i < n - 1:
        if not abs(zv[i]) > Z_IN:
            i += 1
            continue
        side, a = -np.sign(zv[i]), i + 1 + delay
        e = a + N_MAX
        for j in range(a, min(a + N_MAX, n)):
            if np.sign(zv[j]) != np.sign(zv[i]):
                e = j + 1
                break
        if e >= n:
            break
        out.append((d[i], d[a], d[e], side, side * (xv[e] - xv[a])))
        i = e
    return out


def run_backtest(panel: pd.DataFrame, tr: pd.DataFrame, delay: int = 0) -> pd.DataFrame:
    rows = []
    for kind, df, key, x in (("bond", panel, "isin", "resid_bp"), ("trade", tr, "trade", "value_bp")):
        for k, g in df.groupby(key):
            g = g.dropna(subset=[x, "z"]).set_index("date")  # cotation rejetée : jour sans cotation, le trade continue
            rows += [(kind, k, *t) for t in backtest(g[x], g["z"], delay)]
    return pd.DataFrame(rows, columns=["kind", "series", "signal", "entry", "exit", "side", "pnl_bp"])


def summary(bt: pd.DataFrame) -> pd.DataFrame:
    """Par type et par année d'entrée : nombre, taux de gain, gain moyen et médian (bp), t naïf (trades supposés
    indépendants, ce qu'ils ne sont pas entre titres d'un même jour)."""
    g = pd.concat([bt.assign(period="all"), bt.assign(period=bt["entry"].dt.year.astype(str))]).groupby(["kind", "period"])
    p = g["pnl_bp"]
    return pd.DataFrame({"n": p.size(), "hit": p.apply(lambda s: (s > 0).mean()), "mean_bp": p.mean(),
                         "median_bp": p.median(), "t": p.mean() / p.std() * np.sqrt(p.size())})


# Bid-offer cash en centimes de prix (pour 100 de nominal) par maturité résiduelle, cas bas et haut.
# Sources, chiffres et correspondance des tranches : docs/assumptions.md, « Backtest après coûts ».
COST_CENTS = pd.DataFrame({"low": [0.5, 1.0, 1.8, 1.8, 2.0], "high": [6.57, 7.78, 19.39, 65.99, 65.99]},
                          index=["1-2y", "2-5y", "5-10y", "10-15y", "15y+"])


def _dv01(c: float, mat: pd.Timestamp, d: pd.Timestamp, y: float) -> float:
    """Variation du prix sale (points pour 100) pour 1 bp de rendement ISMA y (%), au règlement de d."""
    _, cf, _, e = flows(c, coupon_dates(mat), B._settle(d))
    return (e * cf * (1 + y / 100) ** (-e - 1)).sum() / 1e4


def cost_table(bt: pd.DataFrame, panel: pd.DataFrame) -> pd.DataFrame:
    """Trades sur titres, par tranche de maturité résiduelle à l'entrée et période d'entrée (<2022, 2022+, all) : gain
    brut comme summary ; coût = un bid-offer complet par aller-retour (moitié à l'entrée, moitié à la sortie), converti
    en bp de rendement par la DV01 du titre à l'entrée ; net bas et haut ; point mort en centimes (en bp : mean_bp)."""
    b = bt[bt["kind"] == "bond"].merge(panel[["isin", "date", "coupon", "maturity", "years", "yield"]],
                                       left_on=["series", "entry"], right_on=["isin", "date"])
    b["bucket"] = pd.cut(b["years"], [0, 2, 5, 10, 15, np.inf], labels=COST_CENTS.index)  # rv : rien sous 1 an
    b["bp_per_cent"] = [0.01 / _dv01(*r) for r in zip(b["coupon"], b["maturity"], b["entry"], b["yield"])]
    for case in COST_CENTS:
        b[f"net_{case}"] = b["pnl_bp"] - b["bp_per_cent"] * b["bucket"].map(COST_CENTS[case]).astype(float)
    b["period"] = np.where(b["entry"] < pd.Timestamp("2022-01-01"), "<2022", "2022+")
    b = pd.concat([b, b.assign(period="all")])
    g = b.assign(period=pd.Categorical(b["period"], ["<2022", "2022+", "all"])).groupby(["bucket", "period"], observed=True)
    p = g["pnl_bp"]
    out = pd.DataFrame({"n": p.size(), "hit": p.apply(lambda s: (s > 0).mean()), "mean_bp": p.mean(),
                        "median_bp": p.median(), "t": p.mean() / p.std() * np.sqrt(p.size())})
    for case in COST_CENTS:
        out[f"cost_{case}_bp"] = out["mean_bp"] - g[f"net_{case}"].mean()
        out[f"net_{case}_bp"] = g[f"net_{case}"].mean()
    out["be_cents"] = p.sum() / g["bp_per_cent"].sum()
    return out


# Protocole H1 (docs/assumptions.md, « Backtest couvert ») : fixé avant tout chiffre couvert.
CONFIRM = (pd.Timestamp("2021-07-01"), pd.Timestamp("2026-11-30"))  # entrées de l'échantillon confirmatoire
TRACK_START = pd.Timestamp("2026-12-13")  # suivi en avant F1 : entrées à partir du commit du protocole
N_MOIS = np.nan  # durée du suivi F1 (mois), fixée après H1 : μ ≤ 0 (−0,07 bp/mois), aucune durée n'a de puissance
BUCKETS = [0, 2, 5, 10, 15, np.inf]


def hedge(bt: pd.DataFrame, panel: pd.DataFrame) -> pd.DataFrame:
    """Trades sur titres couverts en a par S (plus proche maturité strictement sous la cible) et L (strictement
    au-dessus), cotés en a, poids DV01 w_L = (T_i − T_S)/(T_L − T_S), w_S = 1 − w_L ; une jambe seule si l'autre
    manque (one_leg). gross_bp = side × Δ(y_i − w_S·y_S − w_L·y_L), chaque jambe prise à sa 1re cotation valide ≥ sortie
    (NaN si aucune : trade écarté). cpc_bp = Σ|w|·bp par centime ; cost_{low,high}_bp ; carry_bp financé au zéro
    Bund 3 mois (proxy GC) ; unhedged_bp = pnl_bp du trade non couvert."""
    p = panel.dropna(subset=["yield"])
    day = {d: g.set_index("isin") for d, g in p.groupby("date")}
    ys = {k: g.set_index("date")["yield"].sort_index() for k, g in p.groupby("isin")}
    rows = []
    for r in bt[bt["kind"] == "bond"].itertuples():
        q = day[r.entry]
        T, ti = q["years"].drop(r.series), q.loc[r.series, "years"]
        S = T[T < ti].idxmax() if (T < ti).any() else None
        L = T[T > ti].idxmin() if (T > ti).any() else None
        wL = (ti - T[S]) / (T[L] - T[S]) if S and L else float(L is not None)
        k = pd.Series({r.series: 1.0, S: wL - 1, L: -wL}).drop([None], errors="ignore")
        k = k[k != 0]
        legs = q.loc[k.index]
        y_out = [ys[j].iloc[ys[j].index.searchsorted(r.exit)] if ys[j].index[-1] >= r.exit else np.nan for j in k.index]
        gross = 100 * r.side * (k.to_numpy() @ (np.array(y_out) - legs["yield"].to_numpy())) if len(k) > 1 else np.nan
        wbpc = k.abs().to_numpy() * [0.01 / _dv01(*x, legs.loc[j, "yield"]) for j, x in
                                     zip(k.index, zip(legs["coupon"], legs["maturity"], [r.entry] * len(k)))]
        cents = COST_CENTS.loc[pd.cut(legs["years"], BUCKETS, labels=COST_CENTS.index)].to_numpy()
        held = ((ys[r.series].index > r.entry) & (ys[r.series].index <= r.exit)).sum()
        rows.append((r.series, r.entry, r.exit, r.side, ti, S, L, 1 - wL if S else 0.0, wL, len(k) < 3, gross,
                     wbpc.sum(), *(wbpc @ cents), -r.side * (k.to_numpy() @ legs["carry_bp"].to_numpy()) * held / 63,
                     r.pnl_bp))
    h = pd.DataFrame(rows, columns=["series", "entry", "exit", "side", "years", "S", "L", "w_S", "w_L", "one_leg",
                                    "gross_bp", "cpc_bp", *[f"cost_{c}_bp" for c in COST_CENTS], "carry_bp",
                                    "unhedged_bp"])
    h.insert(5, "bucket", pd.cut(h["years"], BUCKETS, labels=COST_CENTS.index).astype(str))
    return h



def nw_variance(x: np.ndarray, lags: int) -> float:
    """Variance de long terme Newey-West (Bartlett), même formule que `src.ml.nw_variance` (module ML gelé)."""
    x = x - x.mean()
    v = x @ x / len(x)
    for k in range(1, lags + 1):
        v += 2 * (1 - k / (lags + 1)) * (x[k:] @ x[:-k]) / len(x)
    return float(v)


def nw_test(x) -> tuple[float, float, float, float]:
    """Moyenne, écart-type Newey-West (Bartlett, 2 retards), t, p unilatéral (H1 : moyenne > 0, Student n − 1)."""
    from scipy import stats

    x = np.asarray(x, dtype=float)
    se = np.sqrt(nw_variance(x, 2) / len(x))
    return x.mean(), se, x.mean() / se, stats.t.sf(x.mean() / se, len(x) - 1)


def hedged_table(h: pd.DataFrame) -> pd.DataFrame:
    """Par tranche : série mensuelle = gain moyen par trade de chaque mois d'entrée (mois sans trade absent) ; moyennes
    de cette série, p unilatéraux Newey-West et Holm sur les tranches pour « paie » (net haut > 0) et « ne paie pas »
    (net bas < 0), verdict, point mort en centimes par jambe et IC 95 % (méthode delta), part couv_1_jambe."""
    from scipy import stats
    from statsmodels.stats.multitest import multipletests

    rows = {}
    for b, g in h.dropna(subset=["gross_bp"]).groupby("bucket"):
        m = g.assign(**{f"net_{c}_bp": g["gross_bp"] - g[f"cost_{c}_bp"] for c in COST_CENTS}).groupby(
            g["entry"].dt.to_period("M"))[["gross_bp", "net_low_bp", "net_high_bp", "carry_bp", "cpc_bp"]].mean()
        n, be = len(m), m["gross_bp"].mean() / m["cpc_bp"].mean()
        half = stats.t.ppf(0.975, n - 1) * np.sqrt(nw_variance((m["gross_bp"] - be * m["cpc_bp"]).to_numpy(), 2) / n)
        half /= m["cpc_bp"].mean()
        rows[b] = {"trades": len(g), "months": n, **m.drop(columns="cpc_bp").mean(),
                   "p_pays": nw_test(m["net_high_bp"])[3], "p_loses": nw_test(-m["net_low_bp"])[3],
                   "be_cents": be, "be_lo": be - half, "be_hi": be + half, "one_leg": g["one_leg"].mean()}
    t = pd.DataFrame.from_dict(rows, orient="index").reindex([b for b in COST_CENTS.index if b in rows])
    for f in ("pays", "loses"):
        t[f"p_{f}_holm"] = multipletests(t[f"p_{f}"].astype(float), method="holm")[1]
    t["verdict"] = np.where((t["net_high_bp"] > 0) & (t["p_pays_holm"] < 0.05), "paie",
                            np.where((t["net_low_bp"] < 0) & (t["p_loses_holm"] < 0.05), "ne paie pas", "non démontré"))
    t["dropped"] = h.groupby("bucket")["gross_bp"].apply(lambda s: s.isna().sum()).reindex(t.index).fillna(0)
    return t


def monthly_net_low(h: pd.DataFrame, bucket: str = "1-2y") -> pd.Series:
    """Série du test F1 : gain couvert net du coût bas, moyenne par mois d'entrée, une tranche."""
    g = h[h["bucket"] == bucket].dropna(subset=["gross_bp"])
    return (g["gross_bp"] - g["cost_low_bp"]).groupby(g["entry"].dt.to_period("M")).mean()


def n_months(x: pd.Series) -> float:
    """Durée du suivi F1 : (2,49 σ / μ)², puissance 80 % d'un t unilatéral à 5 % ; NaN si μ ≤ 0 (aucune puissance)."""
    return (2.49 * x.std() / x.mean()) ** 2 if x.mean() > 0 else np.nan

# ---------------------------------------------------------------- commandes
def snapshot_obs(panel: pd.DataFrame, tr: pd.DataFrame) -> pd.DataFrame:
    cols = {"resid_bp": "resid_bp", "z": "z", "carry_bp": "carry3m_bp", "roll_bp": "roll3m_bp"}
    b = panel.melt(["date", "isin"], list(cols), "field", "value").assign(
        series_id=lambda m: "bund_rv_" + m["isin"].str.lower() + "_" + m["field"].map(cols))
    t = tr.rename(columns={"value_bp": "zc_bp"}).melt(["date", "trade"], ["zc_bp", *cols.keys() - {"resid_bp"}],
                                                       "field", "value")
    t = t.assign(series_id=lambda m: "bund_" + m["trade"] + "_" + m["field"].map({**cols, "zc_bp": "zc_bp"}))
    obs = pd.concat([b, t])[["date", "series_id", "value"]].dropna(subset=["value"])
    return obs.rename(columns={"date": "ref_period"})


def cmd_fetch() -> int:
    df = B._bbk_csv("BBSSY", "D.KCP+KDP+REN.EUR...A").dropna(subset=["OBS_VALUE"])
    out = pd.DataFrame({"date": pd.to_datetime(df["TIME_PERIOD"]), "isin": df["BBK_SEIS_ISIN"], "title": df["BBK_TITLE"],
                        "item": df["BBK_SEIS_ITEM"], "value": df["OBS_VALUE"].astype(float)})
    RAW.parent.mkdir(parents=True, exist_ok=True)
    out.to_parquet(RAW, index=False)
    print(f"écrit {RAW.relative_to(B.ROOT)} ({out['isin'].nunique()} ISIN, {out['date'].min().date()} → {out['date'].max().date()})")
    return 0


def cmd_build() -> int:
    missing = [p for p in (RAW, B.RAW_FILES["bbk_sv"]) if not p.exists()]
    if missing:
        print(f"absent : {[str(p.relative_to(B.ROOT)) for p in missing]} — lancer breakeven fetch et bund_rv fetch", file=sys.stderr)
        return 1
    raw = pd.read_parquet(RAW)
    sv = pd.read_parquet(B.RAW_FILES["bbk_sv"])
    sv = sv[sv["date"] >= START]
    panel = rv(bonds(raw[raw["date"] >= START]), sv)
    tr = trades(sv)
    PANEL.parent.mkdir(parents=True, exist_ok=True)
    panel.to_parquet(PANEL, index=False)
    tr.to_parquet(TRADES_OUT, index=False)
    p = B.write_observations(snapshot_obs(panel, tr), B.SNAPSHOT_DIR / SNAPSHOT, "bund_rv", [RAW, B.RAW_FILES["bbk_sv"]],
                             [RAW, B.RAW_FILES["bbk_sv"]])
    ok = panel["resid_bp"].notna()
    print(f"écrit {PANEL.relative_to(B.ROOT)}, {TRADES_OUT.relative_to(B.ROOT)}, {p.relative_to(B.ROOT)}")
    print(f"{ok.sum()} cotations sur {len(panel)} retenues ({panel['isin'].nunique()} titres), "
          f"écart absolu médian {panel['resid_bp'].abs().median():.1f} bp, p95 {panel['resid_bp'].abs().quantile(0.95):.1f} bp")
    return 0


def _load() -> tuple[pd.DataFrame, pd.DataFrame] | None:
    if not (PANEL.exists() and TRADES_OUT.exists()):
        print("absent : lancer `python -m src.bund_rv build`", file=sys.stderr)
        return None
    return pd.read_parquet(PANEL), pd.read_parquet(TRADES_OUT)


def cmd_screen(n: int = 5) -> int:
    if (loaded := _load()) is None:
        return 1
    panel, tr = loaded
    d = panel["date"].max()
    today = panel[(panel["date"] == d)].dropna(subset=["z"]).sort_values("z")
    cols = ["isin", "coupon", "maturity", "green", "yield", "resid_bp", "z", "carry_bp", "roll_bp"]
    fmt = dict(index=False, float_format=lambda v: f"{v:.2f}", formatters={"maturity": lambda m: f"{m.date()}"})
    print(f"Bunds au {d.date()} : écart = rendement coté − courbe Svensson Bundesbank (bp, > 0 = bon marché), z sur {W} obs.")
    print(f"\nLes {n} plus bon marché (z le plus haut)\n" + today[cols].iloc[::-1].head(n).to_string(**fmt))
    print(f"\nLes {n} plus chers (z le plus bas)\n" + today[cols].head(n).to_string(**fmt))
    t = tr[tr["date"] == tr["date"].max()]
    print(f"\nTrades de courbe au {tr['date'].max().date()} (taux zéro, bp ; carry/roll de la position qui gagne si la valeur monte)")
    print(t[["trade", "value_bp", "z", "carry_bp", "roll_bp"]].to_string(index=False, float_format=lambda v: f"{v:.2f}"))
    return 0


def cmd_backtest(costs: bool = False) -> int:
    if (loaded := _load()) is None:
        return 1
    bt = run_backtest(*loaded)
    print(f"Règle fixée a priori : entrée |z| > {Z_IN} (z sur {W} obs.), exécution à l'observation suivante, sortie au "
          f"changement de signe de z ou après {N_MAX} obs. ; gain = variation de l'écart (bp), sans coûts ni carry.")
    print(summary(bt).round(2).to_string())
    if costs:
        print("\nTitres par maturité résiduelle à l'entrée : coût = un bid-offer complet par aller-retour, centimes "
              "convertis en bp par la DV01 à l'entrée (cas bas, haut) ; point mort = mean_bp en bp, be_cents en prix.")
        print(COST_CENTS.rename(columns=lambda c: f"{c}_cents").T.to_string())
        print(cost_table(bt, loaded[0]).round(2).to_string())
    return 0


def cmd_hedged(track: bool = False) -> int:
    if (loaded := _load()) is None:
        return 1
    panel, tr = loaded
    h = hedge(run_backtest(panel, tr), panel)
    fmt = dict(float_format=lambda v: f"{v:.3f}")
    if track:
        x = monthly_net_low(h[h["entry"] >= TRACK_START])
        end = TRACK_START + pd.DateOffset(months=int(np.ceil(N_MOIS))) if N_MOIS > 0 else None
        print(f"Suivi F1 (protocole H1) : 1-2 ans couvert, net du coût bas, entrées depuis {TRACK_START.date()}, "
              f"cotations jusqu'au {panel['date'].max().date()} ; durée fixée : "
              + (f"{N_MOIS:.0f} mois (fin {end.date()})." if end else "sans objet, μ ≤ 0 sur H1 (aucune puissance)."))
        print(f"{len(x)} mois avec trade, moyenne {x.mean():.3f} bp" if len(x) else "aucun trade suivi")
        if len(x) > 2:
            mean, se, t, p = nw_test(x)
            print(f"t = {t:.2f}, p unilatéral = {p:.4f}")
        if end is None:
            print("Décision : aucune, le suivi n'a pas de durée (le test ne peut pas confirmer).")
        elif panel["date"].max() < end:
            print("Décision : aucune avant la fin de la durée fixée.")
        else:
            print("Décision : " + ("confirmé" if len(x) > 2 and nw_test(x)[3] < 0.05 else "non confirmé"))
        return 0
    conf = h[h["entry"].between(*CONFIRM)]
    print(f"Backtest couvert (protocole H1, docs/assumptions.md) : même règle (|z| > {Z_IN}, {W} obs., sortie au "
          f"changement de signe ou après {N_MAX} obs.) ; barbell S/L neutre en DV01 et en maturité, coût par jambe ; "
          "moyennes = moyenne de la série mensuelle (bp par unité de DV01 de la cible) ; p unilatéraux Newey-West 2 "
          "retards, Holm sur les tranches ; be en centimes par jambe, IC 95 %.")
    print(f"\nConfirmatoire, entrées {CONFIRM[0].date()} → {CONFIRM[1].date()}")
    t = hedged_table(conf)
    print(t.to_string(**fmt))
    print("\nScreen : " + ("paie" if (t["verdict"] == "paie").any() else "ne paie pas sur l'historique (aucune tranche ne paie)"))
    print(f"Suivi F1 : n_mois = (2,49 σ_m / μ)² = {n_months(monthly_net_low(conf)):.1f} "
          "(1-2 ans couvert net bas, confirmatoire ; NaN si μ ≤ 0)")
    ok = conf.dropna(subset=["gross_bp"])
    print(f"Corrélation par trade, gain couvert / non couvert (confirmatoire) : "
          f"{np.corrcoef(ok['gross_bp'], ok['unhedged_bp'])[0, 1]:.2f}")
    print(f"\nExploratoire, univers de survivants : entrées avant {CONFIRM[0].date()}")
    print(hedged_table(h[h["entry"] < CONFIRM[0]]).to_string(**fmt))
    for delay in (1, 2):
        d = hedge(run_backtest(panel, tr, delay), panel)
        print(f"\nDiagnostic hors décision : entrée retardée de {delay} cotation(s), confirmatoire")
        print(hedged_table(d[d["entry"].between(*CONFIRM)]).to_string(**fmt))
    y = h.dropna(subset=["gross_bp"])
    y = y.assign(net_low_bp=y["gross_bp"] - y["cost_low_bp"], net_high_bp=y["gross_bp"] - y["cost_high_bp"])
    print("\nDiagnostic hors décision : par année d'entrée, toutes tranches, moyenne par trade (bp)")
    g = y.groupby(y["entry"].dt.year)
    print(pd.concat([g.size().rename("trades"), g[["gross_bp", "net_low_bp", "net_high_bp", "carry_bp"]].mean()],
                    axis=1).to_string(**fmt))
    return 0


if __name__ == "__main__":
    cmds = {"fetch": cmd_fetch, "build": cmd_build, "screen": cmd_screen, "backtest": cmd_backtest}
    flags = {("backtest", "--costs"): lambda: cmd_backtest(costs=True), ("backtest", "--hedged"): cmd_hedged,
             ("backtest", "--hedged", "--track"): lambda: cmd_hedged(track=True)}
    run = cmds.get(sys.argv[1]) if len(sys.argv) == 2 else flags.get(tuple(sys.argv[1:]))
    if run is None:
        print(f"usage: python -m src.bund_rv {{{'|'.join(cmds)}}}   (backtest --costs : par maturité, après coûts ; "
              "backtest --hedged [--track] : couvert, protocole H1 et suivi F1)", file=sys.stderr)
        sys.exit(2)
    try:
        sys.exit(run())
    except requests.RequestException as e:
        print(f"erreur réseau : {type(e).__name__}", file=sys.stderr)
        sys.exit(1)
