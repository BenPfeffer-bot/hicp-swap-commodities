"""Pricer RV par titre et couverture « parfaite » d'un RFQ en futures Eurex (Schatz, Bobl, Bund, Buxl). Fichier figé :
évaluateur, métrique, plis, dates et baselines du protocole (`docs/rfq-hedge.md`) ; seul `rfq_hedge_method.py` bouge.

Formes :
- RFQ : ts (UTC), isin, side (+1 le dealer achète), nominal (EUR). Sur l'historique, chaque titre-jour coté (plus
  d'un an, cotation valide) est un RFQ fictif : le dealer achète au mid de t0 et vend sa couverture au mid de t0.
- titre (statique) : isin, coupon (%), maturity, issue (année d'émission, du libellé BBSSY), green
- future `futures()` : date, contract (FGBS…), delivery, isin (titre du panier), price (forward clean / CF, repo =
  zéro Svensson 3 mois), cf, fdv01 (DV01 / CF), years, coupon, maturity, ctd (price minimal du panier ce jour-là).
  Le future synthétique d'un événement est le CTD de la veille p, suivi jusqu'à t0 + H : base nette nulle, pas
  d'option de switch.
- couverture : w_<contract> = nominal de futures vendu par unité de nominal du titre ; lots = w × nominal / 100 000
- événement `events()` : date (t0), isin, years, bucket, dv01 (titre en t0, normalise le résultat) ; ex-ante, pris la
  veille de cotation p : dv01_p, fdv01_<c>, ctd_years_<c>, beta_<c> (60 dernières variations finies avant t0),
  w_B1_<c>, w_B2_<c>, w_B3_<c> ; résultat à H jours de cotation : end<H>, dprice<H> (variation du prix sale + coupon
  reçu, points pour 100), fund<H> (financement au zéro Svensson 3 mois de t0), dF<H>_<c> (même livraison)
- résidu (bp) = (dprice − fund − Σ w × dF) / dv01
Usage : python -m src.rfq_hedge {build | price <isin> <date> | baselines | metric [--incumbent f.json] | test}
"""
from __future__ import annotations

import hashlib
import json
import subprocess
import sys
from pathlib import Path

import numpy as np
import pandas as pd
from scipy import stats as sst

from src import breakeven as B
from src import bund_futures as F
from src import bund_rv as R

CONTRACTS = {"FGBS": (21, 27), "FGBM": (54, 66), "FGBL": (102, 126), "FGBX": (288, 420)}  # durée restante, mois
K = list(CONTRACTS)
BUCKETS = [1, 3.5, 7.5, 15, np.inf]       # Schatz, Bobl, Bund, Buxl (années restantes en t0)
MAX_ORIG = 11      # durée d'origine max. des livrables Schatz/Bobl/Bund (une vieille 30 ans n'y entre pas)
JUMP = 20.0       # bp : cotation isolée rejetée si son écart à la courbe bouge de plus depuis la dernière retenue
ROLL = 14          # on passe au contrat suivant 14 jours calendaires avant la livraison
W_BETA = 60        # B2 : 60 dernières variations
HS = (1, 2, 5)     # 1 = métrique, 5 = secondaire, 2 = contrôle futures réels
DEV_START, TEST_START, TEST_END = pd.Timestamp("2015-01-01"), pd.Timestamp("2023-01-01"), pd.Timestamp("2026-11-30")
FOLDS = range(2016, 2023)
NO_SCHATZ = range(2016, 2020)   # survivance : pas de titre de 1 à 3,5 ans dans BBSSY avant 2019
EVENTS = B.ROOT / "data" / "processed" / "rfq_hedge_events.parquet"
FROZEN = ["src/rfq_hedge.py", "tests/test_rfq_hedge.py", "src/bund_rv.py", "src/bund_futures.py", "src/breakeven.py"]
BAR = "B3"        # meilleure baseline sur les plis de développement (0,5060 bp), fixée au commit de gel
FREEZE_MSG, CLOSE_MSG = "chore(rfq-hedge): freeze", "chore(rfq-hedge): close loop"
EXANTE = ["date", "isin", "coupon", "maturity", "years", "bucket", "dv01_p",
          *[f"{x}_{k}" for x in ("fdv01", "ctd_years", "beta", "w_B1", "w_B2", "w_B3") for k in K]]
HIST = EXANTE + ["dv01", "end1", "dprice1", "fund1", *[f"dF1_{k}" for k in K]]


