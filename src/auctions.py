"""Adjudications EGB, v1 : DE (XLSX Finanzagentur depuis 1999) et ES (fiches HTML Tesoro depuis 2014), en lignes
d'observation longues ; concession d'adjudication sur la courbe Bund (exploratoire).

Formes :
- brut DE `data/raw/auctions/de_emissionshistorie_en.xlsx` (octets servis) ; brut ES `es_entries.parquet` : entry_id,
  type, url, retrieved_at, label, text (paires de chaque fiche)
- large `parse_de` / `parse_es` : une ligne par adjudication et titre, COLS
- long `observations` -> `data/processed/auctions.parquet` : date, series_id, field, value, available_at (UTC) + COLS
Sources, available_at et protocole de l'étude : `docs/auctions.md`.
Usage : python -m src.auctions {fetch|build|concession}   (concession : après `python -m src.bund_rv build`)
"""
from __future__ import annotations

import io
import itertools
import re
import sys
from collections.abc import Callable, Iterator

import lxml.html
import numpy as np
import pandas as pd
import requests
import statsmodels.api as sm

from src import breakeven as B
from src import bund_rv as R
from src.flash_vintages import Fetcher
from src.schema import Schema, check_frame

RAW_DIR = B.ROOT / "data" / "raw" / "auctions"
DE_RAW = RAW_DIR / "de_emissionshistorie_en.xlsx"
ES_RAW = RAW_DIR / "es_entries.parquet"
OUT = B.ROOT / "data" / "processed" / "auctions.parquet"
SNAPSHOT = "auction_observations.csv"
DE_URL = ("https://www.deutsche-finanzagentur.de/fileadmin/user_upload/Institutionelle-investoren/auktionen/"
          "emissionshistorie_en.xlsx")
ES_PORTLET = "_es_tesoro_subastas_web_TesoroSubastasWebPortlet_INSTANCE_lgqt_"
ES_PAGE = ("https://www.tesoro.es/en/deuda-publica/subastas/resultados-subastas-anteriores?p_p_id="
           "es_tesoro_subastas_web_TesoroSubastasWebPortlet_INSTANCE_lgqt&p_p_lifecycle=0&p_p_state=normal&p_p_mode=view")
ES_RAW_COLS = ["entry_id", "type", "url", "retrieved_at", "label", "text"]
ES_TYPES = {"BONOS": "bono", "OBLIGACIONES": "obligacion", "INDEXADAS": "bono_ei", "LETRAS": "letra"}

MEASURES = ("offered_eur_m", "bid_eur_m", "allotted_eur_m", "noncomp_eur_m", "retained_eur_m", "bid_to_cover",
            "avg_price", "low_price", "avg_yield", "stop_yield", "tail_price")
ATTRS = ("office", "date", "instrument", "isin", "label", "coupon", "maturity", "new_or_reopening", "procedure",
         "available_at", "source_url", "retrieved_at")
COLS = [*ATTRS, *MEASURES[:-1]]
OBS = Schema("auctions.parquet", ("date", "series_id", "field", "value", *ATTRS), key=("series_id", "date"))
# Colonne du XLSX -> (champ, mot attendu dans l'en-tête sur 4 lignes) : une colonne déplacée échoue au parse.
DE_COLS = {1: ("date", "Date"), 2: ("isin", "ISIN"), 3: ("instrument", "Bond"), 4: ("coupon", "Coupon"),
           5: ("maturity", "Maturity"), 7: ("offered_eur_m", "volume"), 8: ("new_or_reopening", "Type"),
           9: ("procedure", "process"), 10: ("bid_eur_m", "Bids"), 12: ("noncomp_eur_m", "Non-"),
           13: ("allotted_eur_m", "Allotted"), 14: ("low_price", "Lowest"), 15: ("avg_price", "Weighted"),
           16: ("avg_yield", "Yield"), 17: ("retained_eur_m", "Retention"), 18: ("bid_to_cover", "Bid-to-")}
ES_FIELDS = {"Nominal bid amount": "bid_eur_m", "Nominal allotted amount": "allotted_eur_m",
             "Non-competitive bids (nominal)": "noncomp_eur_m", "Cover ratio": "bid_to_cover",
             "Stop-out price": "low_price", "Weighted average rate": "avg_yield"}

