"""Futures Bund Eurex (Schatz FGBS, Bobl FGBM, Bund FGBL, Buxl FGBX) : facteur de conversion, base brute et nette,
repo implicite, titre le moins cher à livrer (CTD). Données publiques Eurex, Bundesbank et BCE.

Formes :
- facteurs `factors(csv Eurex)` : contract (FGBL…), delivery (date de livraison), isin, coupon (%), maturity, cf (Eurex)
- settlements `RAW_SETTLE` : date (séance), contract, delivery, settle (prix de règlement quotidien Eurex)
- prix `RAW_PX` (BBSSY) : date, isin, clean, dirty (pour 100 de nominal)
- repo `RAW_REPO` : date, repo (%, €STR ACT/360)
- base `basis(fx, fut, px, repo)` : fut × fx × px + gross, carry, net (points de prix pour 100), implied_repo (%,
  ACT/360), ctd (repo implicite le plus haut du contrat et de la livraison ce jour-là)
Sources, formules et limites : `docs/bund-futures.md`.
Usage : python -m src.bund_futures {fetch|check|basis}
"""
from __future__ import annotations

import io
import sys

import numpy as np
import pandas as pd
import requests

from src import breakeven as B
from src import bund_rv as R
from src import egb as E

EUREX = "https://www.eurex.com"
CF_CSV = EUREX + "/resource/blob/2845860/bfa5feb81a752b004b116e4ec340a6f7/data/deliverable-bonds-and-conversion-factors.csv"
STATS = EUREX + "/api/v1/overallstatistics/{pid}"   # API JSON des pages produit eurex.com (≈ 50 séances d'historique)
ESTR = "https://data-api.ecb.europa.eu/service/data/EST/B.EU000A2X2A25.WT"
PRODUCTS = {"FGBS": 34678, "FGBM": 2655738, "FGBL": 34656, "FGBX": 42066}  # identifiants produit de cette API
RAW_CF = E.RAW_DIR / "eurex_cf.parquet"
RAW_SETTLE = E.RAW_DIR / "eurex_settle.parquet"
RAW_PX = E.RAW_DIR / "bbssy_deliverables.parquet"
RAW_REPO = E.RAW_DIR / "estr.parquet"
OUT = B.ROOT / "data" / "processed" / "bund_futures_basis.parquet"


def notional(contract: str) -> float:
    return 4.0 if contract == "FGBX" else 6.0  # coupon notionnel ; Buxl 4 %, les autres contrats annuels EUR 6 %


def delivery_date(ltd: pd.Timestamp) -> pd.Timestamp:
    """Le 10 du mois de livraison, ou le jour ouvré suivant (Eurex) ; ltd = dernier jour de négociation."""
    return pd.Timestamp(ltd.year, ltd.month, 10) + pd.offsets.BDay(0)


def factors(src) -> pd.DataFrame:
    """Table Eurex « Deliverable Bonds and Conversion Factors » (CSV ';', contrat « FGBL SI 20270308 PS »)."""
    t = pd.read_csv(src, sep=";")
    t.columns = ["name", "isin", "coupon", "maturity", "cf"]
    ltd = pd.to_datetime(t["name"].str.split().str[2])
    return pd.DataFrame({"contract": t["name"].str.split().str[0], "delivery": ltd.map(delivery_date), "isin": t["isin"],
                         "coupon": t["coupon"].astype(float), "maturity": pd.to_datetime(t["maturity"], format="%d.%m.%Y"),
                         "cf": t["cf"].astype(float)})