# ---------------------------------------------------------------- statique, titres du jour, futures synthétiques
def static(raw: pd.DataFrame) -> pd.DataFrame:
    """isin, issue (année d'émission) depuis « Anl.v.2022 (2053) », « Bundesobl.v.2023(28) », « Bundesschatzanw. v.26(28) »."""
    t = raw.drop_duplicates("isin")[["isin", "title"]]
    y = t["title"].str.extract(r"v\.\s*(\d{2,4})\s*\(", expand=False).astype(float)
    return pd.DataFrame({"isin": t["isin"], "issue": np.where(y < 100, 2000 + y, y)}).dropna()


def _cds(maturities) -> dict:
    return {m: R.coupon_dates(m) for m in pd.Series(maturities).dropna().unique()}


def spikes(b: pd.DataFrame) -> np.ndarray:
    """Cotation rejetée si |écart − écart de la dernière cotation retenue| > JUMP ; jamais deux rejets de suite, pour
    qu'un vrai changement de niveau passe le lendemain. Cas visé : CTD Bund 0 % 08/2029 à 110,247 / −1,08 % le
    2020-08-25 (−52 bp à la courbe, 104,48 le lendemain), cohérent prix-rendement donc gardé par bund_rv."""
    bad = np.zeros(len(b), dtype=bool)
    r = b["resid_bp"].to_numpy()
    for idx in b.groupby("isin").indices.values():
        last, prev_bad = np.nan, False
        for i in idx[np.argsort(b["date"].to_numpy()[idx], kind="stable")]:
            bad[i] = not prev_bad and abs(r[i] - last) > JUMP
            prev_bad = bad[i]
            last = last if bad[i] else r[i]
    return bad


def day_bonds(panel: pd.DataFrame, st: pd.DataFrame) -> pd.DataFrame:
    """Cotations valides (resid_bp fini, hors `spikes`) + settle, ai (couru régulier), dirty, dv01 (points pour 100 par bp
    ISMA)."""
    b = panel[panel["resid_bp"].notna()].merge(st, on="isin", how="left").sort_values(["date", "isin"], ignore_index=True)
    b = b[~spikes(b)].reset_index(drop=True)
    cds = _cds(b["maturity"])
    b["settle"] = [B._settle(d) for d in b["date"]]
    ai, dv = [], []
    for c, m, s, y in zip(b["coupon"], b["maturity"], b["settle"], b["yield"]):
        _, cf, a, e = R.flows(c, cds[m], s)
        ai.append(a)
        dv.append((e * cf * (1 + y / 100) ** (-e - 1)).sum() / 1e4)
    # shortcut: couru régulier même pour un 1er coupon irrégulier ; la variation du prix sale + coupons comptés reste
    # celle du clean + intérêt couru, seul le niveau sale est décalé (sans effet sur le DV01 ni sur le P&L).
    b["ai"], b["dv01"] = ai, dv
    b["dirty"] = b["clean"] + b["ai"]
    return b


def deliveries(d: pd.Timestamp, n: int = 3) -> list[pd.Timestamp]:
    """Les n prochaines livraisons trimestrielles (le 10 de mars, juin, sept., déc., ou jour ouvré suivant) après d + 2 j."""
    out, y, m = [], d.year, (d.month - 1) // 3 * 3 + 3
    while len(out) < n:
        dd = pd.Timestamp(y, m, 10) + pd.offsets.BDay(0)
        if dd > d + pd.Timedelta(days=4):
            out.append(dd)
        y, m = (y + 1, 3) if m == 12 else (y, m + 3)
    return out


def active(d: pd.Timestamp) -> pd.Timestamp:
    return next(dd for dd in deliveries(d) if (dd - d).days > ROLL)


def r3m(par) -> float:
    return B.svensson(par, np.array([0.25]))[0] / 100


