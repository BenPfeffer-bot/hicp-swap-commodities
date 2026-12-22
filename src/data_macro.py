"""Indicateurs macro et calendrier des publications (spec L3).

Sources
-------
- Eurostat API JSON-stat : HICP (`prc_hicp_minr`, ECOICOP v2 ; `prc_hicp_manr` et
  `prc_hicp_midx` sont gelés à 2025-12), PPI (`sts_inppd_m`), enquêtes BCS de la
  Commission (`ei_bssi_m_r2`, `ei_bsin_m_r2`, `ei_bsco_m`).
- ALFRED (FRED, toutes les vintages) : `CPIAUCSL`, `CPILFESL` (1re publication et date
  exacte), `CP0000EZ19M086NEST` (sert uniquement à dater les publications HICP finales).
- ECB Data Portal : `FM.D.U2.EUR.4F.KR.DFR.LEV` (taux de dépôt, dates de changement) ;
  site BCE : listes annuelles des décisions de politique monétaire (dates de réunion).

Usage
-----
    uv run python -m src.data_macro fetch [--refresh]
    uv run python -m src.data_macro calendar

`fetch` met chaque série en cache dans ``data/raw/macro/<key>.parquet`` (2e exécution =
« cache hit »), sauf un cache Eurostat sans `fetched_at`, retéléchargé.
`calendar` écrit ``data/raw/macro/calendar.parquet`` (indicator, ref_period,
release_date, date_source, actual, vintage, unit) et ``data/work/data-macro/calendar.md``.

La clé FRED est lue depuis ``.env`` (FRED_API_KEY) et n'est jamais affichée : les erreurs
HTTP ne renvoient que le code statut.
"""

from __future__ import annotations

import os
import re
import sys
from dataclasses import dataclass
from datetime import date
from pathlib import Path

import numpy as np
import pandas as pd
import requests
from dateutil.easter import easter
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[1]
RAW_DIR = ROOT / "data" / "raw" / "macro"
REPORT_DIR = ROOT / "data" / "work" / "data-macro"
CALENDAR_PARQUET = RAW_DIR / "calendar.parquet"
CALENDAR_MD = REPORT_DIR / "calendar.md"
EUROSTAT_CALENDAR = ROOT / "vendor" / "iice" / "HICPXT_EA_calendar.csv"  # dates et heures UTC, 2016-01 → 2027-11

EUROSTAT_URL = "https://ec.europa.eu/eurostat/api/dissemination/statistics/1.0/data/{ds}"
FRED_OBS_URL = "https://api.stlouisfed.org/fred/series/observations"
ECB_DFR_URL = "https://data-api.ecb.europa.eu/service/data/FM/D.U2.EUR.4F.KR.DFR.LEV"
ECB_MOPO_URL = "https://www.ecb.europa.eu/press/govcdec/mopo/{year}/html/index_include.en.html"
TIMEOUT = 120
HEADERS = {"User-Agent": "Mozilla/5.0 (research script; public data)"}

FIRST_RELEASE = pd.Timestamp("2000-01-01")  # publications conservées à partir de cette date


# ---------------------------------------------------------------------------
# Séries brutes
# ---------------------------------------------------------------------------
@dataclass(frozen=True)
class RawSeries:
    key: str     # nom du fichier data/raw/macro/<key>.parquet
    source: str  # eurostat | alfred | ecb_dfr | ecb_meetings
    ident: str   # dataset / series id
    query: str = ""  # filtre Eurostat (une seule valeur par dimension sauf time)


