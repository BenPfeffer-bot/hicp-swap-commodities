"""Téléchargement journalier des commodités et séries de marché (spec L2).

Sources : FRED (API JSON), Yahoo Finance (yfinance), ECB Data Portal (SDMX CSV).
Chaque série est mise en cache dans ``data/raw/market/<key>.parquet`` au format long
``date, series, value, source``. Une série déjà en cache n'est pas re-téléchargée.

Usage :
    uv run python -m src.data_market fetch
    uv run python -m src.data_market coverage
    uv run python -m src.data_market crosscheck

La clé FRED est lue depuis ``.env`` (FRED_API_KEY) via python-dotenv. Elle n'est
jamais affichée ni journalisée : les erreurs HTTP ne renvoient que le code statut.
"""

from __future__ import annotations

import io
import os
import re
import sys
from dataclasses import dataclass
from datetime import date
from pathlib import Path

import numpy as np
import pandas as pd
import requests
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[1]
RAW_DIR = ROOT / "data" / "raw" / "market"
REPORT_DIR = ROOT / ".team" / "reports" / "data-market"
COVERAGE_MD = REPORT_DIR / "coverage.md"

START = "2000-01-01"
FRED_URL = "https://api.stlouisfed.org/fred/series/observations"
ECB_URL = "https://data-api.ecb.europa.eu/service/data/EXR/{key}"
ECB_KEY = "D.USD.EUR.SP00.A"
REQUEST_TIMEOUT = 60


@dataclass(frozen=True)
class Series:
    key: str          # nom du fichier et valeur de la colonne `series`
    source: str       # "fred" | "yahoo" | "ecb"
    ident: str        # identifiant chez la source
    commodity: str    # commodité couverte (ou "fx", "us_be", "fallback")
    freq: str         # "d" journalier | "m" mensuel


SERIES: list[Series] = [
    # Commodités — journalier
    Series("brent", "fred", "DCOILBRENTEU", "brent", "d"),
    Series("wti", "fred", "DCOILWTICO", "wti", "d"),
    Series("brent_futures", "yahoo", "BZ=F", "brent", "d"),
    Series("ttf", "yahoo", "TTF=F", "gaz", "d"),
    Series("wheat", "yahoo", "ZW=F", "ble", "d"),
    Series("copper", "yahoo", "HG=F", "cuivre", "d"),
    Series("gold", "yahoo", "GC=F", "or", "d"),
    # Change — journalier
    Series("eurusd_fred", "fred", "DEXUSEU", "eurusd", "d"),
    Series("eurusd_ecb", "ecb", ECB_KEY, "eurusd", "d"),
    # Points morts US (contrôle)
    Series("us_be5y", "fred", "T5YIE", "us_be", "d"),
    Series("us_be10y", "fred", "T10YIE", "us_be", "d"),
    # Compléments mensuels FRED (si le daily manque)
    Series("gas_eu_m", "fred", "PNGASEUUSDM", "fallback", "m"),
    Series("wheat_m", "fred", "PWHEAMTUSDM", "fallback", "m"),
    Series("copper_m", "fred", "PCOPPUSDM", "fallback", "m"),
]

COMMODITY_REQUIRED = {"brent", "gaz", "ble", "cuivre", "or", "eurusd"}


def _fred_key() -> str:
    load_dotenv(ROOT / ".env")
    key = os.environ.get("FRED_API_KEY", "").strip()
    if not key:
        sys.exit("FRED_API_KEY absente (attendue dans .env)")
    return key


def _clean(df: pd.DataFrame, s: Series, source_label: str) -> pd.DataFrame:
    out = df.dropna(subset=["value"]).copy()
    out["series"] = s.key
    out["source"] = source_label
    out = out.sort_values("date").drop_duplicates("date", keep="last")
    return out[["date", "series", "value", "source"]].reset_index(drop=True)