def futures(b: pd.DataFrame, sv: pd.DataFrame) -> pd.DataFrame:
    """Chaque titre du panier de chaque contrat et livraison, chaque jour : forward clean à la livraison / CF, forward =
    sale × e^{rh} − coupons payés avant la livraison capitalisés, repo r = zéro Svensson 3 mois ; ctd = le moins cher."""
    par = dict(zip(sv["date"], sv[B.SV_COLS].to_numpy(dtype=float)))
    cds, cfs, rows = _cds(b["maturity"]), {}, []
    for d, g in b.groupby("date"):
        s, r = g["settle"].iloc[0], r3m(par[d])
        sd = np.datetime64(s.date())
        for dd in deliveries(d):
            h = (dd - s).days / 365.25
            for k, (lo, hi) in CONTRACTS.items():
                ok = (g["maturity"] >= dd + pd.DateOffset(months=lo)) & (g["maturity"] <= dd + pd.DateOffset(months=hi))
                # shortcut: titres verts écartés (leur jumeau conventionnel a même coupon et échéance)
                ok &= ~g["green"].astype(bool)
                if k != "FGBX":
                    ok &= g["maturity"].dt.year - g["issue"] <= MAX_ORIG
                for x in g[ok].itertuples():
                    key = (x.isin, dd, k)
                    if key not in cfs:  # shortcut: pas de premier coupon irrégulier dans le facteur (écart ≤ 2e-4)
                        cfs[key] = F.conversion_factor(x.coupon, x.maturity, dd, F.notional(k))
                    cd = cds[x.maturity]
                    tc = (cd[(cd > sd) & (cd <= np.datetime64(dd.date()))] - sd).astype(float) / 365.25
                    fwd = x.dirty * np.exp(r * h) - (x.coupon * np.exp(r * (h - tc))).sum() - R.flows(x.coupon, cd, dd)[2]
                    rows.append((d, k, dd, x.isin, fwd / cfs[key], cfs[key], x.dv01 / cfs[key], x.years, x.coupon,
                                 x.maturity))
    f = pd.DataFrame(rows, columns=["date", "contract", "delivery", "isin", "price", "cf", "fdv01", "years", "coupon",
                                    "maturity"])
    return f.assign(ctd=f["price"] == f.groupby(["date", "contract", "delivery"])["price"].transform("min"))


# ---------------------------------------------------------------- événements, baselines
def _krd(c, mat, cd, s, par, nodes) -> np.ndarray:
    """Durées partielles (points pour 100 par bp) sur le zéro Svensson du jour, triangles centrés sur nodes."""
    t, cf, _, _ = R.flows(c, cd, s)
    pv = cf * t * np.exp(-B.svensson(par, t) / 100 * t) * 1e-4
    return np.array([(pv * np.interp(t, nodes, np.eye(len(nodes))[j])).sum() for j in range(len(nodes))])


def events(b: pd.DataFrame, fut: pd.DataFrame, sv: pd.DataFrame) -> pd.DataFrame:
    par = dict(zip(sv["date"], sv[B.SV_COLS].to_numpy(dtype=float)))
    D = pd.DatetimeIndex(sorted(b["date"].unique()))
    b = b.assign(i=D.get_indexer(b["date"]))
    e = b[["date", "isin", "coupon", "maturity", "years", "dirty", "settle", "dv01", "i"]].copy()
    e["bucket"] = pd.cut(e["years"], BUCKETS, labels=K).astype(str)
    acts = {d: active(d) for d in D}
    e["delivery"] = e["date"].map(acts)
    # ex-ante : veille de cotation p (titre coté en p), CTD de p pour la livraison active en t0
    prev = b[["isin", "i", "dv01", "settle", "date"]].rename(columns={"dv01": "dv01_p", "settle": "settle_p", "date": "p"})
    e = e.merge(prev.assign(i=prev["i"] + 1), on=["isin", "i"], how="inner")
    ctd = fut[fut["ctd"]].drop_duplicates(["date", "contract", "delivery"]).set_index(["date", "contract", "delivery"])
    px = fut.set_index(["date", "contract", "delivery", "isin"])["price"]
    cds = _cds(e["maturity"])
    for k in K:
        x = ctd.reindex(pd.MultiIndex.from_arrays([e["p"], [k] * len(e), e["delivery"]]))
        for c, col in (("fdv01", "fdv01"), ("ctd_years", "years"), ("cf", "cf"), ("ctd_coupon", "coupon"),
                       ("ctd_maturity", "maturity"), ("ctd", "isin")):
            e[f"{c}_{k}"] = x[col].to_numpy()
    r0 = e["date"].map({d: r3m(par[d]) for d in D}).to_numpy()
    for H in HS:
        nxt = b[["isin", "i", "date", "dirty", "settle"]].rename(columns=lambda c: c + "_x").assign(i=lambda x: x["i_x"] - H)
        m = e[["isin", "i"]].merge(nxt, left_on=["isin", "i"], right_on=["isin_x", "i"], how="left")
        n_cpn = [np.searchsorted(cds[mt], np.datetime64(s1.date()), "right") - np.searchsorted(cds[mt], np.datetime64(s0.date()), "right")
                 if pd.notna(s1) else np.nan for mt, s0, s1 in zip(e["maturity"], e["settle"], m["settle_x"])]
        e[f"end{H}"] = m["date_x"].to_numpy()
        e[f"dprice{H}"] = m["dirty_x"].to_numpy() - e["dirty"] + e["coupon"] * np.array(n_cpn, dtype=float)
        dt = (m["settle_x"] - e["settle"]).dt.days.to_numpy() / 365.25
        e[f"fund{H}"] = e["dirty"] * (np.exp(r0 * dt) - 1)
        for k in K:
            at = lambda d: px.reindex(pd.MultiIndex.from_arrays(  # noqa: E731
                [d, [k] * len(e), e["delivery"], e[f"ctd_{k}"]])).to_numpy()
            e[f"dF{H}_{k}"] = at(e[f"end{H}"]) - at(e["date"])
    e = _betas(e)
    return _baselines(e, par, cds | _cds(fut["maturity"]))