RAW: list[RawSeries] = [
    RawSeries("hicp_ea_total", "eurostat", "prc_hicp_minr", "geo=EA&coicop18=TOTAL&unit=RCH_A"),
    RawSeries("hicp_ea_core", "eurostat", "prc_hicp_minr", "geo=EA&coicop18=TOT_X_NRG_FOOD&unit=RCH_A"),
    RawSeries("hicp_ea_energy", "eurostat", "prc_hicp_minr", "geo=EA&coicop18=NRG&unit=RCH_A"),
    RawSeries("hicp_de", "eurostat", "prc_hicp_minr", "geo=DE&coicop18=TOTAL&unit=RCH_A"),
    RawSeries("hicp_fr", "eurostat", "prc_hicp_minr", "geo=FR&coicop18=TOTAL&unit=RCH_A"),
    RawSeries("hicp_es", "eurostat", "prc_hicp_minr", "geo=ES&coicop18=TOTAL&unit=RCH_A"),
    RawSeries("hicp_it", "eurostat", "prc_hicp_minr", "geo=IT&coicop18=TOTAL&unit=RCH_A"),
    RawSeries("ppi_ea", "eurostat", "sts_inppd_m",
              "geo=EA20&nace_r2=B-E36&s_adj=NSA&unit=PCH_SM&indic_bt=PRC_PRR_DOM"),
    RawSeries("esi_ea", "eurostat", "ei_bssi_m_r2", "geo=EA21&indic=BS-ESI-I&s_adj=SA"),
    RawSeries("bcs_ind_price_exp_ea", "eurostat", "ei_bsin_m_r2",
              "geo=EA21&indic=BS-ISPE&s_adj=SA&unit=BAL"),
    RawSeries("bcs_cons_price_exp_ea", "eurostat", "ei_bsco_m",
              "geo=EA21&indic=BS-PT-NY&s_adj=SA&unit=BAL"),
    RawSeries("alfred_cpiaucsl", "alfred", "CPIAUCSL"),
    RawSeries("alfred_cpilfesl", "alfred", "CPILFESL"),
    RawSeries("alfred_hicp_ez19", "alfred", "CP0000EZ19M086NEST"),
    RawSeries("ecb_dfr", "ecb_dfr", "FM.D.U2.EUR.4F.KR.DFR.LEV"),
    RawSeries("ecb_meetings", "ecb_meetings", "mopo"),
]
RAW_BY_KEY = {r.key: r for r in RAW}


def cache_path(key: str) -> Path:
    return RAW_DIR / f"{key}.parquet"


def _fred_key() -> str:
    load_dotenv(ROOT / ".env")
    key = os.environ.get("FRED_API_KEY", "").strip()
    if not key:
        sys.exit("FRED_API_KEY absente (attendue dans .env)")
    return key


def _now() -> pd.Timestamp:
    return pd.Timestamp.now(tz="UTC")


def fetch_eurostat(r: RawSeries) -> pd.DataFrame:
    """ref_period, value, estimated (drapeau « e » d'Eurostat : flash), fetched_at (UTC)."""
    fetched_at = _now()
    resp = requests.get(EUROSTAT_URL.format(ds=r.ident) + "?" + r.query, timeout=TIMEOUT)
    if resp.status_code != 200:
        raise RuntimeError(f"Eurostat {r.ident} ({r.query}): HTTP {resp.status_code}")
    j = resp.json()
    sizes = j["size"]
    if any(s != 1 for s in sizes[:-1]):
        raise RuntimeError(f"Eurostat {r.ident}: requête ambiguë, tailles {dict(zip(j['id'], sizes))}")
    times = {v: k for k, v in j["dimension"]["time"]["category"]["index"].items()}
    status = j.get("status", {})
    rows = [(times[int(i)], float(v), "e" in status.get(i, "")) for i, v in j.get("value", {}).items() if v is not None]
    if not rows:
        raise RuntimeError(f"Eurostat {r.ident} ({r.query}): aucune observation")
    df = pd.DataFrame(rows, columns=["ref_period", "value", "estimated"])
    df["ref_period"] = pd.PeriodIndex(df["ref_period"], freq="M").to_timestamp()
    df["fetched_at"] = fetched_at
    return df.sort_values("ref_period").reset_index(drop=True)