def fetch_fred(s: Series, api_key: str) -> pd.DataFrame:
    params = {
        "series_id": s.ident,
        "api_key": api_key,
        "file_type": "json",
        "observation_start": START,
    }
    resp = requests.get(FRED_URL, params=params, timeout=REQUEST_TIMEOUT)
    if resp.status_code != 200:
        # Ne jamais inclure l'URL (contient la clé) ni le corps brut dans l'erreur.
        raise RuntimeError(f"FRED {s.ident}: HTTP {resp.status_code}")
    obs = resp.json().get("observations", [])
    df = pd.DataFrame(obs)
    if df.empty:
        return pd.DataFrame(columns=["date", "series", "value", "source"])
    df["date"] = pd.to_datetime(df["date"])
    df["value"] = pd.to_numeric(df["value"], errors="coerce")  # "." -> NaN
    return _clean(df[["date", "value"]], s, f"FRED:{s.ident}")


def fetch_yahoo(s: Series) -> pd.DataFrame:
    import yfinance as yf

    raw = yf.download(
        s.ident,
        start=START,
        auto_adjust=False,
        progress=False,
        multi_level_index=True,
    )
    if raw is None or raw.empty:
        return pd.DataFrame(columns=["date", "series", "value", "source"])
    if isinstance(raw.columns, pd.MultiIndex):
        close = raw["Close"][s.ident]
    else:
        close = raw["Close"]
    df = pd.DataFrame({"date": pd.to_datetime(close.index), "value": close.to_numpy(dtype=float)})
    df["date"] = df["date"].dt.tz_localize(None) if df["date"].dt.tz is not None else df["date"]
    return _clean(df, s, f"Yahoo:{s.ident}")


def fetch_ecb(s: Series) -> pd.DataFrame:
    resp = requests.get(
        ECB_URL.format(key=s.ident),
        params={"startPeriod": START, "format": "csvdata"},
        timeout=REQUEST_TIMEOUT,
    )
    if resp.status_code != 200:
        raise RuntimeError(f"ECB {s.ident}: HTTP {resp.status_code}")
    df = pd.read_csv(io.StringIO(resp.text), usecols=["TIME_PERIOD", "OBS_VALUE"])
    df = df.rename(columns={"TIME_PERIOD": "date", "OBS_VALUE": "value"})
    df["date"] = pd.to_datetime(df["date"])
    df["value"] = pd.to_numeric(df["value"], errors="coerce")
    return _clean(df, s, f"ECB:{s.ident}")


def cache_path(s: Series) -> Path:
    return RAW_DIR / f"{s.key}.parquet"


def fetch_all() -> None:
    RAW_DIR.mkdir(parents=True, exist_ok=True)
    api_key = None
    failures: list[str] = []
    for s in SERIES:
        path = cache_path(s)
        if path.exists():
            print(f"{s.key}: cache hit ({path.name})")
            continue
        try:
            if s.source == "fred":
                if api_key is None:
                    api_key = _fred_key()
                df = fetch_fred(s, api_key)
            elif s.source == "yahoo":
                df = fetch_yahoo(s)
            elif s.source == "ecb":
                df = fetch_ecb(s)
            else:
                raise ValueError(f"source inconnue: {s.source}")
        except Exception as exc:  # noqa: BLE001 - on remonte tout échec
            err = f"{type(exc).__name__}: {re.sub(r'api_key=\w+', 'api_key=***', str(exc))}"  # URL avec la clé FRED
            failures.append(f"{s.key}: {err}")
            print(f"{s.key}: ERREUR {err}", file=sys.stderr)
            continue
        if df.empty:
            failures.append(f"{s.key}: aucune observation")
            print(f"{s.key}: vide (rien écrit)", file=sys.stderr)
            continue
        df.to_parquet(path, index=False)
        print(f"{s.key}: {len(df)} obs écrites -> {path.name}")
    if failures:
        sys.exit("échecs: " + " | ".join(failures))


def load_all() -> pd.DataFrame:
    frames = []
    for s in SERIES:
        path = cache_path(s)
        if path.exists():
            frames.append(pd.read_parquet(path))
    if not frames:
        raise FileNotFoundError("aucun parquet dans data/raw/market/ — lancer `fetch` d'abord")
    return pd.concat(frames, ignore_index=True)