# Étude (docs/auctions.md, fixé avant le run) : échantillon, fenêtres en cotations valides, retards Newey-West.
STUDY, EXCLUDED = ("bund", "bobl", "schatz"), ("OH", "Syn")
PRE, POST, NW_LAGS = 5, 5, 4
REGRESSORS = ("bid_offer", "tail_bp", "retained_share")


def _at(dates: pd.Series, hour: int, tz: str) -> pd.Series:
    return (pd.to_datetime(dates).dt.normalize() + pd.Timedelta(hours=hour)).dt.tz_localize(tz).dt.tz_convert("UTC")


# ---------------------------------------------------------------- DE
def parse_de(xlsx: bytes, retrieved_at: pd.Timestamp) -> pd.DataFrame:
    """XLSX « Auction Results since 1999 » -> une ligne par adjudication et ISIN (adjudications, multi-ISIN, OH, Syn)."""
    x = pd.read_excel(io.BytesIO(xlsx), header=None, dtype=object)
    h = x.index[x[2].astype(str).str.strip().eq("ISIN")]
    if len(h) != 1:
        raise ValueError("XLSX DE : en-tête « ISIN » introuvable")
    head = x.loc[h[0]:h[0] + 3].fillna("").astype(str).agg(" ".join)
    bad = [name for c, (name, word) in DE_COLS.items() if word not in head.get(c, "")]
    if bad:
        raise ValueError(f"XLSX DE : colonnes déplacées {bad}")
    # Lignes de données = ISIN valide ; écarte en-têtes, notes et les 2 « USD-Bond » (montants en USD).
    d = x[x[2].astype(str).str.fullmatch(r"[A-Z]{2}[A-Z0-9]{9}\d") & x[3].ne("USD-Bond")]
    w = d[list(DE_COLS)].set_axis([n for n, _ in DE_COLS.values()], axis=1).reset_index(drop=True)
    w["date"], w["maturity"] = pd.to_datetime(w["date"]), pd.to_datetime(w["maturity"])
    w["coupon"] = pd.to_numeric(w["coupon"]) * 100  # le XLSX donne 0.03 pour 3 %
    for m in MEASURES[:-1]:
        w[m] = pd.to_numeric(w[m]) if m in w else np.nan
    w["office"], w["label"], w["instrument"] = "de", w["isin"], w["instrument"].str.lower()
    # shortcut: délai mesuré une fois (XLSX vu à 11:40 CET pour une clôture à 11:30) ; remplacer par le relevé en direct.
    w["available_at"] = _at(w["date"], 12, "Europe/Berlin")
    w["source_url"], w["retrieved_at"] = DE_URL, retrieved_at
    return w[COLS]


# ---------------------------------------------------------------- ES
def es_url(**params) -> str:
    return ES_PAGE + "".join(f"&{ES_PORTLET}{k}={v}" for k, v in params.items())


def es_number(s: str) -> float:
    """« 3.898,69 », « 98,23 », « 336.93 » (2e tour), « -0,123 » : le dernier séparateur est la décimale.
    « [1] », « - » -> NaN."""
    s = s.strip()
    if not re.fullmatch(r"-?\d[\d.,]*", s):
        return np.nan
    i = max(s.rfind(","), s.rfind("."))
    return float(s) if i < 0 else float(re.sub(r"[.,]", "", s[:i]) + "." + s[i + 1:])


def es_listing(html: str) -> list[tuple[int, str]]:
    """Page d'archive -> (entry_id, type) des fiches, dans l'ordre, sans doublon."""
    found = re.findall(rf"entryId=(\d+)&(?:amp;)?{re.escape(ES_PORTLET)}type=(\w+)", html)
    return list(dict.fromkeys((int(i), t) for i, t in found))


def parse_es_entry(html: str) -> list[tuple[str, str]]:
    """Fiche d'adjudication -> paires (étiquette, texte) des lignes à deux cellules."""
    rows = [[c.text_content().strip() for c in tr.xpath("./th|./td")] for tr in lxml.html.fromstring(html).xpath("//table//tr")]
    return [(r[0], r[1]) for r in rows if len(r) == 2]