def _betas(e: pd.DataFrame) -> pd.DataFrame:
    """beta_<c> = OLS (avec constante) de dprice1 sur dF1_<c> sur les 60 dernières variations du titre finies en p ou avant."""
    for k in K:
        m = e.dropna(subset=["dprice1", f"dF1_{k}"]).sort_values(["isin", "end1"])
        if m.empty:
            e[f"beta_{k}"] = np.nan
            continue
        g = m.groupby("isin")
        cov = g[["dprice1", f"dF1_{k}"]].rolling(W_BETA).cov().xs(f"dF1_{k}", level=2)["dprice1"]
        var = g[f"dF1_{k}"].rolling(W_BETA).var()
        m["beta"] = (cov / var).droplevel(0)
        right = m[["isin", "end1", "beta"]].dropna().sort_values("end1")
        left = e[["isin", "date"]].reset_index().sort_values("date")
        got = pd.merge_asof(left, right, left_on="date", right_on="end1", by="isin", allow_exact_matches=False)
        e[f"beta_{k}"] = got.set_index("index")["beta"].reindex(e.index)
    return e


def _baselines(e: pd.DataFrame, par: dict, cds: dict) -> pd.DataFrame:
    fd = e[[f"fdv01_{k}" for k in K]].to_numpy()
    cy = e[[f"ctd_years_{k}" for k in K]].to_numpy()
    avail = np.isfinite(fd)
    near = np.argmin(np.where(avail, np.abs(cy - e["years"].to_numpy()[:, None]), np.inf), axis=1)
    w1, w2, w3 = (np.zeros((len(e), len(K))) for _ in range(3))
    rows = np.arange(len(e))
    w1[rows, near] = e["dv01_p"].to_numpy() / fd[rows, near]
    w2[rows, near] = e[[f"beta_{k}" for k in K]].to_numpy()[rows, near]
    ctdk = {}
    for n, r in enumerate(e.itertuples()):
        a = np.flatnonzero(avail[n])
        if not len(a):
            w1[n] = w2[n] = w3[n] = np.nan
            continue
        nodes = cy[n, a]
        p, s = par[r.p], r.settle_p
        A = np.empty((len(a), len(a)))
        for j, k in enumerate(a):
            c, mt, cf = (getattr(r, f"{x}_{K[k]}") for x in ("ctd_coupon", "ctd_maturity", "cf"))
            key = (r.p, K[k], r.delivery)  # mêmes contrats disponibles, donc mêmes nœuds, pour tous les titres du jour
            if key not in ctdk:
                ctdk[key] = _krd(c, mt, cds[mt], s, p, nodes) / cf
            A[:, j] = ctdk[key]
        w3[n, a] = np.linalg.solve(A, _krd(r.coupon, r.maturity, cds[r.maturity], s, p, nodes))
    for name, w in (("B1", w1), ("B2", w2), ("B3", w3)):
        for j, k in enumerate(K):
            e[f"w_{name}_{k}"] = w[:, j]
    # tout contrat disponible en p doit avoir un prix en t0 et t0 + 1 ; B1, B2, B3 tous définis
    ok = np.isfinite(e[[f"w_{n}_{k}" for n in ("B1", "B2", "B3") for k in K]]).all(axis=1) & e["dprice1"].notna()
    ok &= (~avail | np.isfinite(e[[f"dF1_{k}" for k in K]].to_numpy())).all(axis=1)
    return e[ok].reset_index(drop=True)