def fetch_alfred(r: RawSeries, api_key: str) -> pd.DataFrame:
    params = dict(series_id=r.ident, api_key=api_key, file_type="json",
                  realtime_start="1776-07-04", realtime_end="9999-12-31", output_type=1)
    resp = requests.get(FRED_OBS_URL, params=params, timeout=TIMEOUT)
    if resp.status_code != 200:
        raise RuntimeError(f"ALFRED {r.ident}: HTTP {resp.status_code}")
    df = pd.DataFrame(resp.json()["observations"])
    df = df[df["value"] != "."].copy()
    df["value"] = df["value"].astype(float)
    df["ref_period"] = pd.to_datetime(df["date"])
    df["realtime_start"] = pd.to_datetime(df["realtime_start"])
    df["realtime_end"] = pd.to_datetime(df["realtime_end"].replace("9999-12-31", "2262-04-11"))
    return df[["ref_period", "realtime_start", "realtime_end", "value"]].reset_index(drop=True)


def fetch_ecb_dfr(r: RawSeries) -> pd.DataFrame:
    resp = requests.get(ECB_DFR_URL, params={"format": "csvdata"}, timeout=TIMEOUT)
    if resp.status_code != 200:
        raise RuntimeError(f"ECB {r.ident}: HTTP {resp.status_code}")
    import io
    raw = pd.read_csv(io.StringIO(resp.text))
    df = pd.DataFrame({"date": pd.to_datetime(raw["TIME_PERIOD"]), "value": raw["OBS_VALUE"].astype(float)})
    return df.dropna().sort_values("date").reset_index(drop=True)


def fetch_ecb_meetings(r: RawSeries) -> pd.DataFrame:
    out = []
    for year in range(1999, date.today().year + 1):
        resp = requests.get(ECB_MOPO_URL.format(year=year), timeout=TIMEOUT, headers=HEADERS)
        if resp.status_code != 200:
            raise RuntimeError(f"ECB mopo {year}: HTTP {resp.status_code}")
        for m in re.finditer(r'/press/pr/date/\d{4}/html/(?:ecb\.)?(?:pr|mp)(\d{6})', resp.text):
            out.append(pd.to_datetime(m.group(1), format="%y%m%d"))
    if not out:
        raise RuntimeError("ECB mopo: aucune date de décision trouvée")
    return pd.DataFrame({"date": sorted(set(out))})


def fetch_all(refresh: bool = False) -> None:
    RAW_DIR.mkdir(parents=True, exist_ok=True)
    api_key = None
    failures = []
    for r in RAW:
        path = cache_path(r.key)
        if path.exists() and not refresh and (r.source != "eurostat" or "fetched_at" in pd.read_parquet(path)):
            print(f"cache hit  {r.key}")
            continue
        try:
            if r.source == "eurostat":
                df = fetch_eurostat(r)
            elif r.source == "alfred":
                api_key = api_key or _fred_key()
                df = fetch_alfred(r, api_key)
            elif r.source == "ecb_dfr":
                df = fetch_ecb_dfr(r)
            elif r.source == "ecb_meetings":
                df = fetch_ecb_meetings(r)
            else:
                raise ValueError(f"source inconnue: {r.source}")
        except Exception as exc:  # noqa: BLE001 — on agrège puis exit != 0
            err = f"{type(exc).__name__}: {re.sub(r'api_key=\w+', 'api_key=***', str(exc))}"  # URL avec la clé FRED
            failures.append(f"{r.key}: {err}")
            print(f"ÉCHEC      {r.key}: {err}")
            continue
        df.to_parquet(path, index=False)
        print(f"téléchargé {r.key}: {len(df)} lignes")
    if failures:
        sys.exit("échecs: " + " | ".join(failures))


def load_raw(key: str) -> pd.DataFrame:
    path = cache_path(key)
    if not path.exists():
        raise FileNotFoundError(f"{path} absent — lancer `python -m src.data_macro fetch`")
    return pd.read_parquet(path)


