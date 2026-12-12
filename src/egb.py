"""Nominaux EGB : courbe Bund (zéro-coupon et pair) depuis Svensson Bundesbank, spreads pays contre Bund.

Sources, conditions et formules : `docs/assumptions.md`, section « Nominaux EGB ».
Usage : python -m src.egb {fetch|build|compare <cotations.csv> [<sortie.csv>]}   (après `python -m src.breakeven fetch`)
"""
from __future__ import annotations

import io
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import requests
from dateutil.easter import easter

from src import breakeven as B
from src.panel import target_holidays

PILLARS = (1, 2, 3, 5, 7, 10, 15, 20, 30)
RAW_DIR = B.ROOT / "data" / "raw" / "egb"
RAW_FILES = {"bde": RAW_DIR / "bde_ti_1_3.csv",          # CSV brut du Banco de España (latin-1)
             "irs": RAW_DIR / "ecb_irs_10y.parquet"}    # month, country, value
BDE_URL = "https://www.bde.es/webbe/es/estadisticas/compartido/datos/csv/ti_1_3.csv"
BDE_COLS = {"D_G0B1F0ZO": 5, "D_G0B1F0ZP": 10}           # bonos y obligaciones del Estado, 5 et 10 ans
IRS_KEY = "M.DE+FR+IT+ES.L.L40.CI.0000.EUR.N.Z"
MONTHS_ES = {m: i for i, m in enumerate(("ENE", "FEB", "MAR", "ABR", "MAY", "JUN", "JUL", "AGO", "SEP", "OCT", "NOV",
                                         "DIC"), 1)}
# Jours sans publication BdE : TARGET + fériés nationaux espagnols à date fixe + Jeudi saint.
ES_FIXED_HOLIDAYS = ((1, 6), (8, 15), (10, 12), (11, 1), (12, 6), (12, 8))
# shortcut: sans fériés régionaux ni reports du lundi, calendrier arrêté en 2035 (target_holidays) ; étendre au besoin.
BDE_HOLIDAYS = np.array(target_holidays(1987, 2035) + [pd.Timestamp(y, m, d) for y in range(1987, 2036)
                                                      for m, d in ES_FIXED_HOLIDAYS]
                        + [pd.Timestamp(easter(y)) - pd.Timedelta(days=3) for y in range(1987, 2036)],
                        dtype="datetime64[D]")
SNAPSHOTS = {"bund_nominal_de": "bund_curve_observations.csv", "egb_spreads": "egb_spreads_observations.csv"}


def bund_curve(sv: pd.DataFrame) -> pd.DataFrame:
    """Taux zéro-coupon continus (%) aux PILLARS et rendements au pair à coupon annuel (%), table longue."""
    t = np.arange(1, max(PILLARS) + 1, dtype=float)
    rows = []
    for d, p in zip(sv["date"], sv[B.SV_COLS].to_numpy(dtype=float)):
        z = B.svensson(p, t)
        disc = np.exp(-z * t / 100)
        for T in PILLARS:
            rows += [(d, f"bund_zc_{T}y", z[T - 1]), (d, f"bund_par_{T}y", 100 * (1 - disc[T - 1]) / disc[:T].sum())]
    return pd.DataFrame(rows, columns=["date", "series_id", "value"])


def parse_bde(text: str) -> pd.DataFrame:
    """CSV du Banco de España (en-tête de 6 lignes, dates « 07 DIC 2026 », « _ » = pas de cotation) -> date, tenor, value."""
    df = pd.read_csv(io.StringIO(text), skiprows=[1, 2, 3, 4, 5], dtype=str)
    df = df[df.iloc[:, 0].str.match(r"^\d{2} [A-Z]{3} \d{4}$", na=False)]
    d = df.iloc[:, 0].str.split(" ", expand=True)
    df.index = pd.to_datetime(pd.DataFrame({"year": d[2].astype(int), "month": d[1].map(MONTHS_ES), "day": d[0].astype(int)}))
    out = df[list(BDE_COLS)].rename(columns=BDE_COLS).replace("_", np.nan).astype(float).stack().dropna().rename("value")
    return out.rename_axis(["date", "tenor"]).reset_index()