# ---------------------------------------------------------------- garde-fous
def _git(*args) -> str:
    return subprocess.run(["git", *args], cwd=B.ROOT, capture_output=True, text=True, check=True).stdout.strip()


def loop_closed() -> bool:
    return bool(_git("log", "-1", "--format=%H", f"--grep=^{CLOSE_MSG}", "HEAD"))


def cutoff() -> pd.Timestamp:
    """Dernière date lisible : 2022-12-31 tant que le commit de clôture de la boucle n'existe pas."""
    return TEST_END if loop_closed() else TEST_START - pd.Timedelta(days=1)


def frozen_ok() -> list[str]:
    """Fichiers figés modifiés depuis le commit de gel (sha256 du fichier contre celui du commit)."""
    ref = _git("log", "-1", "--format=%H", f"--grep=^{FREEZE_MSG}", "HEAD")
    if not ref:
        raise SystemExit("pas de commit de gel : évaluateur non figé")
    sha = lambda b: hashlib.sha256(b).hexdigest()  # noqa: E731
    return [p for p in FROZEN if sha((B.ROOT / p).read_bytes()) != sha(subprocess.run(
        ["git", "show", f"{ref}:{p}"], cwd=B.ROOT, capture_output=True, check=True).stdout)]


def freeze_gate() -> bool:
    """Boucle ouverte : un fichier figé modifié rejette l'itération. Boucle close : le gel a fait son office (e527a55 →
    clôture sans diff sur FROZEN, dans l'historique) ; on signale seulement où reproduire les résultats publiés."""
    if not (bad := frozen_ok()):
        return True
    if not loop_closed():
        print(f"REJET : fichiers figés modifiés {bad}", file=sys.stderr)
        return False
    close = _git("log", "-1", "--format=%h", f"--grep=^{CLOSE_MSG}", "HEAD")
    print(f"ATTENTION : fichiers figés modifiés depuis le gel {bad} ; résultats publiés reproductibles au commit de "
          f"clôture {close} (git worktree add <dossier> {close})", file=sys.stderr)
    return True


def guard_dates(ev: pd.DataFrame) -> None:
    if (ev["date"] >= TEST_START).any() and not loop_closed():
        raise PermissionError("dates >= 2023-01-01 refusées : pas de commit de clôture de la boucle")


# ---------------------------------------------------------------- évaluation
def weights(ev: pd.DataFrame, name: str) -> np.ndarray:
    return ev[[f"w_{name}_{k}" for k in K]].to_numpy()


def residual(ev: pd.DataFrame, w: np.ndarray, H: int, dF: np.ndarray | None = None) -> np.ndarray:
    dF = ev[[f"dF{H}_{k}" for k in K]].to_numpy() if dF is None else dF
    hedge = np.where(w == 0, 0.0, w * dF)  # contrat non utilisé : pas de prix requis
    return (ev[f"dprice{H}"] - ev[f"fund{H}"] - hedge.sum(axis=1)).to_numpy() / ev["dv01"].to_numpy()


def has(ev: pd.DataFrame, H: int) -> np.ndarray:
    """Résultat à H jours calculable : titre coté en t0 + H et CTD de chaque contrat disponible coté en t0 et t0 + H."""
    avail = np.isfinite(ev[[f"fdv01_{k}" for k in K]].to_numpy())
    return ev[f"dprice{H}"].notna().to_numpy() & (~avail | np.isfinite(ev[[f"dF{H}_{k}" for k in K]].to_numpy())).all(axis=1)


def score(ev: pd.DataFrame, res: np.ndarray, no_schatz: bool = False) -> tuple[float, dict]:
    """Moyenne simple, sur les tranches présentes, du RMS du résidu (bp) par tranche."""
    rms = pd.Series(res ** 2).groupby(ev["bucket"].to_numpy()).mean() ** 0.5
    if no_schatz:
        rms = rms.drop("FGBS", errors="ignore")
    return float(rms.mean()), {k: float(v) for k, v in rms.items()}