def conversion_factor(c: float, mat: pd.Timestamp, dd: pd.Timestamp, nc: float, irregular: tuple | None = None) -> float:
    """Formule Eurex pour les titres EUR à coupon annuel (notations de la fiche Eurex). irregular = (début des intérêts,
    date du premier coupon) d'un premier coupon irrégulier, sinon None."""
    n = mat.year - dd.year + 1
    while (ncd := mat - pd.DateOffset(years=n)) <= dd:
        n -= 1
    n1, n2 = ncd - pd.DateOffset(years=1), ncd - pd.DateOffset(years=2)
    lcd = irregular[0] if irregular and irregular[1] >= ncd else n1  # 1er coupon encore à venir : début des intérêts
    de, di = (n1 - dd).days, (n1 - lcd).days
    act1 = (ncd - n1).days if de < 0 else (n1 - n2).days
    act2 = (ncd - n1).days if di < 0 else (n1 - n2).days
    v = 1 / (1 + nc / 100)
    return v ** (1 + de / act1) * (c / 100 * di / act2 + c / nc * (1 + nc / 100 - v ** n) + v ** n) \
        - c / 100 * (di / act2 - de / act1)


def interest_start(c: float, mat: pd.Timestamp, d: pd.Timestamp, accrued: float) -> tuple | None:
    """(début des intérêts, date du premier coupon) d'un premier coupon irrégulier, depuis le coupon couru publié
    (sale − clean) à la séance d ; None si le couru est régulier à une demi-journée près."""
    cd = R.coupon_dates(mat)
    s = np.datetime64(B._settle(d).date())
    ai = R.flows(c, cd, B._settle(d))[2]
    if c == 0 or abs(accrued - ai) < c / 730:
        return None
    i = np.searchsorted(cd, s, side="right")
    # shortcut: premier coupon = coupon suivant le règlement ; faux avant le 1er anniversaire d'un premier coupon long.
    # couru en trop (premier coupon long) : sur la quasi-période précédente ; en moins (court) : sur la période en cours
    period = (cd[i - 1] - cd[i - 2] if accrued > ai else cd[i] - cd[i - 1]).astype(float)
    return pd.Timestamp(cd[i - 1]) - pd.Timedelta(days=round((accrued - ai) / c * period)), pd.Timestamp(cd[i])


def _row(c, mat, d, dd, clean, dirty, settle, k, r):
    """(gross, carry, net, implied_repo) d'un titre livrable, achat au règlement de d, livraison en dd."""
    cd = R.coupon_dates(mat)
    s = B._settle(d)
    _, cf, ai, _ = R.flows(c, cd, s)
    # shortcut: écart publié − régulier supposé constant jusqu'au 1er coupon ; faux avant le 1er anniversaire d'un
    # premier coupon long (titre de quelques semaines), à revoir si un tel titre entre dans un panier.
    adj = 0.0 if np.isnan(dirty) else dirty - clean - ai
    ai += adj
    nxt = cd[np.searchsorted(cd, np.datetime64(s.date()), side="right")]
    paid = nxt <= np.datetime64(dd.date())
    cpn = cf[0] + adj if paid else 0.0
    ai_dd = R.flows(c, cd, dd)[2] + (0.0 if paid else adj)
    days, d2 = (dd - s).days, (dd - pd.Timestamp(nxt)).days if paid else 0
    dirty = clean + ai
    invoice = settle * k + ai_dd
    # coupon intermédiaire réinvesti au même taux jusqu'à la livraison, ACT/360 comme le repo
    irr = 36000 * (invoice + cpn - dirty) / (dirty * days - cpn * d2)
    carry = ai_dd + cpn * (1 + r / 100 * d2 / 360) - ai - dirty * r / 100 * days / 360
    gross = clean - settle * k
    return gross, carry, gross - carry, irr