def es_spreads(bde: pd.DataFrame, curve: pd.DataFrame) -> pd.DataFrame:
    """Rendement ES de référence − par Bund au même pilier (bp), jours communs ; disponible à J + 2 jours de publication
    BdE (hors week-ends et BDE_HOLIDAYS), 10:00 UTC."""
    par = curve[curve["series_id"].str.startswith("bund_par_")]
    par = par.assign(tenor=par["series_id"].str.extract(r"(\d+)y$")[0].astype(int))
    m = bde.merge(par[["date", "tenor", "value"]], on=["date", "tenor"], suffixes=("_es", "_de"))
    # shortcut: retard de 2 jours observé une seule fois (fichier du 2026-12-10 09:10 UTC arrêté au 08) ; à remesurer.
    # roll arrière : une cotation d'un jour férié espagnol (marché ouvert) compte depuis la veille, comme observé le 8 déc.
    pub = np.busday_offset(m["date"].to_numpy(dtype="datetime64[D]"), 2, roll="backward", holidays=BDE_HOLIDAYS)
    at = (pd.Series(pub.astype("datetime64[ns]"), index=m.index) + pd.Timedelta(hours=10)).dt.tz_localize("UTC")
    return pd.DataFrame({"date": m["date"], "series_id": "spread_es_de_" + m["tenor"].astype(str) + "y",
                         "value": 100 * (m["value_es"] - m["value_de"]), "available_at": at})


def irs_spreads(irs: pd.DataFrame) -> pd.DataFrame:
    """Spread 10 ans mensuel (bp) contre DE sur les rendements de convergence BCE ; disponible le 15 du mois suivant."""
    w = irs.pivot(index="month", columns="country", values="value")
    out = (100 * w.drop(columns="DE").sub(w["DE"], axis=0)).stack().dropna().rename("value").reset_index()
    # shortcut: date de publication BCE non mesurée ; le 15 de m+1 (minuit Berlin) est prudent, à affiner sur le calendrier BCE.
    at = (out["month"] + pd.offsets.MonthBegin(1) + pd.Timedelta(days=14)).dt.tz_localize("Europe/Berlin").dt.tz_convert("UTC")
    return pd.DataFrame({"date": out["month"], "series_id": "spread_" + out["country"].str.lower() + "_de_10y_m",
                         "value": out["value"], "available_at": at})


def _ytm(cf: np.ndarray, frac: float, dirty: float) -> float:
    try:
        return B.ytm(cf, frac, dirty)
    except ValueError:  # prix sans rendement dans [-50 %, 50 %] (faute de saisie, titre échu) : une ligne perdue, pas le passage
        return np.nan


def compare_quotes(q: pd.DataFrame, sv: pd.DataFrame, spreads: pd.DataFrame) -> pd.DataFrame:
    """Cotations (date, bond_id ISIN, maturity, coupon annuel %, price clean ou yield ISMA %) contre la courbe du jour.

    Modèle : rendement ISMA du prix actualisé sur la courbe Svensson Bundesbank de la date même ; hors DE (2 premières
    lettres de l'ISIN), plus le dernier spread `spread_{pays}_de_10y*` disponible avant le jour (minuit UTC).
    error_bp = 100·(rendement coté − rendement modèle). Sans courbe, sans spread ou prix inconvertible : NaN.
    """
    sv = sv.set_index("date")[B.SV_COLS]
    out = []
    for r in q.to_dict("records"):
        d = pd.Timestamp(r["date"]).tz_localize(None).normalize()
        s = B._settle(d)
        t, cf, ai, frac = B.cashflows(r["coupon"], pd.Timestamp(r["maturity"]), s)
        model = np.nan
        if d in sv.index:
            model = _ytm(cf, frac, (cf * np.exp(-B.svensson(sv.loc[d].to_numpy(), t) * t / 100)).sum())
        quote = _ytm(cf, frac, r["price"] + ai) if pd.notna(r.get("price")) else r.get("yield", np.nan)
        cc = r["bond_id"][:2].lower()
        if cc != "de":
            sp = spreads[spreads["series_id"].str.startswith(f"spread_{cc}_de_10y")
                         & (spreads["available_at"] <= d.tz_localize("UTC"))]
            model += sp.sort_values("date")["value"].iloc[-1] / 100 if len(sp) else np.nan
        out.append((t[-1], quote, model))
    res = pd.DataFrame(out, columns=["years", "quote_yield", "model_yield"], index=q.index)
    return q.join(res).assign(error_bp=lambda x: 100 * (x["quote_yield"] - x["model_yield"]))


def error_table(res: pd.DataFrame) -> pd.DataFrame:
    """Erreur (bp) par date, émetteur et segment de durée résiduelle ; titres à moins d'un an exclus."""
    res = res.assign(issuer=res["bond_id"].str[:2], bucket=pd.cut(res["years"], [1, 3.5, 7.5, 15, 50],
                                                                  labels=["2y", "5y", "10y", "30y"]))
    g = res.dropna(subset=["error_bp", "bucket"]).groupby(["date", "issuer", "bucket"], observed=True)
    return pd.DataFrame({"quotes": g.size(), "bonds": g["bond_id"].nunique(), "median_bp": g["error_bp"].median(),
                         "p95_abs_bp": g["error_bp"].agg(lambda e: e.abs().quantile(0.95))})