# ---------------------------------------------------------------------------
# Calendrier TARGET et règles de publication
# ---------------------------------------------------------------------------
def target_holidays(y0: int = 1990, y1: int = 2030) -> list[pd.Timestamp]:
    hol = []
    for y in range(y0, y1 + 1):
        e = pd.Timestamp(easter(y))
        hol += [pd.Timestamp(y, 1, 1), e - pd.Timedelta(days=2), e + pd.Timedelta(days=1),
                pd.Timestamp(y, 5, 1), pd.Timestamp(y, 12, 25), pd.Timestamp(y, 12, 26)]
    return hol


BDAY = pd.offsets.CustomBusinessDay(holidays=target_holidays())


def nth_bday(month_start: pd.Timestamp, n: int) -> pd.Timestamp:
    """n-ième jour ouvré TARGET (n ≥ 1) du mois commençant à month_start."""
    first = BDAY.rollforward(month_start)
    return first + (n - 1) * BDAY


def last_bday(month_start: pd.Timestamp, k: int = 1) -> pd.Timestamp:
    """k-ième dernier jour ouvré TARGET du mois (k=1 : dernier)."""
    end = month_start + pd.offsets.MonthEnd(0)
    last = BDAY.rollback(end)
    return last - (k - 1) * BDAY


def add_months(ts: pd.Timestamp, n: int) -> pd.Timestamp:
    return ts + pd.DateOffset(months=n)


def rule_flash_ea(ref: pd.Timestamp) -> pd.Timestamp:
    if ref.month == 12:
        return nth_bday(add_months(ref, 1), 4)
    return last_bday(ref)


def rule_flash_national(ref: pd.Timestamp, country: str) -> pd.Timestamp:
    if ref.month == 12 and country != "es":
        return nth_bday(add_months(ref, 1), 4)
    return last_bday(ref)


def rule_final_ea(ref: pd.Timestamp) -> pd.Timestamp:
    nxt = add_months(ref, 1)
    day = 23 if ref.month == 1 else 17
    return BDAY.rollforward(nxt + pd.Timedelta(days=day - 1))


def rule_ppi(ref: pd.Timestamp) -> pd.Timestamp:
    return nth_bday(add_months(ref, 2), 3)


def rule_bcs(ref: pd.Timestamp) -> pd.Timestamp:
    return last_bday(ref, 2)


RULES_DOC = {
    "flash_ea": "dernier jour ouvré TARGET du mois de référence m ; décembre → 4e jour ouvré de janvier",
    "flash_national": "dernier jour ouvré TARGET de m ; décembre → 4e jour ouvré de janvier (DE, FR, IT), dernier jour ouvré de décembre (ES)",
    "final_ea": "valeur ni estimée (« e ») ni téléchargée avant la publication ; date : exact (calendrier Eurostat de 2016-01 à 2027-11, sinon date de vintage ALFRED `CP0000EZ19M086NEST`) ; à défaut : 17 de m+1 (23 février pour janvier) reporté au jour ouvré suivant, et valeur retenue seulement si le mois suivant est dans la série",
    "ppi": "3e jour ouvré TARGET de m+2",
    "bcs": "avant-dernier jour ouvré TARGET de m (publication BCS de la Commission) ; agrégat EA21 (EA20 arrêté à 2025-12 après l'entrée de la Bulgarie)",
}


# ---------------------------------------------------------------------------
# Indicateurs
# ---------------------------------------------------------------------------
@dataclass(frozen=True)
class Indicator:
    name: str
    raw: str          # clé de la série brute
    kind: str         # eurostat_rule | eurostat_final | alfred_mom | ecb_decision
    rule: str = ""    # clé de RULES_DOC
    unit: str = ""
    country: str = ""
    min_ref: str = "1990-01-01"