def basis(fx: pd.DataFrame, fut: pd.DataFrame, px: pd.DataFrame, repo: pd.DataFrame) -> pd.DataFrame:
    b = fut.merge(fx, on=["contract", "delivery"]).merge(px, on=["date", "isin"])
    # shortcut: €STR comme taux de repo GC ; le GC Bund cote quelques bp sous €STR et un titre spécial bien plus bas.
    b = pd.merge_asof(b.sort_values("date"), repo.sort_values("date"), on="date")
    b = b[[B._settle(d) < dd for d, dd in zip(b["date"], b["delivery"])]].reset_index(drop=True)
    out = [_row(*x) for x in zip(b["coupon"], b["maturity"], b["date"], b["delivery"], b["clean"], b["dirty"],
                                 b["settle"], b["cf"], b["repo"])]
    b[["gross", "carry", "net", "implied_repo"]] = pd.DataFrame(out, index=b.index, columns=range(4))
    best = b.groupby(["date", "contract", "delivery"])["implied_repo"].transform("max")
    b["ctd"] = b["implied_repo"] == best
    return b.sort_values(["date", "contract", "delivery", "implied_repo"], ascending=[True, True, True, False],
                         ignore_index=True)


# ---------------------------------------------------------------- commandes
def _append(path, new: pd.DataFrame, key: list[str]) -> pd.DataFrame:
    """Ajoute au fichier brut existant : Eurex ne garde que ≈ 50 séances et les paniers des contrats en cours."""
    if path.exists():
        new = pd.concat([pd.read_parquet(path), new]).drop_duplicates(key, keep="last")
    path.parent.mkdir(parents=True, exist_ok=True)
    new.sort_values(key).to_parquet(path, index=False)
    return new


def _settles() -> pd.DataFrame:
    rows = []
    for contract, pid in PRODUCTS.items():
        get = lambda **p: B._get(STATS.format(pid=pid), {"filtertype": "overview", **p})  # noqa: E731
        r = get(busdate=pd.Timestamp.today().strftime("%Y%m%d"))
        r.raise_for_status()
        for day in r.json()["header"]["tradingDates"]:
            d = pd.to_datetime(day, format="%d-%m-%Y %H:%M").normalize()
            r = get(busdate=d.strftime("%Y%m%d"))
            r.raise_for_status()
            rows += [(d, contract, delivery_date(pd.Timestamp(x["date"])), x["dSettle"])
                     for x in r.json()["dataRows"] if x.get("dSettle")]
    return pd.DataFrame(rows, columns=["date", "contract", "delivery", "settle"])


def cmd_fetch() -> int:
    r = B._get(CF_CSV)
    r.raise_for_status()
    fx = _append(RAW_CF, factors(io.StringIO(r.text)), ["contract", "delivery", "isin"])
    fut = _append(RAW_SETTLE, _settles(), ["date", "contract", "delivery"])
    start = fut["date"].min().strftime("%Y-%m-%d")
    raw = B._bbk_csv("BBSSY", "D.KCP+KDP.EUR...A", startPeriod=start).dropna(subset=["OBS_VALUE"])
    raw = raw[raw["BBK_SEIS_ISIN"].isin(fx["isin"])]
    px = raw.pivot_table(index=["TIME_PERIOD", "BBK_SEIS_ISIN"], columns="BBK_SEIS_ITEM", values="OBS_VALUE").reset_index()
    px = pd.DataFrame({"date": pd.to_datetime(px["TIME_PERIOD"]), "isin": px["BBK_SEIS_ISIN"], "clean": px["KCP"],
                       "dirty": px.get("KDP", np.nan)})
    px = _append(RAW_PX, px, ["date", "isin"])
    e = B._ecb_csv(ESTR, startPeriod=start)
    repo = _append(RAW_REPO, pd.DataFrame({"date": pd.to_datetime(e["TIME_PERIOD"]), "repo": e["OBS_VALUE"].astype(float)}),
                   ["date"])
    print(f"écrit {RAW_CF.relative_to(B.ROOT)} ({len(fx)} lignes, livraisons {sorted(fx['delivery'].dt.date.unique())})")
    for p, df in ((RAW_SETTLE, fut), (RAW_PX, px), (RAW_REPO, repo)):
        print(f"écrit {p.relative_to(B.ROOT)} ({len(df)} lignes, {df['date'].min().date()} → {df['date'].max().date()})")
    return 0