def run_method(hedge, ev: pd.DataFrame, hist: pd.DataFrame, check_days: int = 5) -> np.ndarray:
    """Appelle hedge(ex-ante, historique) puis vérifie sur quelques jours tirés que le résultat ne change pas quand
    l'historique est coupé à end1 < t0 : une méthode qui regarde après t0 est refusée."""
    w = np.asarray(hedge(ev[EXANTE].copy(), hist[HIST].copy()), dtype=float)
    if w.shape != (len(ev), len(K)) or not np.isfinite(w).all():
        raise ValueError(f"la méthode doit rendre {len(ev)}×{len(K)} poids finis")
    avail = np.isfinite(ev[[f"fdv01_{k}" for k in K]].to_numpy())
    if (w[~avail] != 0).any():
        raise ValueError("poids non nul sur un contrat indisponible en p")
    days = pd.Series(ev["date"].unique()).sample(min(check_days, ev["date"].nunique()), random_state=0)
    for d in days:
        m = (ev["date"] == d).to_numpy()
        wd = np.asarray(hedge(ev.loc[m, EXANTE].copy(), hist.loc[hist["end1"] < d, HIST].copy()), dtype=float)
        if not np.allclose(wd, w[m], rtol=1e-9, atol=1e-12):
            raise PermissionError(f"regard vers le futur : poids du {d.date()} changés par l'historique ≥ t0")
    return w


def dev_folds(hedge, ev: pd.DataFrame) -> dict:
    """Par pli annuel : score H=1 (métrique), H=5 (secondaire), ratio de couverture moyen (DV01 futures / DV01 titre)."""
    out = {}
    for y in FOLDS:
        f = ev[(ev["date"].dt.year == y)].reset_index(drop=True)
        hist = ev[ev["end1"] < pd.Timestamp(y + 1, 1, 1)]
        w = run_method(hedge, f, hist)
        s1, b1 = score(f, residual(f, w, 1), y in NO_SCHATZ)
        f5 = has(f, 5)
        s5, _ = score(f[f5], residual(f[f5], w[f5], 5), y in NO_SCHATZ)
        hr = np.nansum(w * f[[f"fdv01_{k}" for k in K]].to_numpy(), axis=1) / f["dv01_p"].to_numpy()
        out[y] = {"h1": s1, "h5": s5, "buckets": b1, "hedge_ratio": float(hr.mean()), "n": len(f)}
    return out


def baseline(name: str):
    return lambda ev, hist: weights(ev, name)


def decide(inc: dict, cand: dict) -> tuple[str, float, float, int]:
    """Règle du protocole : garder si la moyenne des plis baisse d'au moins 1 % ET au moins 5 plis sur 7 s'améliorent."""
    mi, mc = (np.mean([v["h1"] for v in x.values()]) for x in (inc, cand))
    better = sum(cand[y]["h1"] < inc[y]["h1"] for y in inc)
    return ("keep" if mc <= 0.99 * mi and better >= 5 else "discard"), float(mi), float(mc), better


def dm_hln(e_m: np.ndarray, e_b: np.ndarray, ev: pd.DataFrame, lags: int = 5) -> tuple[float, float]:
    """Diebold-Mariano unilatéral (méthode meilleure que la barre), correction HLN, Newey-West `lags` retards, sur la
    série quotidienne d = moyenne sur les tranches du jour de (moyenne des e_m² − moyenne des e_b²)."""
    df = pd.DataFrame({"date": ev["date"].to_numpy(), "b": ev["bucket"].to_numpy(), "d": e_m ** 2 - e_b ** 2})
    d = df.groupby(["date", "b"])["d"].mean().groupby(level=0).mean().to_numpy()
    n, x = len(d), d - d.mean()
    v = x @ x / n + 2 * sum((1 - j / (lags + 1)) * (x[j:] @ x[:-j]) / n for j in range(1, lags + 1))
    stat = d.mean() / np.sqrt(v / n) * np.sqrt((n - 1) / n)  # HLN pour h = 1
    return float(stat), float(sst.t.cdf(stat, df=n - 1))


# ---------------------------------------------------------------- commandes
def _inputs() -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    for p in (R.PANEL, R.RAW, B.RAW_FILES["bbk_sv"]):
        if not p.exists():
            raise SystemExit(f"absent : {p.relative_to(B.ROOT)} — lancer breakeven fetch, bund_rv fetch, bund_rv build")
    end = cutoff()
    panel = pd.read_parquet(R.PANEL)
    sv = pd.read_parquet(B.RAW_FILES["bbk_sv"])
    return (panel[(panel["date"] >= DEV_START) & (panel["date"] <= end)], sv[sv["date"] <= end],
            static(pd.read_parquet(R.RAW)))