def fetch_es(get: Callable[[str], str], known: set[int]) -> Iterator[pd.DataFrame]:
    """Pages d'archive jusqu'à la première vide ; une trame brute par page, fiches de `known` sautées."""
    for cur in itertools.count(1):
        entries = es_listing(get(es_url(cur=cur)))
        if not entries:
            return
        rows = []
        for i, t in entries:
            if i in known:
                continue
            url = es_url(entryId=i, type=t)
            pairs, at = parse_es_entry(get(url)), pd.Timestamp.now(tz="UTC")
            if not pairs:
                print(f"fiche ES {i} sans tableau, reprise au prochain fetch", file=sys.stderr)
            rows += [(i, t, url, at, k, v) for k, v in pairs]
        yield pd.DataFrame(rows, columns=ES_RAW_COLS)


def parse_es(raw: pd.DataFrame) -> pd.DataFrame:
    """Brut ES -> une ligne par fiche. Prix moyen ex-coupon (sinon, Letras, le seul publié) ; pas d'ISIN : label =
    échéance AAAAMMJJ + « _coupon »."""
    rows = []
    for i, g in raw.groupby("entry_id", sort=False):
        typ, url, at = g["type"].iloc[0], g["url"].iloc[0], g["retrieved_at"].min()
        d = dict(zip(g["label"][::-1], g["text"][::-1]))  # première occurrence d'une étiquette
        if not {"Auction date", "Maturity date"} <= d.keys():
            raise ValueError(f"fiche ES {i} sans date d'adjudication ou d'échéance")
        # Fiches à virgule décimale : « 1.500 » serait lu 1,5 par es_number ; aucun montant stocké n'a cette forme au
        # 2026-12-13 (les 66 cas à 3 chiffres sont des 2e tours non stockés ou des « 0,002 »), on refuse s'il en vient.
        odd = [k for k, f in ES_FIELDS.items() if f.endswith("_eur_m") and re.fullmatch(r"-?\d{1,3}\.\d{3}", d.get(k, ""))]
        if odd:
            raise ValueError(f"fiche ES {i} : montant ambigu (milliers ou décimales ?) {[(k, d[k]) for k in odd]}")
        mat = pd.to_datetime(d["Maturity date"], format="%m/%d/%Y")
        c = re.search(r"\d+(?:[.,]\d+)?", d.get("Coupon", ""))  # « B 2.35% », « O  2,15% (TM 10y 3m) », « O €i 1 »
        coupon = es_number(c[0]) if c else np.nan
        rows.append({"office": "es", "date": pd.to_datetime(d["Auction date"], format="%m/%d/%Y"),
                     "instrument": ES_TYPES.get(typ, typ.lower()), "isin": np.nan,
                     "label": f"{mat:%Y%m%d}" + (f"_{coupon:g}" if c else ""), "coupon": coupon, "maturity": mat,
                     **{f: es_number(d.get(k, "")) for k, f in ES_FIELDS.items()},
                     "avg_price": es_number(d.get("Weighted average price (excoupon)", d.get("Weighted average price", ""))),
                     "stop_yield": es_number(d.get("Stop-out rate", d.get("Tipo de interés marginal", ""))),
                     "source_url": url, "retrieved_at": at})
    # Le Tesoro publie parfois la même adjudication sous deux fiches (5 cas de 2018 à 2023) : un doublon identique est
    # retiré, un doublon aux chiffres différents échoue dans check_frame.
    w = pd.DataFrame(rows).reindex(columns=COLS).drop_duplicates(["date", "label", *MEASURES[:-1]], ignore_index=True)
    # shortcut: « publié le jour même » non mesuré ; 13:00 Madrid prudent, à remplacer par le relevé en direct.
    w["available_at"] = _at(w["date"], 13, "Europe/Madrid")
    return w


# ---------------------------------------------------------------- forme longue
def observations(w: pd.DataFrame) -> pd.DataFrame:
    """Large -> lignes (date, series_id = auction_{office}_{label}_{field}, value) ; NaN non stockés ; contrat vérifié."""
    w = w.assign(tail_price=w["avg_price"] - w["low_price"])
    obs = w.melt(list(ATTRS), list(MEASURES), "field", "value").dropna(subset=["value"])
    obs["series_id"] = "auction_" + obs["office"] + "_" + obs["label"] + "_" + obs["field"]
    obs["value"] = obs["value"].astype(float)
    check_frame(obs, OBS)
    return obs.sort_values(["series_id", "date"], ignore_index=True)