INDICATORS: list[Indicator] = [
    Indicator("hicp_ea_flash_headline", "hicp_ea_total", "eurostat_rule", "flash_ea", "% a/a", min_ref="2001-10-01"),
    Indicator("hicp_ea_flash_core", "hicp_ea_core", "eurostat_rule", "flash_ea", "% a/a", min_ref="2012-01-01"),
    Indicator("hicp_ea_flash_energy", "hicp_ea_energy", "eurostat_rule", "flash_ea", "% a/a", min_ref="2012-01-01"),
    Indicator("hicp_ea_final_headline", "hicp_ea_total", "eurostat_final", "final_ea", "% a/a"),
    Indicator("hicp_ea_final_core", "hicp_ea_core", "eurostat_final", "final_ea", "% a/a"),
    Indicator("hicp_ea_final_energy", "hicp_ea_energy", "eurostat_final", "final_ea", "% a/a"),
    Indicator("hicp_de_flash", "hicp_de", "eurostat_rule", "flash_national", "% a/a", "de"),
    Indicator("hicp_fr_flash", "hicp_fr", "eurostat_rule", "flash_national", "% a/a", "fr"),
    Indicator("hicp_es_flash", "hicp_es", "eurostat_rule", "flash_national", "% a/a", "es"),
    Indicator("hicp_it_flash", "hicp_it", "eurostat_rule", "flash_national", "% a/a", "it"),
    Indicator("ppi_ea", "ppi_ea", "eurostat_rule", "ppi", "% a/a"),
    Indicator("esi_ea", "esi_ea", "eurostat_rule", "bcs", "indice"),
    Indicator("bcs_ind_price_exp_ea", "bcs_ind_price_exp_ea", "eurostat_rule", "bcs", "solde"),
    Indicator("bcs_cons_price_exp_ea", "bcs_cons_price_exp_ea", "eurostat_rule", "bcs", "solde"),
    Indicator("us_cpi_headline_mom", "alfred_cpiaucsl", "alfred_mom", unit="% m/m CVS"),
    Indicator("us_cpi_core_mom", "alfred_cpilfesl", "alfred_mom", unit="% m/m CVS"),
    Indicator("ecb_dfr_decision", "ecb_dfr", "ecb_decision", unit="% (taux de dépôt)"),
]
IND_BY_NAME = {i.name: i for i in INDICATORS}

RULE_FUNCS = {
    "flash_ea": lambda ref, ind: rule_flash_ea(ref),
    "flash_national": lambda ref, ind: rule_flash_national(ref, ind.country),
    "final_ea": lambda ref, ind: rule_final_ea(ref),
    "ppi": lambda ref, ind: rule_ppi(ref),
    "bcs": lambda ref, ind: rule_bcs(ref),
}


def alfred_first_appearance(vint: pd.DataFrame) -> pd.DataFrame:
    """ref_period → date de 1re apparition (vintage) ; exclut la vintage initiale (historique)."""
    first = vint.groupby("ref_period")["realtime_start"].min().rename("release_date").reset_index()
    inception = vint["realtime_start"].min()
    return first[first["release_date"] > inception].reset_index(drop=True)


def ea_final_exact_dates() -> pd.DataFrame:
    return alfred_first_appearance(load_raw("alfred_hicp_ez19"))


EXACT_MAX_GAP_BDAYS = 3
FINAL_TIME = pd.Timedelta(hours=11)  # heure de publication d'Eurostat, à Bruxelles (ALFRED ne donne que la date)


def ea_final_exact_dates_checked() -> pd.DataFrame:
    """Dates ALFRED retenues comme exactes si |écart vs règle| ≤ 3 jours ouvrés.

    Au-delà (vintage FRED manquante ou tardive, ex. 2026-01 et 2026-02 apparus le
    2026-04-16), la date ALFRED n'est pas celle d'Eurostat : on ne la retient pas.
    """
    rv = _rule_vs_exact()
    return rv[rv["gap_bdays"].abs() <= EXACT_MAX_GAP_BDAYS][["ref_period", "release_date"]]