def cmd_build() -> int:
    panel, sv, st = _inputs()
    b = day_bonds(panel, st)
    ev = events(b, futures(b, sv), sv)
    EVENTS.parent.mkdir(parents=True, exist_ok=True)
    ev.to_parquet(EVENTS, index=False)
    print(f"écrit {EVENTS.relative_to(B.ROOT)} : {len(ev)} événements, {ev['date'].min().date()} → {ev['date'].max().date()}")
    print(ev.groupby([ev["date"].dt.year, "bucket"]).size().unstack(fill_value=0).to_string())
    return 0


def load_events() -> pd.DataFrame:
    if not EVENTS.exists():
        cmd_build()
    ev = pd.read_parquet(EVENTS)
    guard_dates(ev)
    return ev


def cmd_price(isin: str, date: str) -> int:
    """Prix et rendement modèle (courbe Svensson du jour décalée, comme bund_rv), écart, z, carry/roll 3 mois, DV01."""
    if not R.PANEL.exists():
        print("absent : lancer `python -m src.bund_rv build`", file=sys.stderr)
        return 1
    p = pd.read_parquet(R.PANEL)
    r = p[(p["isin"] == isin) & (p["date"] == pd.Timestamp(date))]
    if r.empty or r["resid_bp"].isna().all():
        print(f"{isin} non coté (ou cotation rejetée) le {date}", file=sys.stderr)
        return 1
    r = r.iloc[0]
    cd = R.coupon_dates(r["maturity"])
    _, cf, ai, e = R.flows(r["coupon"], cd, B._settle(r["date"]))
    adj = 0.0 if np.isnan(r["dirty"]) else r["dirty"] - r["clean"] - ai
    cf[0] += adj
    model_clean = (cf * (1 + r["model"] / 100) ** -e).sum() - ai - adj
    print(f"{isin}  coupon {r['coupon']:.3f} %  échéance {r['maturity'].date()}  au {r['date'].date()} ({r['years']:.2f} ans)")
    print(f"coté   : clean {r['clean']:.3f}  rendement {r['yield']:.3f} %")
    print(f"modèle : clean {model_clean:.3f}  rendement {r['model']:.3f} %   (courbe Svensson Bundesbank décalée de la médiane du jour)")
    print(f"écart {r['resid_bp']:+.2f} bp (> 0 = bon marché)  z {r['z']:+.2f}  carry 3m {r['carry_bp']:+.2f} bp  "
          f"roll 3m {r['roll_bp']:+.2f} bp  DV01 {R._dv01(r['coupon'], r['maturity'], r['date'], r['yield']):.4f}")
    return 0


def _table(res: dict) -> str:
    rows = {y: {"h1": v["h1"], "h5": v["h5"], "hedge_ratio": v["hedge_ratio"], "n": v["n"], **v["buckets"]} for y, v in res.items()}
    t = pd.DataFrame(rows).T
    t.loc["mean"] = t.mean()
    return t.round(4).to_string()


def cmd_baselines() -> int:
    ev = load_events()
    means = {}
    for name in ("B1", "B2", "B3"):
        res = dev_folds(baseline(name), ev)
        means[name] = np.mean([v["h1"] for v in res.values()])
        print(f"\n{name} (RMS du résidu en bp, H = 1 et 5 jours, tranches 2016-2019 sans Schatz)\n{_table(res)}")
    print("\nbarre = " + min(means, key=means.get) + " " + json.dumps({k: round(v, 4) for k, v in means.items()}))
    return 0


def cmd_metric(incumbent: str | None = None) -> int:
    if not freeze_gate():
        return 1
    from src import rfq_hedge_method as M
    ev = load_events()
    ev = ev[ev["date"] < TEST_START]
    res = dev_folds(M.hedge, ev)
    print(_table(res))
    mean = float(np.mean([v["h1"] for v in res.values()]))
    b1 = float(np.mean([v["hedge_ratio"] for v in dev_folds(baseline("B1"), ev).values()]))
    hr = float(np.mean([v["hedge_ratio"] for v in res.values()]))
    if hr < 0.9 * b1:
        print(f"ALERTE : ratio de couverture moyen {hr:.3f} < 0,9 × B1 ({b1:.3f})")
    if incumbent:
        path = Path(incumbent)
        cand = {str(y): v for y, v in res.items()}
        path.with_name("candidate.json").write_text(json.dumps(cand))
        if path.exists():
            d, mi, mc, better = decide(json.loads(path.read_text()), cand)
            print(f"décision protocole : {d} (moyenne {mi:.4f} -> {mc:.4f}, {better}/7 plis meilleurs)")
    print(f"METRIC {mean:.4f}")
    return 0