def _coverage_table(df: pd.DataFrame) -> pd.DataFrame:
    rows = []
    for s in SERIES:
        sub = df[df["series"] == s.key]
        if sub.empty:
            rows.append({"series": s.key, "source": s.source, "ident": s.ident, "freq": s.freq,
                         "first": None, "last": None, "n_obs": 0, "pct_missing_bd": None})
            continue
        first, last = sub["date"].min(), sub["date"].max()
        if s.freq == "d":
            expected = len(pd.bdate_range(first, last))
            obs_days = sub["date"].nunique()
            pct = 100.0 * max(expected - obs_days, 0) / expected
        else:
            pct = np.nan  # mensuel : pas de comparaison en jours ouvrés
        rows.append({"series": s.key, "source": s.source, "ident": s.ident, "freq": s.freq,
                     "first": first.date(), "last": last.date(), "n_obs": len(sub),
                     "pct_missing_bd": pct})
    return pd.DataFrame(rows)


BRENT_CORR_THRESHOLD = 0.85  # sur rendements hebdomadaires (W-FRI)

ROLL_SERIES = {  # contrats continus Yahoo, non ajustés du roll
    "brent_futures": "BZ=F",
    "ttf": "TTF=F",
    "wheat": "ZW=F",
    "copper": "HG=F",
    "gold": "GC=F",
}


def _brent_crosscheck(df: pd.DataFrame) -> dict:
    a = df[df["series"] == "brent"].set_index("date")["value"]
    b = df[df["series"] == "brent_futures"].set_index("date")["value"]
    common = a.index.intersection(b.index)
    px = pd.concat([a.loc[common], b.loc[common]], axis=1, keys=["spot", "fut"]).dropna()
    ret_d = np.log(px).diff().dropna()
    weekly = np.log(px.resample("W-FRI").last().dropna()).diff().dropna()
    return {
        "corr_w": float(weekly["spot"].corr(weekly["fut"])),
        "n_w": len(weekly),
        "corr_d": float(ret_d["spot"].corr(ret_d["fut"])),
        "n_d": len(ret_d),
        "d0": ret_d.index.min(),
        "d1": ret_d.index.max(),
    }


def _roll_table(df: pd.DataFrame) -> list[dict]:
    rows = []
    for key, ident in ROLL_SERIES.items():
        sub = df[df["series"] == key].sort_values("date").set_index("date")["value"]
        ret = np.log(sub).diff().dropna()
        rows.append({
            "series": key,
            "ident": ident,
            "n_ret": len(ret),
            "n_gt10": int((ret.abs() > 0.10).sum()),
            "dates_gt10": ", ".join(str(d.date()) for d in ret.index[ret.abs() > 0.10][:8]),
        })
    return rows


_CROSS_HEADER = "## Contrôle de cohérence Brent"
_ROLL_HEADER = "## Référence et rolls"


def _preserved_sections() -> dict[str, str]:
    """Sections déjà présentes dans coverage.md, indexées par leur titre."""
    if not COVERAGE_MD.exists():
        return {}
    text = COVERAGE_MD.read_text(encoding="utf-8")
    sections: dict[str, str] = {}
    for header in (_CROSS_HEADER, _ROLL_HEADER):
        if header in text:
            start = text.index(header)
            rest = text[start + len(header):]
            nxt = rest.find("\n## ")
            end = start + len(header) + (nxt if nxt != -1 else len(rest))
            sections[header] = text[start:end].strip() + "\n"
    return sections


def _write_coverage(table: pd.DataFrame, new_sections: dict[str, str] | None = None) -> None:
    REPORT_DIR.mkdir(parents=True, exist_ok=True)
    lines = [
        "# Couverture des séries de marché (data-market, L2)",
        "",
        f"Généré le {date.today().isoformat()}. Jours ouvrés = jours de semaine (pas de calendrier de jours fériés) ; "
        "« % manquants » = jours de semaine sans observation entre la 1re et la dernière date.",
        "",
        "| série | source | identifiant | fréq. | 1re date | dernière date | nb obs | % manquants (j. ouvrés) | fichier |",
        "|---|---|---|---|---|---|---|---|---|",
    ]
    for _, r in table.iterrows():
        pct = "n/a" if pd.isna(r["pct_missing_bd"]) or r["pct_missing_bd"] is None else f"{r['pct_missing_bd']:.1f} %"
        first = r["first"] if r["first"] is not None else "—"
        last = r["last"] if r["last"] is not None else "—"
        fname = f"data/raw/market/{r['series']}.parquet"
        lines.append(f"| {r['series']} | {r['source']} | {r['ident']} | {r['freq']} | {first} | {last} | "
                     f"{r['n_obs']} | {pct} | {fname} |")
    lines.append("")
    body = "\n".join(lines)
    sections = _preserved_sections()
    sections.update(new_sections or {})
    for header in (_CROSS_HEADER, _ROLL_HEADER):
        if header in sections:
            body = body.rstrip() + "\n\n" + sections[header].rstrip() + "\n"
    COVERAGE_MD.write_text(body, encoding="utf-8")