def ea_final_releases() -> pd.Series:
    """ref_period → instant de publication UTC du final : calendrier Eurostat, sinon date ALFRED retenue."""
    cal = pd.read_csv(EUROSTAT_CALENDAR, comment="#", parse_dates=["ref_month"], index_col="ref_month")
    cal = cal[cal["release"] == "final"]
    official = pd.to_datetime(cal["release_date"] + " " + cal["release_time"], utc=True)
    alfred = ea_final_exact_dates_checked().set_index("ref_period")["release_date"]
    alfred = (alfred + FINAL_TIME).dt.tz_localize("Europe/Brussels").dt.tz_convert("UTC")
    return pd.concat([official, alfred[~alfred.index.isin(official.index)]])


def alfred_mom_first_release(vint: pd.DataFrame) -> pd.DataFrame:
    """Variation m/m (en %) telle que publiée à la 1re apparition de chaque mois."""
    first = alfred_first_appearance(vint)
    rows = []
    for ref, rel in first.itertuples(index=False):
        prev = ref - pd.DateOffset(months=1)
        m = vint[(vint["ref_period"].isin([ref, prev])) & (vint["realtime_start"] <= rel)
                 & (vint["realtime_end"] >= rel)]
        vals = m.set_index("ref_period")["value"]
        if ref in vals.index and prev in vals.index:
            rows.append((ref, rel, 100.0 * (vals[ref] / vals[prev] - 1.0)))
    return pd.DataFrame(rows, columns=["ref_period", "release_date", "actual"])


def ecb_decisions() -> pd.DataFrame:
    """Décisions BCE : release_date = date de réunion, actual = taux de dépôt décidé.

    actual = niveau du DFR à min(réunion + 10 j, veille de la réunion suivante) (les
    changements prennent effet après la décision). ref_period = date de réunion.
    """
    meet = load_raw("ecb_meetings")["date"].sort_values().reset_index(drop=True)
    dfr = load_raw("ecb_dfr").set_index("date")["value"].sort_index()
    rows = []
    for i, d in enumerate(meet):
        horizon = d + pd.Timedelta(days=10)
        if i + 1 < len(meet):
            horizon = min(horizon, meet[i + 1] - pd.Timedelta(days=1))
        known = dfr[dfr.index <= horizon]
        if known.empty:
            continue
        rows.append((d, d, float(known.iloc[-1])))
    return pd.DataFrame(rows, columns=["ref_period", "release_date", "actual"])


def ecb_history() -> pd.DataFrame:
    """Historique utilisé par le proxy BCE : chaque changement de DFR daté de sa prise d'effet."""
    dfr = load_raw("ecb_dfr").sort_values("date")
    dfr = dfr[dfr["value"].diff().fillna(1.0) != 0]  # points de changement uniquement
    return pd.DataFrame({"ref_period": dfr["date"], "release_date": dfr["date"],
                         "value": dfr["value"]}).reset_index(drop=True)


