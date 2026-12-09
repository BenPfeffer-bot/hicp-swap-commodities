"""Données de contrôle (L9) : points morts US, EURUSD New York, VIX, WTI (FRED) et taux nominaux DE.

Usage :
    uv run python -m src.data_controls fetch [--refresh]

- FRED (`T5YIE`, `T10YIE`, `DEXUSEU`, `VIXCLS`, `DCOILWTICO`) : cache brut dans `data/raw/controls/<clé>.parquet`.
  Fetch idempotent : une série en cache n'est pas retéléchargée (sauf `--refresh`).
- Taux nominaux DE 5y/10y : zéro-coupon Svensson Bundesbank, calculés à partir de
  `data/raw/nominal/bbk_svensson.parquet` (lecture seule ; même émetteur et même horaire que les Bund€i).
- VSTOXX : pas de source gratuite aux conditions d'utilisation claires (STOXX réserve l'historique aux
  licenciés) → VIX (`VIXCLS`) à la place.

Sortie : `data/processed/controls.parquet`, format long (date, series, value, unit, source, after_bbk).
`after_bbk = True` : la série clôture après les cotations Bundesbank (New York) ; le panel la décale d'un
jour ouvré TARGET (`*_l1`).

La clé FRED est lue dans `.env` (FRED_API_KEY) ; elle n'est jamais affichée ni écrite dans un message d'erreur.
"""
from __future__ import annotations

import os
import sys
import time
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pandas as pd
import requests
from dotenv import load_dotenv

from src.schema import CONTROLS, check_frame

ROOT = Path(__file__).resolve().parents[1]
RAW_DIR = ROOT / "data/raw/controls"
NOMINAL = ROOT / "data/raw/nominal/bbk_svensson.parquet"
OUT = ROOT / "data/processed/controls.parquet"
FRED_URL = "https://api.stlouisfed.org/fred/series/observations"
START = "2000-01-01"
TIMEOUT = 60


@dataclass(frozen=True)
class Ctrl:
    key: str
    ident: str
    unit: str
    after_bbk: bool
    note: str


FRED = [
    Ctrl("us_be5y", "T5YIE", "%", True, "point mort US 5y (Treasury/TIPS, clôture New York)"),
    Ctrl("us_be10y", "T10YIE", "%", True, "point mort US 10y (Treasury/TIPS, clôture New York)"),
    Ctrl("eurusd_ny", "DEXUSEU", "USD par EUR", True, "EURUSD, midi New York (18:00 CET)"),
    Ctrl("vix", "VIXCLS", "points", True, "VIX, clôture Chicago (VSTOXX : pas de source gratuite claire)"),
    Ctrl("wti", "DCOILWTICO", "USD/bbl", True, "WTI Cushing spot (EIA), clôture New York"),
]
NOMINAL_TENORS = {"de_nom5y": 5.0, "de_nom10y": 10.0}


def _fred_key() -> str:
    load_dotenv(ROOT / ".env")
    key = os.environ.get("FRED_API_KEY", "").strip()
    if not key:
        sys.exit("FRED_API_KEY absente (attendue dans .env)")
    return key


def fetch_fred(c: Ctrl, key: str) -> pd.DataFrame:
    params = {"series_id": c.ident, "api_key": key, "file_type": "json", "observation_start": START}
    for attempt in range(3):
        try:
            resp = requests.get(FRED_URL, params=params, timeout=TIMEOUT)
        except requests.RequestException as e:  # pas d'URL (elle contient la clé)
            err = type(e).__name__
        else:
            if resp.status_code == 200:
                break
            err = f"HTTP {resp.status_code}"
        time.sleep(2 * (attempt + 1))
    else:
        raise RuntimeError(f"FRED {c.ident}: {err}")
    df = pd.DataFrame(resp.json().get("observations", []))
    if df.empty:
        raise RuntimeError(f"FRED {c.ident}: aucune observation")
    df["date"] = pd.to_datetime(df["date"])
    df["value"] = pd.to_numeric(df["value"], errors="coerce")  # "." → NaN
    df = df.dropna(subset=["value"]).sort_values("date").drop_duplicates("date", keep="last")
    return df[["date", "value"]].reset_index(drop=True)