def control_real(ev: pd.DataFrame, ws: dict) -> pd.DataFrame | None:
    """H = 2 jours, futures réels (settlements Eurex) contre synthétiques, sur les jours où Eurex est disponible."""
    if not F.RAW_SETTLE.exists():
        return None
    st = pd.read_parquet(F.RAW_SETTLE).set_index(["date", "contract", "delivery"])["settle"]
    dF = np.column_stack([st.reindex(pd.MultiIndex.from_arrays([ev["end2"], [k] * len(ev), ev["delivery"]])).to_numpy()
                          - st.reindex(pd.MultiIndex.from_arrays([ev["date"], [k] * len(ev), ev["delivery"]])).to_numpy()
                          for k in K])
    rows = {}
    for name, w in ws.items():
        used = (w != 0)
        ok = ev["dprice2"].notna().to_numpy() & ~(used & ~np.isfinite(dF)).any(axis=1)
        if not ok.any():
            return None
        e = ev[ok].reset_index(drop=True)
        rows[name] = {"n": int(ok.sum()), "synthetic": score(e, residual(e, w[ok], 2))[0],
                      "real": score(e, residual(e, w[ok], 2, dF[ok]))[0]}
    return pd.DataFrame(rows).T


def cmd_test() -> int:
    if not loop_closed():
        print("refusé : pas de commit de clôture de la boucle", file=sys.stderr)
        return 1
    if not freeze_gate():
        return 1
    from src import rfq_hedge_method as M
    if not EVENTS.exists() or pd.read_parquet(EVENTS, columns=["date"])["date"].max() < TEST_START:
        cmd_build()
    ev = load_events()
    test = ev[(ev["date"] >= TEST_START) & (ev["end1"] <= TEST_END)].reset_index(drop=True)
    hist = ev[ev["end1"] <= TEST_END]
    bar = BAR
    ws = {"method": run_method(M.hedge, test, hist), **{n: weights(test, n) for n in ("B1", "B2", "B3")}}
    out, e = {}, {}
    for name, w in ws.items():
        e[name] = residual(test, w, 1)
        t5 = has(test, 5) & (test["end5"] <= TEST_END).to_numpy()
        s1, bk = score(test, e[name])
        hr = np.nansum(w * test[[f"fdv01_{k}" for k in K]].to_numpy(), axis=1) / test["dv01_p"].to_numpy()
        out[name] = {"h1": s1, "h5": score(test[t5], residual(test[t5], w[t5], 5))[0], "hedge_ratio": hr.mean(), **bk}
    print(f"Test {test['date'].min().date()} → {test['date'].max().date()}, {len(test)} événements")
    print(pd.DataFrame(out).T.round(4).to_string())
    stat, p = dm_hln(e["method"], e[bar], test)
    ratio = out["method"]["h1"] / out[bar]["h1"]
    verdict = ("amélioration réelle" if ratio <= 0.95 and p < 0.05 else "réelle mais petite" if p < 0.05
               else "pas d'amélioration")
    print(f"\nbarre {bar} : RMS méthode / barre = {ratio:.4f} ; DM-HLN unilatéral stat {stat:.3f}, p = {p:.4f} -> {verdict}")
    if (c := control_real(test, ws)) is not None:
        print("\nContrôle H = 2 jours, futures Eurex réels (settlement) contre synthétiques, mêmes événements :")
        print(c.round(4).to_string())
    return 0


if __name__ == "__main__":
    a = sys.argv[1:]
    if a[:1] == ["price"] and len(a) == 3:
        sys.exit(cmd_price(a[1], a[2]))
    if a[:1] == ["metric"]:
        sys.exit(cmd_metric(a[2] if a[1:2] == ["--incumbent"] and len(a) == 3 else None))
    cmds = {"build": cmd_build, "baselines": cmd_baselines, "test": cmd_test}
    if len(a) != 1 or a[0] not in cmds:
        print("usage: python -m src.rfq_hedge {build | price <isin> <date> | baselines | metric [--incumbent f.json] | test}",
              file=sys.stderr)
        sys.exit(2)
    sys.exit(cmds[a[0]]())