def build_indicator(ind: Indicator) -> pd.DataFrame:
    if ind.kind in ("eurostat_rule", "eurostat_final"):
        raw = load_raw(ind.raw)
        raw = raw[raw["ref_period"] >= pd.Timestamp(ind.min_ref)]
        df = raw.rename(columns={"value": "actual"}).copy()
        rule = RULE_FUNCS[ind.rule]
        df["release_date"] = [rule(ref, ind) for ref in df["ref_period"]]
        df["date_source"] = "rule"
        if ind.kind == "eurostat_final":
            if "fetched_at" not in df:
                raise RuntimeError(f"{cache_path(ind.raw)} sans fetched_at — relancer `python -m src.data_macro fetch`")
            released = df["ref_period"].map(ea_final_releases())
            known = released.notna()
            df.loc[known, "release_date"] = released[known].dt.tz_convert("Europe/Brussels").dt.tz_localize(None).dt.normalize()
            df.loc[known, "date_source"] = "exact"
            # Date inconnue : le final est sorti si le mois suivant est dans la série (son flash paraît après).
            next_in = (df["ref_period"] + pd.DateOffset(months=1)).isin(df["ref_period"])
            # L'heure du téléchargement, pas celle du calcul : un cache d'avant la publication contient le flash.
            out = (released <= df["fetched_at"]).where(known, next_in)
            df = df[~df["estimated"] & out].copy()
        df["vintage"] = "latest"
    elif ind.kind == "alfred_mom":
        df = alfred_mom_first_release(load_raw(ind.raw))
        df["date_source"] = "exact"
        df["vintage"] = "first_release"
    elif ind.kind == "ecb_decision":
        df = ecb_decisions()
        df["date_source"] = "exact"
        df["vintage"] = "first_release"
    else:
        raise ValueError(ind.kind)
    df["indicator"] = ind.name
    df["unit"] = ind.unit
    df["release_date"] = pd.to_datetime(df["release_date"])
    return df[["indicator", "ref_period", "release_date", "date_source", "actual", "vintage", "unit"]]


def build_calendar() -> pd.DataFrame:
    cal = pd.concat([build_indicator(i) for i in INDICATORS], ignore_index=True)
    cal = cal.sort_values(["indicator", "ref_period"]).reset_index(drop=True)
    return cal


def history_for(cal: pd.DataFrame, indicator: str) -> pd.DataFrame:
    """Table (ref_period, release_date, value) servant au proxy d'un indicateur."""
    if IND_BY_NAME[indicator].kind == "ecb_decision":
        return ecb_history()
    sub = cal[cal["indicator"] == indicator]
    return sub[["ref_period", "release_date", "actual"]].rename(columns={"actual": "value"}).reset_index(drop=True)


def _rule_vs_exact() -> pd.DataFrame:
    exact = ea_final_exact_dates()
    exact["rule"] = [rule_final_ea(r) for r in exact["ref_period"]]
    exact["gap_bdays"] = [
        int(np.busday_count(min(a, b).date(), max(a, b).date(),
                            holidays=[h.date() for h in target_holidays()]) * (1 if a >= b else -1))
        for a, b in zip(exact["release_date"], exact["rule"])
    ]
    return exact


def md_table(df: pd.DataFrame) -> str:
    """Tableau markdown sans dépendance (tabulate absent)."""
    cols = [df.index.name or ""] + [str(c) for c in df.columns]
    out = ["| " + " | ".join(cols) + " |", "|" + "---|" * len(cols)]
    for idx, row in df.iterrows():
        out.append("| " + " | ".join([str(idx)] + [str(v) for v in row.values]) + " |")
    return "\n".join(out)