# ---------------------------------------------------------------- concession Bund
def events(obs: pd.DataFrame) -> pd.DataFrame:
    """Adjudications DE du protocole, une ligne par (date, ISIN), avec bid_offer, tail_bp, retained_share."""
    de = obs[obs["office"].eq("de") & obs["instrument"].isin(STUDY) & ~obs["procedure"].isin(EXCLUDED)
             & (obs["date"] >= R.START)]
    w = de.pivot_table(index=["date", "isin", "instrument", "coupon", "maturity"], columns="field", values="value")
    w = w.reset_index().reindex(columns=["date", "isin", "instrument", "coupon", "maturity", *MEASURES])
    w["bid_offer"] = w["bid_eur_m"] / w["offered_eur_m"]
    w["retained_share"] = w["retained_eur_m"] / w["offered_eur_m"]
    w["tail_bp"] = [t / R._dv01(c, m, d, y) for t, c, m, d, y in
                    zip(w["tail_price"], w["coupon"], w["maturity"], w["date"], w["avg_yield"])]
    return w.sort_values("date", ignore_index=True)


def concession(ev: pd.DataFrame, panel: pd.DataFrame) -> pd.DataFrame:
    """concession_bp = resid(T−1) − resid(T−5), recovery_bp = resid(T+5) − resid(T), en cotations valides du même ISIN ;
    NaN sans cotation valide à T ou sans 5 cotations de part et d'autre."""
    q = panel.dropna(subset=["resid_bp"]).sort_values("date")
    series = {k: g.set_index("date")["resid_bp"] for k, g in q[q["isin"].isin(ev["isin"])].groupby("isin")}
    pre, post = [], []
    for isin, d in zip(ev["isin"], ev["date"]):
        x = series.get(isin, pd.Series(dtype=float, index=pd.DatetimeIndex([])))
        i = x.index.searchsorted(d)
        at = i < len(x) and x.index[i] == d
        pre.append(x.iloc[i - 1] - x.iloc[i - PRE] if at and i >= PRE else np.nan)
        post.append(x.iloc[i + POST] - x.iloc[i] if at and i + POST < len(x) else np.nan)
    return ev.assign(concession_bp=pre, recovery_bp=post)


def _hac(y, X):
    return sm.OLS(np.asarray(y, dtype=float), np.asarray(X, dtype=float)).fit(cov_type="HAC", cov_kwds={"maxlags": NW_LAGS})


def mean_table(ev: pd.DataFrame) -> pd.DataFrame:
    """Par mesure et instrument (et « all ») : n, moyenne (bp), t de Newey-West (constante, HAC NW_LAGS, ordre des dates)."""
    ev = ev.sort_values("date", kind="stable")
    rows = []
    for m in ("concession_bp", "recovery_bp"):
        for name, g in [*ev.groupby("instrument"), ("all", ev)]:
            y = g[m].dropna()
            if len(y):
                rows.append((m, name, len(y), y.mean(), _hac(y, np.ones(len(y))).tvalues[0]))
    return pd.DataFrame(rows, columns=["measure", "instrument", "n", "mean_bp", "t_nw"])


def regressions(ev: pd.DataFrame) -> pd.DataFrame:
    """Concession puis redressement sur constante + REGRESSORS, groupé, MCO avec HAC NW_LAGS ; lignes incomplètes écartées."""
    out = {}
    for m in ("concession_bp", "recovery_bp"):
        d = ev.sort_values("date", kind="stable").dropna(subset=[m, *REGRESSORS])
        f = _hac(d[m], sm.add_constant(d[list(REGRESSORS)].to_numpy(dtype=float), has_constant="add"))
        out[m] = pd.DataFrame({"coef": f.params, "t_nw": f.tvalues, "n": len(d)}, index=["const", *REGRESSORS])
    return pd.concat(out, names=["measure", "term"])