def _load() -> list[pd.DataFrame] | None:
    paths = (RAW_CF, RAW_SETTLE, RAW_PX, RAW_REPO)
    if missing := [str(p.relative_to(B.ROOT)) for p in paths if not p.exists()]:
        print(f"absent : {missing} — lancer `python -m src.bund_futures fetch`", file=sys.stderr)
        return None
    return [pd.read_parquet(p) for p in paths]


def starts(fx: pd.DataFrame, px: pd.DataFrame) -> dict:
    """isin -> (début des intérêts, premier coupon) d'un premier coupon irrégulier, depuis la dernière cotation BBSSY
    avec prix sale."""
    last = px.dropna(subset=["dirty"]).sort_values("date").groupby("isin").tail(1).merge(fx.drop_duplicates("isin"))
    return {r.isin: s for r in last.itertuples()
            if (s := interest_start(r.coupon, r.maturity, r.date, r.dirty - r.clean)) is not None}


def cmd_check() -> int:
    """Facteurs recalculés contre la table Eurex, contrats Bund (BTP et CONF : autre formule, hors champ)."""
    if (loaded := _load()) is None:
        return 1
    fx, _, px, _ = loaded
    fx = fx[fx["contract"].isin(PRODUCTS)].copy()
    st = starts(fx, px)
    fx["mine"] = [conversion_factor(r.coupon, r.maturity, r.delivery, notional(r.contract), st.get(r.isin))
                  for r in fx.itertuples()]
    fx["err"] = (fx["mine"] - fx["cf"]).abs()
    print(f"Premier coupon irrégulier (couru BBSSY), début des intérêts → 1er coupon : "
          f"{ {k: f'{a.date()} → {b.date()}' for k, (a, b) in st.items()} }")
    print(fx.groupby("contract")["err"].agg(n="size", max_err="max", ok=lambda e: (e < 1e-6).sum()).to_string())
    return 0 if fx["err"].max() < 1e-6 else 1


def cmd_basis() -> int:
    if (loaded := _load()) is None:
        return 1
    b = basis(*loaded)
    OUT.parent.mkdir(parents=True, exist_ok=True)
    b.to_parquet(OUT, index=False)
    d = b["date"].max()
    t = b[b["date"] == d]
    print(f"écrit {OUT.relative_to(B.ROOT)} ({len(b)} lignes, {b['date'].min().date()} → {d.date()})")
    print(f"\nBase au {d.date()} : settle Eurex, prix BBSSY, repo €STR {t['repo'].iloc[0]:.3f} % ; gross, carry, net en "
          "points pour 100 ; repo implicite ACT/360 ; * = CTD")
    print("Prix BBSSY non synchrones avec le settlement de 17:15 : le niveau de net et implied_repo n'est pas "
          "exécutable, le classement dans un panier l'est davantage (docs/bund-futures.md).")
    t = t.assign(ctd=np.where(t["ctd"], "*", ""), delivery=t["delivery"].dt.date, maturity=t["maturity"].dt.date)
    cols = ["contract", "delivery", "settle", "isin", "coupon", "maturity", "cf", "clean", "gross", "carry", "net",
            "implied_repo", "ctd"]
    print(t[cols].to_string(index=False, float_format=lambda v: f"{v:.4f}"))
    return 0


if __name__ == "__main__":
    cmds = {"fetch": cmd_fetch, "check": cmd_check, "basis": cmd_basis}
    if sys.argv[1:] not in [[c] for c in cmds]:
        print(f"usage: python -m src.bund_futures {{{'|'.join(cmds)}}}", file=sys.stderr)
        sys.exit(2)
    try:
        sys.exit(cmds[sys.argv[1]]())
    except requests.RequestException as e:
        print(f"erreur réseau : {type(e).__name__}", file=sys.stderr)
        sys.exit(1)