def _roll_section(df: pd.DataFrame) -> str:
    rows = _roll_table(df)
    lines = [
        _ROLL_HEADER,
        "",
        "- `DCOILBRENTEU` (FRED) : prix de référence Brent (EIA), **pas de roll** — série de référence du point de vue spot.",
        "- `BZ=F`, `TTF=F`, `ZW=F`, `HG=F`, `GC=F` : contrats **continus Yahoo non ajustés du roll** ; les sauts "
        "de prix au passage d'un contrat à l'autre ne sont pas corrigés.",
        "- Candidats roll = jours où |rendement log| > 10 %. Indicatif seulement : certains sauts sont réels "
        "(chocs de marché, ex. avril 2020). Aucun flag n'est écrit dans les parquets.",
        "",
        "| série | identifiant | nb rendements | nb |r| > 10 % | premières dates |",
        "|---|---|---|---|---|",
    ]
    for r in rows:
        lines.append(f"| {r['series']} | {r['ident']} | {r['n_ret']} | {r['n_gt10']} | {r['dates_gt10'] or '—'} |")
    lines.append("")
    return "\n".join(lines)


def coverage() -> None:
    df = load_all()
    table = _coverage_table(df)
    _write_coverage(table, {_ROLL_HEADER: _roll_section(df)})
    short = table.dropna(subset=["first"]).sort_values("first", ascending=False).iloc[0]
    print(table.to_string(index=False))
    print(f"série la plus courte: {short['series']} (1re date {short['first']})")
    print(f"écrit: {COVERAGE_MD}")


def crosscheck() -> None:
    df = load_all()
    res = _brent_crosscheck(df)
    ok = res["corr_w"] > BRENT_CORR_THRESHOLD
    verdict = f"OK (> {BRENT_CORR_THRESHOLD})" if ok else f"ÉCHEC (<= {BRENT_CORR_THRESHOLD})"
    block = "\n".join([
        _CROSS_HEADER,
        "",
        "Corrélation des rendements log `DCOILBRENTEU` (FRED, référence Brent EIA) vs `BZ=F` (futures Yahoo, "
        "contrat continu non ajusté du roll), sur les dates communes.",
        "",
        f"- **critère : corrélation hebdomadaire (dernier cours de la semaine, W-FRI) > {BRENT_CORR_THRESHOLD}**",
        f"- période commune : {res['d0'].date()} → {res['d1'].date()}",
        f"- corrélation hebdomadaire : **{res['corr_w']:.3f}** sur {res['n_w']} rendements → {verdict}",
        f"- corrélation journalière (informative, non bloquante) : {res['corr_d']:.3f} sur {res['n_d']} rendements",
        "- écart journalier attribué au roll non ajusté de BZ=F et à l'horaire d'évaluation du Dated Brent EIA "
        "(décision orchestrator, 2026-11-29).",
        "",
    ])
    table = _coverage_table(df)
    _write_coverage(table, {_CROSS_HEADER: block, _ROLL_HEADER: _roll_section(df)})
    print(f"corr hebdo(log-ret brent FRED, BZ=F) = {res['corr_w']:.4f} sur {res['n_w']} rendements : {verdict}")
    print(f"corr journalière (info) = {res['corr_d']:.4f} sur {res['n_d']} rendements")
    if not ok:
        sys.exit(1)


def main(argv: list[str]) -> None:
    cmd = argv[1] if len(argv) > 1 else ""
    if cmd == "fetch":
        fetch_all()
    elif cmd == "coverage":
        coverage()
    elif cmd == "crosscheck":
        crosscheck()
    else:
        sys.exit("usage: python -m src.data_market {fetch|coverage|crosscheck}")


if __name__ == "__main__":
    main(sys.argv)