def write_calendar_report(cal: pd.DataFrame) -> None:
    REPORT_DIR.mkdir(parents=True, exist_ok=True)
    pub = cal[cal["release_date"] >= FIRST_RELEASE]
    g = pub.groupby("indicator")
    tab = pd.DataFrame({
        "n": g.size(),
        "1re release": g["release_date"].min().dt.date,
        "dernière release": g["release_date"].max().dt.date,
        "dernière ref": g["ref_period"].max().dt.strftime("%Y-%m"),
        "% exact": (g["date_source"].apply(lambda s: (s == "exact").mean()) * 100).round(1),
        "vintage": g["vintage"].first(),
    })
    rv = _rule_vs_exact()
    lines = [
        "# Calendrier des publications macro (L3)",
        "",
        f"Généré par `uv run python -m src.data_macro calendar` — {len(pub)} publications (release_date ≥ {FIRST_RELEASE.date()}).",
        "",
        md_table(tab),
        "",
        "## Règles de calendrier (`date_source = rule`)",
        "",
        *[f"- **{k}** : {v}" for k, v in RULES_DOC.items()],
        "",
        "Jours ouvrés = calendrier TARGET (week-ends, 1/1, Vendredi saint, lundi de Pâques, 1/5, 25-26/12).",
        "",
        "## Contrôle de la règle HICP final vs dates exactes ALFRED",
        "",
        f"{len(rv)} mois comparés ; écart (jours ouvrés, exact − règle) : "
        f"médiane {rv['gap_bdays'].median():.0f}, |écart| ≤ 1 : {(rv['gap_bdays'].abs() <= 1).mean():.0%}, "
        f"min {rv['gap_bdays'].min()}, max {rv['gap_bdays'].max()}. "
        f"Dates ALFRED rejetées (|écart| > {EXACT_MAX_GAP_BDAYS} j ouvrés, vintage FRED manquante/tardive) : "
        f"{(rv['gap_bdays'].abs() > EXACT_MAX_GAP_BDAYS).sum()} ({', '.join(rv.loc[rv['gap_bdays'].abs() > EXACT_MAX_GAP_BDAYS, 'ref_period'].dt.strftime('%Y-%m'))}).",
        "",
        "## Sources de dates exactes",
        "",
        "- HICP EA final : calendrier de publication d'Eurostat (`vendor/iice/HICPXT_EA_calendar.csv`), de 2016-01 à 2027-11 ; hors de ces mois, date de 1re apparition du mois dans ALFRED `CP0000EZ19M086NEST` (FRED reprend la publication Eurostat ; écart possible de 0-1 jour avec Eurostat). Les composantes core/énergie sont publiées dans le même communiqué.",
        "- US CPI : date de 1re apparition dans ALFRED (`CPIAUCSL`, `CPILFESL`) = date de publication BLS.",
        "- BCE : dates des communiqués « Monetary policy decisions » (site BCE, une page par année) ; inclut les décisions hors calendrier (ex. 2008-10-08).",
        "",
        "## Limites",
        "",
        "- Les dates des flashs HICP (EA et nationaux), du PPI et des enquêtes BCS sont reconstruites par règle : erreur typique ±1-2 jours ouvrés (les flashs EA récents tombent souvent le 1er jour ouvré de m+1). Aucune archive publique structurée du calendrier Eurostat n'a été exploitée.",
        "- Les flashs n'ont pas d'historique de vintage public : `actual` = valeur Eurostat actuelle (`vintage=latest`), donc la valeur finale et non la valeur flash.",
        "- Début des flashs composantes (core/énergie) fixé à 2012-01 par hypothèse, non vérifié.",
    ]
    CALENDAR_MD.write_text("\n".join(lines) + "\n")


def calendar() -> pd.DataFrame:
    cal = build_calendar()
    dup = cal.duplicated(["indicator", "ref_period"]).sum()
    if dup:
        sys.exit(f"{dup} doublons (indicator, ref_period) dans le calendrier")
    if cal["release_date"].isna().any() or cal["date_source"].isna().any():
        sys.exit("release_date ou date_source manquant")
    cal.to_parquet(CALENDAR_PARQUET, index=False)
    write_calendar_report(cal)
    print(f"calendrier: {len(cal)} lignes, {cal['indicator'].nunique()} indicateurs → {CALENDAR_PARQUET.relative_to(ROOT)}")
    print(f"rapport → {CALENDAR_MD.relative_to(ROOT)}")
    return cal


def load_calendar() -> pd.DataFrame:
    if not CALENDAR_PARQUET.exists():
        raise FileNotFoundError("calendar.parquet absent — lancer `python -m src.data_macro calendar`")
    return pd.read_parquet(CALENDAR_PARQUET)


def main(argv: list[str]) -> None:
    if not argv or argv[0] not in ("fetch", "calendar"):
        sys.exit("usage: python -m src.data_macro {fetch [--refresh] | calendar}")
    if argv[0] == "fetch":
        fetch_all(refresh="--refresh" in argv)
    else:
        calendar()


if __name__ == "__main__":
    main(sys.argv[1:])