def write_snapshots(curve: pd.DataFrame, spreads: pd.DataFrame, out_dir: Path = B.SNAPSHOT_DIR,
                    inputs: list[Path] | None = None) -> list[Path]:
    paths = []
    for key, df, src in (("bund_nominal_de", curve, [B.RAW_FILES["bbk_sv"]]),
                         ("egb_spreads", spreads, [B.RAW_FILES["bbk_sv"], *RAW_FILES.values()])):
        src = src if inputs is None else inputs
        paths.append(B.write_observations(df.dropna(subset=["value"]).rename(columns={"date": "ref_period"}),
                                          out_dir / SNAPSHOTS[key], key, src, src))
    return paths


def cmd_fetch() -> int:
    RAW_DIR.mkdir(parents=True, exist_ok=True)
    r = B._get(BDE_URL)
    r.raise_for_status()
    RAW_FILES["bde"].write_bytes(r.content)  # octets servis par la BdE : le sha256 de SOURCES.toml porte dessus
    irs = B._ecb_csv(f"https://data-api.ecb.europa.eu/service/data/IRS/{IRS_KEY}")
    irs = pd.DataFrame({"month": pd.PeriodIndex(irs["TIME_PERIOD"], freq="M").to_timestamp(),
                        "country": irs["REF_AREA"], "value": irs["OBS_VALUE"].astype(float)})
    irs.to_parquet(RAW_FILES["irs"], index=False)
    print(f"écrit {RAW_FILES['bde'].relative_to(B.ROOT)} et {RAW_FILES['irs'].relative_to(B.ROOT)} ({len(irs)} mois-pays)")
    return 0


def cmd_compare(quotes: str, out: str | None = None) -> int:
    """Compare un CSV de cotations (voir compare_quotes) à la courbe ; sortie par titre dans `out` si donné.

    La sortie par titre reprend les cotations : si elles sont confidentielles, l'écrire hors du repo ou sous data/."""
    missing = [p for p in (B.RAW_FILES["bbk_sv"], RAW_FILES["irs"]) if not p.exists()]
    if missing:
        print(f"absent : {[str(p.relative_to(B.ROOT)) for p in missing]} — lancer breakeven fetch et egb fetch", file=sys.stderr)
        return 1
    res = compare_quotes(pd.read_csv(quotes, parse_dates=["date", "maturity"]), pd.read_parquet(B.RAW_FILES["bbk_sv"]),
                         irs_spreads(pd.read_parquet(RAW_FILES["irs"])))
    if out:
        res.to_csv(out, index=False)
    print(error_table(res).round(1).to_string())
    print(f"{res['error_bp'].isna().sum()} cotations sur {len(res)} sans écart (courbe, spread ou prix manquant)")
    return 0


def cmd_build() -> int:
    missing = [p for p in [B.RAW_FILES["bbk_sv"], *RAW_FILES.values()] if not p.exists()]
    if missing:
        print(f"absent : {[str(p.relative_to(B.ROOT)) for p in missing]} — lancer breakeven fetch et egb fetch", file=sys.stderr)
        return 1
    curve = bund_curve(pd.read_parquet(B.RAW_FILES["bbk_sv"]))
    spreads = pd.concat([es_spreads(parse_bde(RAW_FILES["bde"].read_text(encoding="latin-1")), curve),
                         irs_spreads(pd.read_parquet(RAW_FILES["irs"]))], ignore_index=True)
    for p in write_snapshots(curve, spreads):
        print(f"écrit {p.relative_to(B.ROOT)}")
    for sid, g in spreads.groupby("series_id"):
        last = g.loc[g["date"].idxmax()]
        print(f"{sid} : {g['date'].min().date()} → {last['date'].date()} ({len(g)} obs), dernier {last['value']:.1f} bp")
    return 0


if __name__ == "__main__":
    cmds = {"fetch": cmd_fetch, "build": cmd_build, "compare": cmd_compare}
    if sys.argv[1:] not in (["fetch"], ["build"]) and not (sys.argv[1:2] == ["compare"] and len(sys.argv) in (3, 4)):
        print("usage: python -m src.egb {fetch|build|compare <cotations.csv> [<sortie.csv>]}", file=sys.stderr)
        sys.exit(2)
    try:
        sys.exit(cmds[sys.argv[1]](*sys.argv[2:]))
    except requests.RequestException as e:
        print(f"erreur réseau : {type(e).__name__}", file=sys.stderr)
        sys.exit(1)
