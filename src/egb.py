"""Nominaux EGB : courbe Bund (zéro-coupon et pair) depuis Svensson Bundesbank, spreads pays contre Bund.

Sources, conditions et formules : `docs/assumptions.md`, section « Nominaux EGB ».
Usage : python -m src.egb {fetch|build}   (après `python -m src.breakeven fetch`)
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
    cmds = {"fetch": cmd_fetch, "build": cmd_build}
    if sys.argv[1:] not in (["fetch"], ["build"]):
        print("usage: python -m src.egb {fetch|build}", file=sys.stderr)
        sys.exit(2)
    try:
        sys.exit(cmds[sys.argv[1]]())
    except requests.RequestException as e:
        print(f"erreur réseau : {type(e).__name__}", file=sys.stderr)
        sys.exit(1)