def svensson(p: np.ndarray, m: float) -> np.ndarray:
    """Taux zéro-coupon continu (%) ; p = colonnes (B0, B1, B2, B3, T1, T2), m en années."""
    b0, b1, b2, b3, t1, t2 = (p[:, i] for i in range(6))
    a, b = m / t1, m / t2
    fa, fb = (1 - np.exp(-a)) / a, (1 - np.exp(-b)) / b
    return b0 + b1 * fa + b2 * (fa - np.exp(-a)) + b3 * (fb - np.exp(-b))


def nominal_de() -> pd.DataFrame:
    sv = pd.read_parquet(NOMINAL).sort_values("date").drop_duplicates("date", keep="last")
    sv["date"] = pd.to_datetime(sv["date"])
    p = sv[["B0", "B1", "B2", "B3", "T1", "T2"]].to_numpy(float)
    rows = []
    for key, m in NOMINAL_TENORS.items():
        rows.append(pd.DataFrame({"date": sv["date"].values, "series": key, "value": svensson(p, m),
                                  "unit": "%", "source": "Bundesbank Svensson (zéro-coupon continu)",
                                  "after_bbk": False}))
    out = pd.concat(rows, ignore_index=True)
    return out.dropna(subset=["value"])


def fetch(refresh: bool = False) -> pd.DataFrame:
    RAW_DIR.mkdir(parents=True, exist_ok=True)
    key = None
    parts = []
    for c in FRED:
        path = RAW_DIR / f"{c.key}.parquet"
        if path.exists() and not refresh:
            df = pd.read_parquet(path)
            print(f"{c.key} ({c.ident}) : cache ({len(df)} obs)")
        else:
            key = key or _fred_key()
            df = fetch_fred(c, key)
            df.to_parquet(path, index=False)
            print(f"{c.key} ({c.ident}) : téléchargé ({len(df)} obs, {df['date'].min().date()} → "
                  f"{df['date'].max().date()})")
            time.sleep(0.5)
        parts.append(df.assign(series=c.key, unit=c.unit, source=f"FRED:{c.ident}", after_bbk=c.after_bbk))
    parts.append(nominal_de())
    out = pd.concat(parts, ignore_index=True)
    out["date"] = pd.to_datetime(out["date"]).dt.as_unit("ns")
    conflicts = int((out.groupby(["series", "date"])["value"].nunique() > 1).sum())
    if conflicts:
        print(f"ATTENTION : {conflicts} (series, date) avec des valeurs différentes ; la dernière est gardée",
              file=sys.stderr)
    out = (out.sort_values(["series", "date"]).drop_duplicates(["series", "date"], keep="last")
           [["date", "series", "value", "unit", "source", "after_bbk"]].reset_index(drop=True))
    check_frame(out, CONTROLS)
    OUT.parent.mkdir(parents=True, exist_ok=True)
    out.to_parquet(OUT, index=False)
    cov = out.groupby("series").agg(debut=("date", "min"), fin=("date", "max"), n=("value", "size"))
    print(f"{OUT.relative_to(ROOT)} : {len(out)} lignes\n{cov.to_string()}")
    return out


def load_controls(end: pd.Timestamp | None = None) -> pd.DataFrame:
    c = pd.read_parquet(OUT)
    c["date"] = pd.to_datetime(c["date"]).dt.as_unit("ns")
    if end is not None:
        c = c.loc[c["date"] <= end]
    return c


def main(argv: list[str]) -> int:
    if not argv or argv[0] != "fetch":
        print("usage : python -m src.data_controls fetch [--refresh]", file=sys.stderr)
        return 2
    fetch(refresh="--refresh" in argv)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