# ---------------------------------------------------------------- commandes
def cmd_fetch() -> int:
    RAW_DIR.mkdir(parents=True, exist_ok=True)
    f = Fetcher(network=True)  # 1 requête/s, jamais en parallèle

    def get(url: str) -> requests.Response:
        r = f.request(url)
        r.raise_for_status()
        return r

    DE_RAW.write_bytes(get(DE_URL).content)
    print(f"écrit {DE_RAW.relative_to(B.ROOT)}")
    parts = [pd.read_parquet(ES_RAW)] if ES_RAW.exists() else []
    known = set(parts[0]["entry_id"]) if parts else set()
    for new in fetch_es(lambda u: get(u).text, known):
        if len(new):  # écrit page par page : un fetch interrompu garde ce qu'il a lu
            parts.append(new)
            pd.concat(parts, ignore_index=True).to_parquet(ES_RAW, index=False)
            print(f"ES : {sum(p['entry_id'].nunique() for p in parts)} fiches", flush=True)
    print(f"écrit {ES_RAW.relative_to(B.ROOT)} ({len(known)} fiches déjà connues)")
    return 0


def cmd_build() -> int:
    missing = [p for p in (DE_RAW, ES_RAW) if not p.exists()]
    if missing:
        print(f"absent : {[str(p.relative_to(B.ROOT)) for p in missing]} — lancer auctions fetch", file=sys.stderr)
        return 1
    at = pd.Timestamp(DE_RAW.stat().st_mtime, unit="s", tz="UTC")
    w = pd.concat([parse_de(DE_RAW.read_bytes(), at), parse_es(pd.read_parquet(ES_RAW))], ignore_index=True)
    obs = observations(w)
    OUT.parent.mkdir(parents=True, exist_ok=True)
    obs.to_parquet(OUT, index=False)
    snap = obs[["series_id", "date", "value", "available_at"]].rename(columns={"date": "ref_period"})
    p = B.write_observations(snap, B.SNAPSHOT_DIR / SNAPSHOT, "egb_auctions", [DE_RAW, ES_RAW], [DE_RAW, ES_RAW])
    print(f"écrit {OUT.relative_to(B.ROOT)} et {p.relative_to(B.ROOT)}")
    for office, g in w.groupby("office"):
        print(f"{office} : {len(g)} adjudications-titres, {g['date'].min().date()} → {g['date'].max().date()}, "
              f"{int(obs['office'].eq(office).sum())} observations ; {g['instrument'].value_counts().to_dict()}")
    es = w[w["office"] == "es"]
    off = (es["bid_eur_m"] / es["allotted_eur_m"] - es["bid_to_cover"]).abs() > 0.01
    print(f"ES : cover ratio publié ≠ demandé / alloué (±0,01) sur {int(off.sum())} fiches sur {len(es)}")
    return 0


def cmd_concession() -> int:
    missing = [p for p in (OUT, R.PANEL) if not p.exists()]
    if missing:
        print(f"absent : {[str(p.relative_to(B.ROOT)) for p in missing]} — lancer auctions build et bund_rv build",
              file=sys.stderr)
        return 1
    ev = concession(events(pd.read_parquet(OUT)), pd.read_parquet(R.PANEL, columns=["date", "isin", "resid_bp"]))
    fmt = dict(float_format=lambda v: f"{v:.2f}")
    print("EXPLORATOIRE — protocole fixé dans docs/auctions.md avant ce run ; resid_bp > 0 = bon marché.")
    print(f"Concession = resid(T−{1})−resid(T−{PRE}), redressement = resid(T+{POST})−resid(T), cotations valides du même "
          f"ISIN ; t de Newey-West, {NW_LAGS} retards.\n")
    cov = ev.groupby(ev["date"].dt.year).agg(events=("isin", "size"), concession=("concession_bp", "count"),
                                             recovery=("recovery_bp", "count"))
    print("Couverture par année (adjudications du protocole, avec mesure ; survivance BBSSY)\n" + cov.to_string() + "\n")
    print(mean_table(ev).to_string(index=False, **fmt) + "\n")
    print("Régressions groupées bund + bobl + schatz\n" + regressions(ev).to_string(**fmt))
    return 0


if __name__ == "__main__":
    cmds = {"fetch": cmd_fetch, "build": cmd_build, "concession": cmd_concession}
    if sys.argv[1:] not in [[c] for c in cmds]:
        print(f"usage: python -m src.auctions {{{'|'.join(cmds)}}}", file=sys.stderr)
        sys.exit(2)
    try:
        sys.exit(cmds[sys.argv[1]]())
    except requests.RequestException as e:
        print(f"erreur réseau : {type(e).__name__}", file=sys.stderr)
        sys.exit(1)
