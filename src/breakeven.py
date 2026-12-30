"""Point mort d'inflation euro reconstruit à partir de sources publiques (spec L0/L1).

Sous-commandes :
    uv run python -m src.breakeven probe     # inventaire des sources -> data/work/breakeven/probe.json

Le probe interroge chaque source candidate (courbes nominales ZC, titres indexés €,
fixings HICPxT) et note pour chacune : statut ok/ko, URL, 1re et dernière date,
fréquence, titres couverts. Il calcule aussi, pour les indexés trouvés, la part des
jours ouvrés où au moins deux titres encadrent chaque maturité (critère L0).

Aucune clé d'API n'est nécessaire pour ces sources. Les sources protégées (Cloudflare,
CGU) ne sont pas contournées : elles sont notées ko avec la raison.
"""

from __future__ import annotations

import hashlib
import io
import json
import re
import subprocess
import sys
import tomllib
from collections.abc import Callable
from datetime import date, datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd
import requests

from src.data_macro import target_holidays
from src.schema import BREAKEVEN, check_frame

ROOT = Path(__file__).resolve().parents[1]
REPORT_DIR = ROOT / "data" / "work" / "breakeven"
PROBE_JSON = REPORT_DIR / "probe.json"

TIMEOUT = 120
UA = {"User-Agent": "hicp-swap-commodities research script (python-requests)"}

ECB_YC = "https://data-api.ecb.europa.eu/service/data/YC/{key}"
ECB_FM = "https://data-api.ecb.europa.eu/service/data/FM"
BBK = "https://api.statistiken.bundesbank.de/rest/data/{flow}/{key}"
ESTAT = "https://ec.europa.eu/eurostat/api/dissemination/sdmx/2.1/data/{flow}/{key}"
WEBSTAT = "https://webstat.banque-france.fr/api/explore/v2.1/catalog/datasets"
AFT_PAGE = "https://www.aft.gouv.fr/en/oateuroi-key-figures"
FINANZAGENTUR = (
    "https://www.deutsche-finanzagentur.de/en/federal-securities/"
    "types-of-federal-securities/inflation-linked-federal-securities"
)

TENORS = [1, 2, 5, 10]
L0_START = "2012-01-02"  # critère spec : couverture depuis <= 2012


# ---------------------------------------------------------------- HTTP helpers
def _get(url: str, params: dict | None = None, headers: dict | None = None) -> requests.Response:
    h = dict(UA)
    if headers:
        h.update(headers)
    return requests.get(url, params=params, headers=h, timeout=TIMEOUT)


def _ecb_csv(url: str, **params) -> pd.DataFrame:
    r = _get(url, params={"format": "csvdata", **params})
    r.raise_for_status()
    return pd.read_csv(io.StringIO(r.text))


def _bbk_csv(flow: str, key: str, **params) -> pd.DataFrame:
    """Bundesbank SDMX-CSV (séparateur ';'), une ligne par observation."""
    r = _get(
        BBK.format(flow=flow, key=key),
        params=params or None,
        headers={"Accept": "application/vnd.sdmx.data+csv;version=1.0.0"},
    )
    r.raise_for_status()
    df = pd.read_csv(io.StringIO(r.text.lstrip(chr(0xFEFF))), sep=";", dtype=str)
    df["OBS_VALUE"] = pd.to_numeric(df["OBS_VALUE"], errors="coerce")
    return df


# ---------------------------------------------------------------- probes
def probe_ecb_yc() -> dict:
    """Courbe nominale ZC € (Svensson, BCE) : AAA (G_N_A) et toutes notations (G_N_C)."""
    out = {"name": "ecb_yc", "role": "nominal_zc", "format": "SDMX-CSV (API REST)",
           "licence": "ECB statistics: réutilisation libre avec mention de la source",
           "frequency": "daily (TARGET business days)", "series": {}}
    try:
        for curve in ("G_N_A", "G_N_C"):
            for t in TENORS:
                key = f"B.U2.EUR.4F.{curve}.SV_C_YM.SR_{t}Y"
                url = ECB_YC.format(key=key)
                first = _ecb_csv(url, firstNObservations=1)["TIME_PERIOD"].iloc[0]
                last = _ecb_csv(url, lastNObservations=1)["TIME_PERIOD"].iloc[0]
                out["series"][key] = {"url": url, "first": first, "last": last}
        firsts = [s["first"] for s in out["series"].values()]
        lasts = [s["last"] for s in out["series"].values()]
        out.update(status="ok", url=ECB_YC.format(key="B.U2.EUR.4F.G_N_A.SV_C_YM.SR_{T}Y"),
                   first=min(firsts), last=max(lasts),
                   note="Spot rates ZC Svensson ; paramètres BETA0..TAU2 aussi publiés (SV_C_YM.BETA0...)")
    except Exception as e:  # noqa: BLE001
        out.update(status="ko", reason=f"{type(e).__name__}: {e}")
    return out


def probe_bbk_nominal() -> dict:
    """Courbe ZC des Bunds (Svensson, Bundesbank BBSIS)."""
    out = {"name": "bbk_bbsis_nominal", "role": "nominal_zc", "format": "SDMX-CSV (API REST)",
           "licence": "Bundesbank : réutilisation libre avec mention de la source",
           "frequency": "daily", "series": {}}
    try:
        for t in TENORS:
            key = f"D.I.ZST.ZI.EUR.S1311.B.A604.R{t:02d}XX.R.A.A._Z._Z.A"
            df = _bbk_csv("BBSIS", key).dropna(subset=["OBS_VALUE"])
            out["series"][f"BBSIS.{key}"] = {
                "url": BBK.format(flow="BBSIS", key=key),
                "first": df["TIME_PERIOD"].iloc[0], "last": df["TIME_PERIOD"].iloc[-1],
                "n_obs": int(len(df)),
            }
        s = out["series"].values()
        out.update(status="ok", url=BBK.format(flow="BBSIS", key="D.I.ZST.ZI.EUR.S1311.B.A604.R{TT}XX.R.A.A._Z._Z.A"),
                   first=min(x["first"] for x in s), last=max(x["last"] for x in s),
                   note="Courbe allemande, cohérente émetteur avec les Bund€i/OBL€i")
    except Exception as e:  # noqa: BLE001
        out.update(status="ko", reason=f"{type(e).__name__}: {e}")
    return out


_MAT_RE = re.compile(r"v\.(\d{2})\((\d{2})\)")


def _linker_maturity(title: str) -> date | None:
    """« Inflationsindex. Anl.v.14(30) » -> 2030-04-15 (tous les Bund€i/OBL€i échoient le 15 avril)."""
    m = _MAT_RE.search(title)
    if not m:
        return None
    return date(2000 + int(m.group(2)), 4, 15)


def bbk_linker_yields() -> tuple[pd.DataFrame, dict]:
    """Rendements réels quotidiens des Bund€i/OBL€i publiés par la Bundesbank (BBSSY).

    Découverte : toutes les séries REN des classes A630/A640 (la Bundesbank y range les
    indexés), filtrées sur le titre « Inflationsindex ».
    Retourne (observations longues, métadonnées par ISIN).
    """
    df = _bbk_csv("BBSSY", "D.REN.EUR.A630+A640..A")
    df = df[df["BBK_TITLE"].fillna("").str.contains("Inflationsindex")]
    meta = {}
    for isin, g in df.groupby("BBK_SEIS_ISIN"):
        title = g["BBK_TITLE"].iloc[0]
        mat = _linker_maturity(title)
        valid = g.dropna(subset=["OBS_VALUE"])
        meta[isin] = {
            "title": title,
            "comment": g["BBK_COMM_GEN"].iloc[0] if "BBK_COMM_GEN" in g else None,
            "maturity": mat.isoformat() if mat else None,
            "first": valid["TIME_PERIOD"].iloc[0], "last": valid["TIME_PERIOD"].iloc[-1],
            "n_obs": int(len(valid)),
        }
    obs = df.dropna(subset=["OBS_VALUE"])[["TIME_PERIOD", "BBK_SEIS_ISIN", "OBS_VALUE"]]
    obs = obs.rename(columns={"TIME_PERIOD": "date", "BBK_SEIS_ISIN": "isin", "OBS_VALUE": "real_yield"})
    obs["date"] = pd.to_datetime(obs["date"])
    return obs, meta


def bracket_coverage(obs: pd.DataFrame, meta: dict, start: str, end: str | None = None) -> dict:
    """Part des jours ouvrés (lun-ven) où >= 2 indexés cotés encadrent chaque maturité.

    Encadrer T = au moins un titre de durée résiduelle < T et un > T le même jour.
    """
    mats = {k: pd.Timestamp(v["maturity"]) for k, v in meta.items() if v["maturity"]}
    end = end or obs["date"].max()
    days = pd.bdate_range(start, end)
    quoted = obs.pivot_table(index="date", columns="isin", values="real_yield").reindex(days)
    res = {}
    for T in TENORS:
        ok = np.zeros(len(days), dtype=bool)
        for i, d in enumerate(days):
            row = quoted.iloc[i].dropna()
            rm = [(mats[isin] - d).days / 365.25 for isin in row.index if isin in mats]
            ok[i] = any(r < T for r in rm) and any(r > T for r in rm)
        s = pd.Series(ok, index=days)
        yearly = s.groupby(s.index.year).mean().round(3)
        res[f"{T}y"] = {"share_days_bracketed": round(float(s.mean()), 3),
                        "first_bracketed": s[s].index.min().date().isoformat() if s.any() else None,
                        "by_year": {int(k): float(v) for k, v in yearly.items()}}
    n_quoted = quoted.notna().sum(axis=1)
    res["n_linkers_quoted"] = {"min": int(n_quoted.min()), "max": int(n_quoted.max()),
                               "share_days_ge2": round(float((n_quoted >= 2).mean()), 3)}
    res["window"] = [str(pd.Timestamp(start).date()), str(pd.Timestamp(end).date())]
    return res


def probe_bbk_linkers() -> tuple[dict, dict | None]:
    out = {"name": "bbk_bbssy_linkers", "role": "linkers_DE", "format": "SDMX-CSV (API REST)",
           "licence": "Bundesbank : réutilisation libre avec mention de la source ; prix = Bundesbank-Referenzpreise (Börse Frankfurt)",
           "frequency": "daily", "url": BBK.format(flow="BBSSY", key="D.REN.EUR.A630+A640..A")}
    try:
        obs, meta = bbk_linker_yields()
        out.update(status="ok", first=min(m["first"] for m in meta.values()),
                   last=max(m["last"] for m in meta.values()), securities=meta,
                   note=("BBSSY ne couvre que les titres « courants » depuis 2012-03 ; "
                         "les Bund€i/OBL€i antérieurs (échéances 2013, 2016, 2018, 2020) n'y figurent pas (404). "
                         "Rendement réel = rendement ISMA sur prix clean réel, sans indexation."))
        cov = {"since_2012": bracket_coverage(obs, meta, L0_START),
               "since_2015": bracket_coverage(obs, meta, "2015-01-02")}
        return out, cov
    except Exception as e:  # noqa: BLE001
        out.update(status="ko", reason=f"{type(e).__name__}: {e}")
        return out, None


def probe_bbk_older_linkers() -> dict:
    """Vérifie l'absence des anciens indexés allemands dans BBSSY."""
    isins = {"DE0001030500": "Bund€i 2016", "DE0001030518": "OBL€i 2013",
             "DE0001030526": "Bund€i 2020", "DE0001030534": "OBL€i 2018"}
    res = {}
    for isin, name in isins.items():
        r = _get(BBK.format(flow="BBSSY", key=f"D.REN.EUR..{isin}.A"),
                 headers={"Accept": "application/vnd.sdmx.data+csv;version=1.0.0"})
        res[isin] = {"name": name, "http": r.status_code}
    found = [k for k, v in res.items() if v["http"] == 200]
    return {"name": "bbk_bbssy_older_linkers", "role": "linkers_DE",
            "status": "ok" if found else "ko", "url": BBK.format(flow="BBSSY", key="D.REN.EUR..{ISIN}.A"),
            "reason": None if found else "anciens Bund€i/OBL€i absents de BBSSY (HTTP 404)", "securities": res}


def probe_eurostat_hicpxt() -> dict:
    out = {"name": "eurostat_hicpxt", "role": "fixings_HICPxT", "format": "SDMX-CSV (API REST)",
           "licence": "Eurostat : réutilisation libre (décision 2011/833/UE)", "frequency": "monthly", "series": {}}
    try:
        for flow, dim in (("prc_hicp_minr", "M.I15.TOT_X_TBC.EA"), ("prc_hicp_midx", "M.I15.TOT_X_TBC.EA")):
            url = ESTAT.format(flow=flow, key=dim)
            r = _get(url, params={"format": "SDMX-CSV"})
            r.raise_for_status()
            df = pd.read_csv(io.StringIO(r.text)).dropna(subset=["OBS_VALUE"])
            out["series"][flow] = {"url": url, "first": df["TIME_PERIOD"].min(), "last": df["TIME_PERIOD"].max(),
                                   "n_obs": int(len(df))}
        s = out["series"]["prc_hicp_minr"]
        out.update(status="ok", url=s["url"], first=s["first"], last=s["last"],
                   note=("prc_hicp_midx (ECOICOP v1) est gelé à 2025-12 ; la série courante est "
                         "prc_hicp_minr (ECOICOP v2, dimension coicop18), code TOT_X_TBC inchangé"))
    except Exception as e:  # noqa: BLE001
        out.update(status="ko", reason=f"{type(e).__name__}: {e}")
    return out


def probe_ecb_fm() -> dict:
    """ECB FM : y a-t-il des rendements de titres indexés ou des swaps d'inflation ?"""
    out = {"name": "ecb_fm", "role": "linkers_or_ils", "format": "SDMX-CSV (API REST)", "url": ECB_FM}
    try:
        df = _ecb_csv(ECB_FM, detail="nodata")
        txt = (df["TITLE"].fillna("") + " " + df.get("TITLE_COMPL", pd.Series("", index=df.index)).fillna("")).str.lower()
        hits = df.loc[txt.str.contains("inflation|linked|real "), ["KEY", "TITLE"]]
        daily = hits[hits["KEY"].str.startswith("FM.D.")]
        out.update(status="ok" if len(daily) else "ko", n_series=int(len(df)),
                   matches=hits.to_dict("records"),
                   reason=None if len(daily) else "aucune série journalière d'indexés/ILS ; seulement des taux réels ex post mensuels")
    except Exception as e:  # noqa: BLE001
        out.update(status="ko", reason=f"{type(e).__name__}: {e}")
    return out


def probe_bdf_webstat() -> dict:
    """Banque de France Webstat (catalogue Opendatasoft) : séries de rendements OAT€i/OATi ?"""
    out = {"name": "bdf_webstat", "role": "linkers_FR", "format": "Opendatasoft catalogue API", "url": WEBSTAT}
    try:
        found = {}
        for q in ("OAT€i", "OATi", "inflation-linked", "point mort", "breakeven"):
            r = _get(WEBSTAT, params={"limit": 100, "where": f'search("{q}")'})
            r.raise_for_status()
            keys = [x["metas"]["custom"].get("series_key") for x in r.json().get("results", [])]
            found[q] = sorted({(k or "").split(".")[0] for k in keys} - {""})
        yield_like = {q: v for q, v in found.items() if any(p in ("FM", "MIR", "BDF") for p in v)}
        out.update(status="ko", dataset_families_by_query=found,
                   reason=("aucune série de rendement/prix OAT€i : les résultats « OATi » sont des stocks de détention "
                           "trimestriels (DET2) ; les familles FM ne contiennent que l'emprunt phare nominal 10 ans")
                   if not yield_like else f"à vérifier : {yield_like}")
    except Exception as e:  # noqa: BLE001
        out.update(status="ko", reason=f"{type(e).__name__}: {e}")
    return out


def probe_aft() -> dict:
    out = {"name": "aft_oatei", "role": "linkers_FR", "url": AFT_PAGE, "format": "XLSX (coefficients d'indexation) / page HTML"}
    try:
        r = _get(AFT_PAGE)
        cf = "cloudflare" in r.text.lower() or "just a moment" in r.text.lower()
        out.update(http=r.status_code, status="ko" if (r.status_code != 200 or cf) else "ok",
                   reason=("protection Cloudflare (challenge JS) : accès automatisé refusé, non contourné. "
                           "Contenu connu : coefficients d'indexation quotidiens (XLSX) et rendements de quelques OAT€i "
                           "sourcés Bloomberg (redistribution non licenciée) ; pas d'historique de prix par titre")
                   if (r.status_code != 200 or cf) else None)
    except Exception as e:  # noqa: BLE001
        out.update(status="ko", reason=f"{type(e).__name__}: {e}")
    return out


def probe_finanzagentur() -> dict:
    out = {"name": "finanzagentur", "role": "linkers_DE_meta", "url": FINANZAGENTUR, "format": "HTML + XLSX"}
    try:
        r = _get(FINANZAGENTUR)
        links = sorted(set(re.findall(r'href="([^"]+\.(?:xlsx|xls|csv))"', r.text)))
        out.update(http=r.status_code, status="ok" if r.status_code == 200 else "ko", files=links,
                   note=("seuls fichiers : archives des indices de référence (Referenzindex, base 2015/2025) ; "
                         "courbe de points morts affichée en graphique, pas d'historique téléchargeable"))
    except Exception as e:  # noqa: BLE001
        out.update(status="ko", reason=f"{type(e).__name__}: {e}")
    return out


def probe_static_ko() -> list[dict]:
    """Sources examinées par recherche documentaire, sans API exploitable."""
    return [
        {"name": "mef_btpei", "role": "linkers_IT", "status": "ko",
         "url": "https://www.dt.mef.gov.it/it/debito_pubblico/titoli_di_stato/",
         "reason": "le Tesoro publie les coefficients d'indexation BTP€i, pas d'historique de prix/rendements par titre"},
        {"name": "borsa_italiana_mot", "role": "linkers_IT", "status": "ko",
         "url": "https://www.borsaitaliana.it/",
         "reason": "pas d'API publique : prix BTP€i seulement en pages HTML ; extraction = scraping, CGU non vérifiées -> non tenté"},
        {"name": "bbk_bbsei", "role": "inflation_expectations", "status": "ko",
         "url": BBK.format(flow="BBSEI", key="M..."),
         "reason": "mensuel, anticipations Consensus Forecast (enquête), pas un prix de marché"},
        {"name": "bbk_price_lists_pdf", "role": "linkers_DE", "status": "ko",
         "url": "https://www.bundesbank.de/ (Kurse und Renditen börsennotierter Bundeswertpapiere)",
         "reason": "PDF mensuels (une date par fichier) : pas de série journalière ; non utilisé"},
    ]


def cmd_probe() -> int:
    REPORT_DIR.mkdir(parents=True, exist_ok=True)
    sources = [probe_ecb_yc(), probe_bbk_nominal()]
    linkers, cov = probe_bbk_linkers()
    sources += [linkers, probe_bbk_older_linkers(), probe_eurostat_hicpxt(), probe_ecb_fm(),
                probe_bdf_webstat(), probe_aft(), probe_finanzagentur(), *probe_static_ko()]
    nominal_ok = any(s["role"] == "nominal_zc" and s["status"] == "ok" for s in sources)
    share2 = cov["since_2012"]["2y"]["share_days_bracketed"] if cov else 0.0
    verdict = "GO" if (nominal_ok and share2 > 0.5) else "NO-GO"
    payload = {
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "sources": sources,
        "bracket_coverage_DE": cov,
        "l0": {"nominal_zc_daily_public": nominal_ok,
               "share_days_2y_bracketed_since_2012": share2,
               "rule": "GO si >= 2 indexés € encadrent le 2y la plupart des jours (> 50 %) depuis <= 2012 ET courbe nominale ZC publique journalière",
               "verdict": verdict},
    }
    PROBE_JSON.write_text(json.dumps(payload, indent=2, ensure_ascii=False, default=str))
    for s in sources:
        print(f"[{s['status']:>2}] {s['name']:<26} {s.get('first', '') or ''} -> {s.get('last', '') or ''}  {s.get('reason') or ''}")
    if cov:
        for T in TENORS:
            c = cov["since_2012"][f"{T}y"]
            print(f"  DE linkers bracket {T:>2}y since 2012: {c['share_days_bracketed']:.1%} (1er jour : {c['first_bracketed']})")
    print(f"L0 verdict: {verdict} -> {PROBE_JSON.relative_to(ROOT)}")
    return 0


# ================================================================ L1 : fetch / build / diagnose
LINKERS_DIR = ROOT / "data" / "raw" / "linkers"
NOMINAL_DIR = ROOT / "data" / "raw" / "nominal"
PROCESSED = ROOT / "data" / "processed" / "breakeven.parquet"
METHOD_MD = REPORT_DIR / "method.md"
DIAGNOSE_MD = REPORT_DIR / "diagnose.md"

RAW_FILES = {
    "linkers": LINKERS_DIR / "bbssy_linkers.parquet",      # date, isin, item (REN|KCP), value
    "hicpxt": LINKERS_DIR / "hicpxt_ea.parquet",           # month, hicpxt (I15)
    "bbk_sv": NOMINAL_DIR / "bbk_svensson.parquet",        # date, B0..B3, T1, T2
    "ecb_sv": NOMINAL_DIR / "ecb_yc_aaa_svensson.parquet",  # date, B0..B3, T1, T2
}

# Fiche des Bund€i (Finanzagentur) : coupon réel annuel, jouissance, premier coupon, échéance 15 avril, base HICPxT.
# Les coupons sont vérifiés à chaque build : rendement ISMA recalculé depuis le prix clean
# BBSSY (KCP) vs rendement publié (REN).
BONDS = {
    "DE0001030542": {"coupon": 0.10, "dated": "2012-03-23", "first_coupon": "2013-04-15", "maturity": "2023-04-15"},
    "DE0001030567": {"coupon": 0.10, "dated": "2015-03-12", "first_coupon": "2016-04-15", "maturity": "2026-04-15"},
    "DE0001030559": {"coupon": 0.50, "dated": "2014-04-10", "first_coupon": "2015-04-15", "maturity": "2030-04-15"},
    "DE0001030583": {"coupon": 0.10, "dated": "2021-02-11", "first_coupon": "2022-04-15", "maturity": "2033-04-15"},
    "DE0001030575": {"coupon": 0.10, "dated": "2015-04-15", "first_coupon": "2016-04-15", "maturity": "2046-04-15"},
}
L1_TENORS = {10: "2015-01-02", 5: "2018-04-16"}  # tenor -> début de la cible
OUT_START = "2012-03-22"                           # 1re cotation BBSSY
SV_COLS = ["B0", "B1", "B2", "B3", "T1", "T2"]
ECB_MAX_INCOMPLETE_DAYS = 5
T2_SWITCH = pd.Timestamp("2014-10-06")             # Bunds : règlement T+3 avant, T+2 après (CSDR)
T1_SWITCH = pd.Timestamp("2027-10-11")             # T+1 à partir de cette négociation (source : docs/assumptions.md)
MIN_SETTLED_DAYS = 180


def _cache(name: str, refresh: bool, fetcher) -> pd.DataFrame:
    path = RAW_FILES[name]
    if path.exists() and not refresh:
        print(f"cache hit : {path.relative_to(ROOT)}")
        return pd.read_parquet(path)
    df = fetcher()
    if df.empty:
        raise RuntimeError(f"{name} : téléchargement vide")
    path.parent.mkdir(parents=True, exist_ok=True)
    df.to_parquet(path, index=False)
    print(f"downloaded : {path.relative_to(ROOT)} ({len(df)} lignes)")
    return df


def _fetch_linkers() -> pd.DataFrame:
    frames = []
    for item in ("REN", "KCP"):
        df = _bbk_csv("BBSSY", f"D.{item}.EUR.A630+A640..A")
        df = df[df["BBK_TITLE"].fillna("").str.contains("Inflationsindex")].dropna(subset=["OBS_VALUE"])
        frames.append(pd.DataFrame({"date": pd.to_datetime(df["TIME_PERIOD"]), "isin": df["BBK_SEIS_ISIN"],
                                    "item": item, "value": df["OBS_VALUE"].astype(float)}))
    out = pd.concat(frames, ignore_index=True)
    unknown = set(out["isin"]) - set(BONDS)
    if unknown:
        raise RuntimeError(f"nouveaux Bund€i non décrits dans BONDS : {sorted(unknown)}")
    return out


def _fetch_hicpxt() -> pd.DataFrame:
    r = _get(ESTAT.format(flow="prc_hicp_minr", key="M.I15.TOT_X_TBC.EA"), params={"format": "SDMX-CSV"})
    r.raise_for_status()
    df = pd.read_csv(io.StringIO(r.text)).dropna(subset=["OBS_VALUE"])
    return pd.DataFrame({"month": pd.PeriodIndex(df["TIME_PERIOD"], freq="M").to_timestamp(),
                         "hicpxt": df["OBS_VALUE"].astype(float)}).sort_values("month").reset_index(drop=True)


def _fetch_bbk_sv() -> pd.DataFrame:
    cols = {}
    for c in SV_COLS:
        df = _bbk_csv("BBSIS", f"D.I.ZST.{c}.EUR.S1311.B.A604._Z.R.A.A._Z._Z.A")
        cols[c] = df.set_index(pd.to_datetime(df["TIME_PERIOD"]))["OBS_VALUE"]
    return pd.DataFrame(cols).dropna().rename_axis("date").reset_index()


def _fetch_ecb_sv() -> pd.DataFrame:
    names = {"BETA0": "B0", "BETA1": "B1", "BETA2": "B2", "BETA3": "B3", "TAU1": "T1", "TAU2": "T2"}
    key = "B.U2.EUR.4F.G_N_A.SV_C_YM." + "+".join(names)
    try:
        df = _ecb_csv(ECB_YC.format(key=key), detail="dataonly")
        df["date"] = pd.to_datetime(df["TIME_PERIOD"])
        fresh = df.pivot(index="date", columns="DATA_TYPE_FM", values="OBS_VALUE")
        fresh = fresh.rename(columns=names)[SV_COLS].astype(float).rename_axis(columns=None)
    except (KeyError, ValueError) as e:
        raise RuntimeError("ecb_sv : réponse invalide ou série manquante") from e
    complete = np.isfinite(fresh.to_numpy()).all(axis=1)
    incomplete = (~complete).sum()
    if incomplete > ECB_MAX_INCOMPLETE_DAYS:
        raise RuntimeError(f"ecb_sv : {incomplete} journées incomplètes sur {len(fresh)} dates reçues")
    if incomplete:
        print(f"ecb_sv : journées incomplètes retirées : {incomplete}")
    if not complete.any() or fresh.index.isna().any():
        raise RuntimeError("ecb_sv : courbe vide ou date invalide")
    return fresh[complete].reset_index()


def cmd_fetch(refresh: bool = False) -> int:
    _cache("linkers", refresh, _fetch_linkers)
    _cache("hicpxt", refresh, _fetch_hicpxt)
    _cache("bbk_sv", refresh, _fetch_bbk_sv)
    _cache("ecb_sv", refresh, _fetch_ecb_sv)
    return 0


# ---------------------------------------------------------------- maths obligataires
def svensson(p: np.ndarray, m: np.ndarray) -> np.ndarray:
    """Taux zéro-coupon (%) de Svensson ; p = (B0,B1,B2,B3,T1,T2), m en années.

    Continu avec les paramètres de la BCE, annuel avec ceux de la Bundesbank : lire ceux-ci par `bbk_zero`."""
    b0, b1, b2, b3, t1, t2 = p
    m = np.maximum(np.asarray(m, dtype=float), 1e-6)
    a, b = m / t1, m / t2
    fa, fb = (1 - np.exp(-a)) / a, (1 - np.exp(-b)) / b
    return b0 + b1 * fa + b2 * (fa - np.exp(-a)) + b3 * (fb - np.exp(-b))


def bbk_zero(p: np.ndarray, m: np.ndarray) -> np.ndarray:
    """Taux zéro-coupon continu (%) de la courbe Bundesbank, publiée en taux annuel : δ(m) = (1 + z)^−m
    (Schich, Discussion Paper 4/97 de la Bundesbank, note 3, équations 6 et 22)."""
    return 100 * np.log1p(svensson(p, m) / 100)


_TARGET_DAY = pd.offsets.CustomBusinessDay(holidays=target_holidays())


def _settle(d: pd.Timestamp) -> pd.Timestamp:
    """Règlement T+2 (T+3 avant 2014-10-06, T+1 à partir du 2027-10-11) en jours ouvrés TARGET."""
    return d + (3 if d.date() < T2_SWITCH.date() else 2 if d.date() < T1_SWITCH.date() else 1) * _TARGET_DAY


def _periods(a: pd.Timestamp, b: pd.Timestamp, mat: pd.Timestamp) -> float:
    """Périodes de coupon de a à b, act/act ICMA : chaque jour compte pour 1/365 ou 1/366 selon sa période théorique."""
    def position(d):
        prev = mat.replace(year=d.year - ((d.month, d.day) < (mat.month, mat.day)))
        return prev.year, (d - prev).days / (prev.replace(year=prev.year + 1) - prev).days
    (ya, fa), (yb, fb) = position(a), position(b)
    return yb - ya + (fb - fa)


def _terms(isin: str) -> tuple[float, pd.Timestamp, pd.Timestamp, pd.Timestamp]:
    """(coupon, jouissance, premier coupon, échéance) d'un titre de BONDS."""
    b = BONDS[isin]
    return b["coupon"], pd.Timestamp(b["dated"]), pd.Timestamp(b["first_coupon"]), pd.Timestamp(b["maturity"])


def _schedule(c: float, dated: pd.Timestamp, first: pd.Timestamp, mat: pd.Timestamp,
              settle: pd.Timestamp) -> tuple[list[pd.Timestamp], np.ndarray]:
    """Dates et montants des coupons annuels strictement après le règlement ; le premier, long ou court, court depuis la jouissance."""
    if not dated <= settle < mat:
        raise ValueError(f"règlement {settle.date()} hors de la vie du titre, [{dated.date()}, {mat.date()}[")
    dates = [d for y in range(first.year, mat.year + 1) if (d := mat.replace(year=y)) > settle]
    return dates, np.array([c * _periods(dated, d, mat) if d == first else c for d in dates])


def _bond_cf(isin: str, settle: pd.Timestamp):
    """(temps en années act/365.25, flux réels, coupon couru, périodes jusqu'au prochain coupon)."""
    return cashflows(*_terms(isin), settle)


def cashflows(c: float, dated: pd.Timestamp, first: pd.Timestamp, mat: pd.Timestamp, settle: pd.Timestamp):
    """Titre à coupon annuel c (%), jouissance dated, premier coupon first, échéance mat : mêmes sorties que _bond_cf."""
    dates, cf = _schedule(c, dated, first, mat, settle)
    cf[-1] += 100.0
    t = np.array([(d - settle).days / 365.25 for d in dates])
    start = dated if settle < first else mat.replace(year=dates[0].year - 1)
    return t, cf, c * _periods(start, settle, mat), _periods(settle, dates[0], mat)


def isma_yield(isin: str, settle: pd.Timestamp, clean: float) -> float:
    t, cf, ai, frac = _bond_cf(isin, settle)
    return ytm(cf, frac, clean + ai)


def ytm(cf: np.ndarray, frac: float, dirty: float) -> float:
    """Rendement ISMA à composition annuelle (%) du prix sale."""
    from scipy.optimize import brentq
    expo = frac + np.arange(len(cf))
    f = lambda y: (cf / (1 + y) ** expo).sum() - dirty  # noqa: E731
    return 100 * brentq(f, -0.5, 0.5)


def spread_to_nominal(isin: str, settle: pd.Timestamp, clean: float, zero, sv: np.ndarray, trade: pd.Timestamp) -> float:
    """Point mort continu b (%) tel que prix réel sale = Σ CF_k exp(-(z_n(t_k) - b) t_k).

    z_n = zero(sv, ·) : courbe nominale ZC continue (`bbk_zero` pour la Bundesbank, `svensson` pour la
    BCE) lue à la date de négociation, à la maturité comptée depuis la négociation, mais appliquée au temps t_k compté
    depuis le règlement. Taille de cette approximation : docs/assumptions.md, « Valeur relative Bund€i ».
    Hypothèse : point mort plat sur la vie du titre (un seul paramètre par titre).
    """
    from scipy.optimize import brentq
    t, cf, ai, _ = _bond_cf(isin, settle)
    t_tr = t + (settle - trade).days / 365.25
    zn = zero(sv, t_tr) / 100
    f = lambda b: (cf * np.exp(-(zn - b) * t)).sum() - (clean + ai)  # noqa: E731
    return 100 * brentq(f, -0.2, 0.3)


# ---------------------------------------------------------------- lag d'indexation et saisonnalité
def _ref_index(d: pd.Timestamp, hicp: pd.Series) -> float:
    """Indice de référence quotidien Bund€i : interpolation linéaire de HICPxT(M-3) et (M-2)."""
    m0 = (d - pd.DateOffset(months=3)).to_period("M").to_timestamp()
    m1 = (d - pd.DateOffset(months=2)).to_period("M").to_timestamp()
    w = (d.day - 1) / d.days_in_month
    return hicp[m0] if w == 0 else (1 - w) * hicp[m0] + w * hicp[m1]  # poids nul : m1 non lu


def last_known_month(trade: pd.Timestamp) -> pd.Timestamp:
    """Dernier mois HICPxT publié à la clôture de `trade` (règle prudente).

    L'HICP final du mois m sort vers le 17-23 de m+1 (janvier : fin février). Règle retenue :
    le mois m est réputé connu à partir du 1er jour de m+2. Jamais de look-ahead,
    au prix d'un mois de retard sur ~la moitié des jours.
    """
    return (trade.to_period("M") - 2).to_timestamp()


_SEASONAL_YEARS = 5


def seasonal_logs(hicp: pd.Series, last: pd.Timestamp, years: int = _SEASONAL_YEARS) -> pd.Series:
    """ln S(mois calendaire 1..12), estimé sur les `years` dernières années connues à `last`.

    Moyenne par mois calendaire des Δln m/m, centrée (somme nulle), cumulée puis centrée.
    ValueError si un des douze mois calendaires n'a aucune variation dans la fenêtre.
    """
    h = hicp[:last].asfreq("MS")  # mois absent = NaN : pas de variation sur deux mois comptée comme mensuelle
    dl = np.log(h).diff().dropna()
    dl = dl[dl.index > last - pd.DateOffset(years=years)]
    m = dl.groupby(dl.index.month).mean()
    missing = sorted(set(range(1, 13)) - set(m.index))
    if missing:
        raise ValueError(f"saisonnalité à {last:%Y-%m} : aucune variation mensuelle pour les mois calendaires {missing}")
    m = m - m.mean()
    s = m.reindex(range(1, 13)).cumsum()
    return s - s.mean()


def _lns_ref(d: pd.Timestamp, lns: pd.Series) -> float:
    """ln S de l'indice de référence à la date d (même interpolation que _ref_index)."""
    m0 = (d - pd.DateOffset(months=3)).month
    m1 = (d - pd.DateOffset(months=2)).month
    w = (d.day - 1) / d.days_in_month
    return (1 - w) * lns[m0] + w * lns[m1]


def _dated_first_releases() -> pd.DataFrame:
    """Keep the original publication base. Earlier rebased rows can include revisions."""
    from src import zc_curve as Z

    f = pd.read_csv(Z.FIXINGS, dtype=str)
    f = f[(f["vintage"] == "final") & (f["revision"] == "0")].dropna(subset=["published_on", "value"])
    f["month"] = pd.to_datetime(f["ref_month"], format="%Y-%m")
    original = np.where(f["month"] < Z.REBASE_MONTH, "2015=100", "2025=100")
    f = f[f["base"] == original].set_index("month").sort_index()
    if f.index.duplicated().any():
        raise ValueError("Duplicate first releases for the same month")
    f["day"] = pd.to_datetime(f["published_on"], utc=True).dt.tz_convert("Europe/Berlin").dt.date
    f["value"] = f["value"].astype(float)
    return f[["value", "base", "day"]]


def adjust(b_raw: float, settle: pd.Timestamp, maturity: pd.Timestamp, trade: pd.Timestamp,
           hicp: pd.Series, lns: pd.Series,
           known: Callable[[pd.Timestamp], pd.Timestamp] = last_known_month,
           first: pd.DataFrame | None = None) -> tuple[float, float, float]:
    """Retourne (b_sa, b_lag_sa, delta_years).

    b_sa (cible principale) : fenêtre Ref(s) -> Ref(T), corrigée de la saisonnalité aux deux
    bouts avec les facteurs interpolés quotidiennement comme l'indice de référence :
    b_sa = b_raw - (ln S_ref(T) - ln S_ref(s)) / τ. Varie continûment d'un jour à l'autre.

    b_raw (continu, %/an) mesure ln Ref(T)/Ref(s) / τ. La partie [Ref(s), I(L)] est déjà
    connue (L = mois d’ancrage). I(L) se situe, en temps de référence, au 1er jour
    de L+3 : Δ = (L+3 - s) années. b_lag = (τ·b_raw - ln(I(L)/Ref(s))) / (τ - Δ).
    Saisonnalité : b_lag_sa = b_lag - (ln S_ref(T) - ln S(L)) / (τ - Δ).
    """
    tau = (maturity - settle).days / 365.25
    L = known(trade)
    pos_L = L + pd.DateOffset(months=3)
    delta = (pos_L - settle).days / 365.25
    b_sa = b_raw - (_lns_ref(maturity, lns) - _lns_ref(settle, lns)) / tau * 100
    if settle > pos_L:
        next_month = L + pd.DateOffset(months=1)
        if (first is None or settle >= pos_L + pd.DateOffset(months=1)
                or L not in first.index or next_month not in first.index
                or first.loc[L, "base"] != first.loc[next_month, "base"]
                or max(first.loc[L, "day"], first.loc[next_month, "day"]) >= trade.date()):
            return b_sa, np.nan, delta
        hicp = first["value"]
    log_ratio = np.log(hicp[L] / _ref_index(settle, hicp))
    rem = tau - delta
    b_lag = (tau * b_raw / 100 - log_ratio) / rem * 100
    b_lag_sa = b_lag - (_lns_ref(maturity, lns) - lns[L.month]) / rem * 100
    return b_sa, b_lag_sa, delta


# ---------------------------------------------------------------- build
class _MissingRawFiles(SystemExit):
    """The build requires the raw cache, but the original diagnostic can run without it."""


def _load_raw() -> dict[str, pd.DataFrame]:
    missing = [str(p.relative_to(ROOT)) for p in RAW_FILES.values() if not p.exists() or not p.stat().st_size]
    if missing:
        raise _MissingRawFiles(f"fichiers bruts manquants ou vides (lancer `fetch`) : {missing}")
    return {k: pd.read_parquet(p) for k, p in RAW_FILES.items()}


PRICE_TOL = 0.05    # points de prix : |ISMA(KCP) - REN| x durée résiduelle
YIELD_TOL_BP = 2.0  # et écart de rendement > 2 bp => cotation incohérente (exclue)


def _wide_quotes(linkers: pd.DataFrame) -> pd.DataFrame:
    """Une ligne par (date, isin), colonnes KCP et REN toujours présentes, même si aucune cotation n'en porte."""
    w = linkers.pivot_table(index=["date", "isin"], columns="item", values="value")
    return w.reindex(columns=["KCP", "REN"]).reset_index()


def quote_consistency(linkers: pd.DataFrame) -> pd.DataFrame:
    """Compare le rendement ISMA recalculé depuis le prix clean (KCP) au rendement publié (REN).

    Valide les coupons de BONDS et repère les jours où prix et rendement Bundesbank se
    contredisent (ex. 2022-06-16 : ~10 bp sur tous les titres ; 2023-09-13 : -128 bp sur le 2026).
    Écart converti en points de prix (× durée résiduelle) pour ne pas pénaliser les titres
    proches de l'échéance, dont le rendement est très sensible à l'arrondi du prix.
    """
    w = _wide_quotes(linkers).dropna()
    rows = []
    for r in w.itertuples(index=False):
        mat = pd.Timestamp(BONDS[r.isin]["maturity"])
        s = _settle(r.date)
        if s >= mat:
            continue
        err = isma_yield(r.isin, s, r.KCP) - r.REN
        resid = (mat - r.date).days / 365.25
        rows.append({"date": r.date, "isin": r.isin, "err_bp": err * 100, "price_err": abs(err) * resid})
    out = pd.DataFrame(rows, columns=["date", "isin", "err_bp", "price_err"])
    # REN publié à 0,01 % avant 2024 (arrondi jusqu'à 0,5 bp) : il faut les deux conditions.
    out["ok"] = ~((out["err_bp"].abs() > YIELD_TOL_BP) & (out["price_err"] > PRICE_TOL))
    return out


def _lag_windows(hicp: pd.Series, first: pd.DataFrame) -> dict[pd.Timestamp, tuple[pd.Series, date]]:
    """Full five-year windows and the last publication day of their 61 levels."""
    from src import zc_curve as Z

    windows = {}
    for last in first.index:
        months = pd.date_range(last - pd.DateOffset(years=_SEASONAL_YEARS), last, freq="MS")
        days = first["day"].reindex(months)
        if days.notna().all() and hicp.reindex(months).notna().all():
            # Published levels when one base covers the window; the splice needs the 2025 average, known only later.
            one_base = first["base"].reindex(months).nunique() == 1
            levels = first["value"] if one_base else Z.load_fixings(Z.FIXINGS, strict=True)
            windows[last] = seasonal_logs(levels, last), days.max()
    return windows


def bond_level(raw: dict[str, pd.DataFrame],
               known: Callable[[pd.Timestamp], pd.Timestamp] = last_known_month,
               *, lag_control: bool = False) -> pd.DataFrame:
    """Une ligne par (date, isin) : rendement réel, contrôle ISMA, points morts par titre.
    `known` : dernier mois HICPxT connu un jour de négociation."""
    first = _dated_first_releases() if known is last_known_month else None
    lk = _wide_quotes(raw["linkers"])
    lk = lk.dropna(subset=["KCP"])
    qc = quote_consistency(raw["linkers"])
    bad = set(map(tuple, qc.loc[~qc["ok"], ["date", "isin"]].itertuples(index=False)))
    lk = lk[[(d, i) not in bad for d, i in zip(lk["date"], lk["isin"])]]
    hicp = raw["hicpxt"].set_index("month")["hicpxt"]
    if lag_control:
        if first is None:
            raise ValueError("Lag control requires the m+2 convention")
        windows = _lag_windows(hicp, first)
    bbk = raw["bbk_sv"].set_index("date")[SV_COLS]
    ecb = raw["ecb_sv"].set_index("date")[SV_COLS]
    lns_cache: dict[pd.Timestamp, pd.Series] = {}
    rows = []
    for r in lk.itertuples(index=False):
        d, isin = r.date, r.isin
        if d not in bbk.index:
            continue
        mat = pd.Timestamp(BONDS[isin]["maturity"])
        s = _settle(d)
        if (mat - s).days < MIN_SETTLED_DAYS:  # < 6 mois : rendement réel instable, exclu
            continue
        b_raw = spread_to_nominal(isin, s, r.KCP, bbk_zero, bbk.loc[d].to_numpy(), d)
        b_ecb = spread_to_nominal(isin, s, r.KCP, svensson, ecb.loc[d].to_numpy(), d) if d in ecb.index else np.nan
        L = known(d)
        if L not in lns_cache:
            lns_cache[L] = seasonal_logs(hicp, L)
        b_sa, b_lag, delta = adjust(b_raw, s, mat, d, hicp, lns_cache[L], known, first)
        b_ecb_sa = adjust(b_ecb, s, mat, d, hicp, lns_cache[L], known)[0] if np.isfinite(b_ecb) else np.nan
        rows.append({"date": d, "isin": isin, "resid_y": (mat - d).days / 365.25,
                     "ren": r.REN, "isma_check": isma_yield(isin, s, r.KCP),
                     "lag_first_release": delta < 0 and np.isfinite(b_lag),
                     "b_raw": b_raw, "b_lag": b_lag, "b_sa": b_sa, "b_ecb_sa": b_ecb_sa, "delta_y": delta})
        if lag_control:
            window = windows.get(L)
            rows[-1]["b_sa_control"], rows[-1]["b_lag_control"] = (
                adjust(b_raw, s, mat, d, hicp, window[0], known, first)[:2]
                if window and window[1] < d.date() else (np.nan, np.nan))
    return pd.DataFrame(rows)


def _bond_lives(bl: pd.DataFrame) -> dict[str, tuple[pd.Timestamp, pd.Timestamp]]:
    """Inclusive trade dates from first retained quote through the bond_level settlement cutoff."""
    life = {}
    for row in bl.sort_values("date").drop_duplicates("isin").itertuples(index=False):
        if row.isin in BONDS:
            maturity = pd.Timestamp(BONDS[row.isin]["maturity"], tz=row.date.tz)
        else:
            maturity = row.date + pd.DateOffset(days=round(row.resid_y * 365.25))
        cutoff = maturity - pd.DateOffset(days=MIN_SETTLED_DAYS)
        last = cutoff
        while _settle(last) > cutoff:
            last -= _TARGET_DAY
        life[row.isin] = (row.date, last)
    return life


def canonical_pair(d: pd.Timestamp, T: float, life: dict[str, tuple[pd.Timestamp, pd.Timestamp]]) -> tuple[str, str] | None:
    """Paire encadrante attendue parmi les titres éligibles à la date d.

    Si un des deux titres de la paire n'est pas coté ce jour-là, on ne bascule pas sur une
    paire plus large (artefact observé le 2023-09-13 : +91 bp sur le 5y) : la valeur est NaN.
    """
    alive = {i: (date.fromisoformat(BONDS[i]["maturity"]) - d.date()).days / 365.25
             for i, (first, last) in life.items() if first <= d <= last}
    lo = [i for i, r in alive.items() if r < T]
    hi = [i for i, r in alive.items() if r > T]
    if not lo or not hi:
        return None
    return max(lo, key=alive.get), min(hi, key=alive.get)


def interpolate_tenors(bl: pd.DataFrame, dates: pd.DatetimeIndex) -> pd.DataFrame:
    """Interpolation linéaire en durée résiduelle entre les 2 titres encadrants ; NaN sinon."""
    out = []
    by_date = {d: g.set_index("isin") for d, g in bl.groupby("date")}
    life = _bond_lives(bl)
    for d in dates:
        g = by_date.get(d)
        n = 0 if g is None else len(g)
        for T, start in L1_TENORS.items():
            rec = {"date": d, "tenor": f"{T}y", "issuer": "DE", "n_bonds": n, "flag_interp": False,
                   "bracket_gap_y": np.nan, "be_zc": np.nan, "be_zc_raw": np.nan, "be_zc_lag": np.nan,
                   "lag_first_release": False, "be_zc_ecb": np.nan, "isin_lo": None, "isin_hi": None}
            pair = canonical_pair(d, T, life) if d.date() >= date.fromisoformat(start) else None
            if g is not None and pair and pair[0] in g.index and pair[1] in g.index:
                a, b = g.loc[pair[0]].copy(), g.loc[pair[1]].copy()
                a["isin"], b["isin"] = pair
                w = (T - a["resid_y"]) / (b["resid_y"] - a["resid_y"])

                def ip(col):
                    return (1 - w) * a[col] + w * b[col]
                rec.update(flag_interp=True, bracket_gap_y=b["resid_y"] - a["resid_y"],
                           isin_lo=a["isin"], isin_hi=b["isin"],
                           be_zc=float(np.expm1(ip("b_sa") / 100) * 100),
                           lag_first_release=a.get("lag_first_release", False) and b.get("lag_first_release", False),
                           be_zc_lag=float(np.expm1(ip("b_lag") / 100) * 100),
                           be_zc_raw=float(np.expm1(ip("b_raw") / 100) * 100),
                           be_zc_ecb=float(np.expm1(ip("b_ecb_sa") / 100) * 100))
            out.append(rec)
    return pd.DataFrame(out)


SNAPSHOT_DIR = ROOT / "data" / "snapshots"
SNAPSHOT_KEY = "hicp_breakeven_de"


def write_snapshot(be: pd.DataFrame, out_dir: Path = SNAPSHOT_DIR, inputs: list[Path] | None = None) -> Path:
    """be_zc en table longue d'observations (colonnes d'inflation_model.observations + provenance) et entrée SOURCES.toml."""
    inputs = sorted(RAW_FILES.values()) if inputs is None else inputs
    obs = be.dropna(subset=["be_zc"])
    obs = pd.DataFrame({"series_id": "be_zc_de_" + obs["tenor"], "ref_period": obs["date"], "value": obs["be_zc"]})
    return write_observations(obs, out_dir / "breakeven_observations.csv", SNAPSHOT_KEY, inputs, inputs)


def write_observations(obs: pd.DataFrame, path: Path, key: str, inputs: list[Path], vintage_from: list[Path]) -> Path:
    """obs (series_id, ref_period = date d'observation, value[, available_at UTC][, fixings_publication]) -> CSV
    d'observations + entrée `key` du SOURCES.toml voisin. Sans colonne available_at : minuit Berlin du lendemain de ref_period.

    sha256 sur `inputs` ; vintage = date du dernier fetch parmi `vintage_from`.
    """
    h = hashlib.sha256()
    for p in inputs:
        h.update(Path(p).read_bytes())
    vintage = datetime.fromtimestamp(max(Path(p).stat().st_mtime for p in vintage_from), timezone.utc).date().isoformat()
    ref = pd.to_datetime(obs["ref_period"]).dt.normalize()
    # shortcut: heure de publication Bundesbank non mesurée (A11) ; minuit Berlin du lendemain, à affiner après A11.
    at = (ref + pd.Timedelta(days=1)).dt.tz_localize("Europe/Berlin").dt.tz_convert("UTC")
    if "available_at" in obs:
        at = obs["available_at"]
        if str(getattr(at.dt, "tz", None)) != "UTC":
            raise ValueError(f"{key} : available_at doit être en UTC")
    built = datetime.now(timezone.utc)
    snap = pd.DataFrame({"series_id": obs["series_id"], "ref_period": ref.dt.date, "value": obs["value"],
                         "available_at": at, "source_key": key, "vintage": vintage,
                         "sha256": h.hexdigest(), **obs.filter(["fixings_publication"])}).sort_values(["series_id", "ref_period"])
    out_dir = path.parent
    out_dir.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    snap.to_csv(tmp, index=False)
    tmp.replace(path)
    git = lambda *a: subprocess.run(["git", *a], cwd=ROOT, capture_output=True, text=True).stdout.strip()  # noqa: E731
    commit = (git("rev-parse", "HEAD") or "unknown") + ("-dirty" if git("status", "--porcelain", "--", "src") else "")
    toml = out_dir / "SOURCES.toml"
    sources = tomllib.loads(toml.read_text()) if toml.exists() else {}
    sources[key] = {"repo": "BenPfeffer-bot/hicp-swap-commodities", "commit": commit,
                    "path": path.name, "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
                    "rows": len(snap), "built_at": built.isoformat(timespec="seconds")}
    # shortcut: écriture TOML à plat (chaînes, entiers) ; passer à tomli-w si une entrée gagne dates ou tables.
    tmp = toml.with_suffix(".tmp")
    tmp.write_text("\n".join(f"[{k}]\n" + "".join(f"{f} = {json.dumps(v)}\n" for f, v in e.items())
                              for k, e in sources.items()))
    tmp.replace(toml)
    return path


def cmd_build() -> int:
    raw = _load_raw()
    bl = bond_level(raw)
    REPORT_DIR.mkdir(parents=True, exist_ok=True)
    bl.to_parquet(REPORT_DIR / "bond_level.parquet", index=False)
    qc = quote_consistency(raw["linkers"])
    qc.to_parquet(REPORT_DIR / "quote_consistency.parquet", index=False)
    by_isin = qc.groupby("isin")["err_bp"].apply(lambda e: e.abs().median()).round(2)
    print("contrôle coupons : médiane |ISMA(KCP) - REN| (bp) par ISIN :", by_isin.to_dict())
    print(f"cotations incohérentes exclues : {int((~qc['ok']).sum())} / {len(qc)} titre-jours",
          qc.loc[~qc["ok"]].groupby("date")["isin"].apply(list).rename(lambda d: str(d.date())).to_dict())
    if (by_isin > 0.5).any():
        print("ERREUR : coupons/convention incohérents avec la Bundesbank", file=sys.stderr)
        return 1
    dates = raw["bbk_sv"]["date"]
    dates = pd.DatetimeIndex(dates[dates >= OUT_START]).sort_values()
    be = interpolate_tenors(bl, dates)
    ns, fits, meta = build_ns(raw, dates)
    be = be.merge(ns, on=["date", "tenor"], how="left", validate="one_to_one")
    be["ns_n_bonds"] = be["ns_n_bonds"].fillna(0).astype("int64")
    check_frame(be, BREAKEVEN)
    fits.assign(beta=fits["beta"].apply(lambda b: None if b is None else [float(x) for x in b])).to_parquet(NS_FITS, index=False)
    (REPORT_DIR / "ns_meta.json").write_text(json.dumps(meta, indent=2))
    PROCESSED.parent.mkdir(parents=True, exist_ok=True)
    be.to_parquet(PROCESSED, index=False)
    snap = write_snapshot(be)
    print(f"écrit {snap.relative_to(ROOT)} et {(snap.parent / 'SOURCES.toml').relative_to(ROOT)}")
    cov = be.groupby("tenor").apply(lambda g: g.loc[g["date"] >= pd.Timestamp(L1_TENORS[int(g.name[:-1])]),
                                                     "be_zc"].notna().mean(), include_groups=False)
    print(f"écrit {PROCESSED.relative_to(ROOT)} : {len(be)} lignes ; couverture depuis le début de cible :",
          cov.round(3).to_dict())
    return 0


# ---------------------------------------------------------------- diagnose
def cmd_diagnose_lag() -> int:
    raw = _load_raw()
    bl = bond_level(raw, lag_control=True)
    if bl.empty:
        print("Aucun titre éligible. Seuil de 1 pb à 10 ans non vérifiable.")
        return 0
    missing = bl[bl["delta_y"] < 0]
    recovered = missing[missing["lag_first_release"]]
    print(f"Règlement après le 1er du mois suivant, {recovered['date'].nunique()}/{missing['date'].nunique()} "
          f"dates et {len(recovered)}/{len(missing)} couples date-titre récupérés.")
    dates = pd.DatetimeIndex(bl["date"].unique()).sort_values()
    be = interpolate_tenors(bl, dates)
    control = interpolate_tenors(bl.assign(b_lag=bl["b_lag_control"]), dates)
    be["gap_bp"] = (control["be_zc_lag"] - be["be_zc_lag"]) * 100
    print("be_zc_lag, saisonnalité sur cinq ans complets, premières publications moins série révisée.")
    for tenor, g in be.groupby("tenor"):
        gap = g["gap_bp"].dropna()
        print(f"{tenor}, valeurs disponibles {g['be_zc_lag'].count()}, dates communes {len(gap)}", end="")
        if gap.empty:
            print(", écart indisponible.")
        else:
            peak = g.loc[gap.abs().idxmax(), "date"]
            print(f", moyenne {gap.mean():+.3f} pb, maximum absolu {gap.abs().max():.3f} pb le {peak:%Y-%m-%d}.")
    ten = be.loc[be["tenor"] == "10y", "gap_bp"].abs().max()
    if pd.isna(ten):
        print("Seuil de 1 pb à 10 ans non vérifiable.")
    elif ten > 1:
        print("Seuil de 1 pb dépassé à 10 ans. be_zc_lag ne doit entrer dans aucun test prédictif.")
    else:
        print("Seuil de 1 pb à 10 ans non dépassé.")
    return 0


def _missing_pricing_inputs(raw: dict[str, pd.DataFrame]) -> list[str]:
    quotes = raw["linkers"]
    prices = quotes.loc[(quotes["item"] == "KCP") & quotes["value"].notna(), "date"]
    dates = prices[prices.isin(raw["bbk_sv"]["date"])].drop_duplicates()
    required = {month for last in dates.map(last_known_month).unique()
                for month in pd.date_range(last - pd.DateOffset(years=_SEASONAL_YEARS), last, freq="MS")}
    hicp = raw["hicpxt"]
    missing = sorted(required.difference(hicp.loc[hicp["hicpxt"].notna(), "month"]))
    issues = []
    if missing:
        issues.append("mois HICPxT Eurostat manquants (" + ", ".join(f"{m:%Y-%m}" for m in missing) + ")")
    for key in ("bbk_sv", "ecb_sv"):
        rates = raw[key]
        if rates.loc[rates["date"].isin(dates), SV_COLS].isna().any().any():
            issues.append(f"paramètres de taux incomplets dans {RAW_FILES[key].name}")
    return issues


def _seasonality_comparison() -> list[str]:
    from src import zc_curve as Z

    lines = ["", "## HICPxT et saisonnalité des piliers ZC synthétiques", ""]
    try:
        raw = _load_raw()
        fix = Z.load_fixings()
    except (_MissingRawFiles, FileNotFoundError, Z._MissingFixings) as exc:
        return lines + [f"Comparaison indisponible, {exc}"]
    issues = _missing_pricing_inputs(raw)
    if issues:
        return lines + ["Comparaison indisponible, " + ", ".join(issues) + "."]

    pillars = {f"zc_synth_hicpxt_{p}y": p for p in Z.PILLARS}
    curve = Z._curve_from_raw(raw, fix)
    strict = Z.strict_curve(raw)
    current = curve[curve["series_id"].isin(pillars)].dropna(subset=["value"])
    strict = strict[strict["series_id"].isin(pillars)].dropna(subset=["value"])
    gaps = Z.strict_gap(current, strict)
    common = current.merge(strict, on=["date", "series_id"], suffixes=("", "_strict"), validate="one_to_one")
    lines += ["Les deux courbes utilisent les mêmes cotations du cache actuel. "
             "La référence utilise la série Eurostat révisée. La version stricte ne retient que les premières "
             "publications d’iice dont la date est connue. L’écart mêle ce changement de série et des fenêtres "
             "de saisonnalité plus courtes en début d’historique.", "",
             "Les niveaux moyens et les écarts portent sur les dates communes à chaque maturité. "
             "Les absences comptent les dates de la référence sans valeur stricte. Écart = stricte − actuelle.", "",
             "| Pilier | Dates communes | Stricte absente | Actuelle (%) | Stricte (%) | Écart moyen (pb) | Écart absolu médian (pb) | Part extrapolée à plat |",
             "|---|---:|---:|---:|---:|---:|---:|---:|"]
    for sid, p in pillars.items():
        pair = common[common["series_id"] == sid]
        missing = (current["series_id"] == sid).sum() - len(pair)
        row = f"| {p}y | {len(pair)} | {missing} |"
        if pair.empty:
            lines.append(row + " — | — | — | — | — |")
        else:
            gap = gaps.loc[sid]
            flags = curve["series_id"] == f"extrap_synth_hicpxt_{p}y"
            extrap = curve.loc[flags & curve["date"].isin(pair["date"]), "value"].mean()
            lines.append(f"{row} {pair['value'].mean():.4f} | {pair['value_strict'].mean():.4f} | "
                         f"{gap['moyen']:+.1f} | {gap['médiane |·|']:.1f} | {extrap:.1%} |")
    return lines


def cmd_diagnose() -> int:
    be = pd.read_parquet(PROCESSED)
    bl = pd.read_parquet(REPORT_DIR / "bond_level.parquet")
    lines = ["# Diagnostic qualité — point mort DE 5y / 10y", "",
             f"Source : `{PROCESSED.relative_to(ROOT)}` (généré par `python -m src.breakeven build`).", "",
             "| Tenor | Fenêtre | Jours | % jours avec valeur | % interpolés | σ Δbe jour (bp) | p99 |Δbe| (bp) | sauts > 25 bp | jours de changement de paire | corr Δ vs contrôle ECB | écart moyen BBK−ECB (bp) | saisonnalité : moy. be_zc−brut (bp) | max |·| (bp) | lag : moy. be_zc_lag−be_zc (bp) | max |·| (bp) | σ Δ be_zc_lag (bp) | écart encadrant moyen (ans) |",
             "|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|"]
    stats = {}
    for T, start in L1_TENORS.items():
        g = be[(be["tenor"] == f"{T}y") & (be["date"] >= start)].set_index("date").sort_index()
        v = g["be_zc"]
        dv = v.diff().dropna() * 100
        pair = (g["isin_lo"].fillna("") + g["isin_hi"].fillna(""))
        switches = int(((pair != pair.shift()) & v.notna() & v.shift().notna()).sum())
        dctrl = g["be_zc_ecb"].diff()
        corr = float(v.diff().corr(dctrl))
        adj = (g["be_zc"] - g["be_zc_raw"]) * 100
        lag = (g["be_zc_lag"] - g["be_zc"]) * 100
        s = {"days": len(g), "cov": v.notna().mean(), "interp": g["flag_interp"].mean(),
             "sd": dv.std(), "p99": dv.abs().quantile(0.99), "jumps": int((dv.abs() > 25).sum()),
             "switches": switches, "corr_ecb": corr, "gap_ecb": ((g["be_zc"] - g["be_zc_ecb"]) * 100).mean(),
             "adj_mean": adj.mean(), "adj_max": adj.abs().max(), "lag_mean": lag.mean(), "lag_max": lag.abs().max(),
             "sd_lag": g["be_zc_lag"].diff().std() * 100, "gap": g["bracket_gap_y"].mean()}
        stats[T] = s
        lines.append(f"| {T}y | {start} → {g.index.max().date()} | {s['days']} | {s['cov']:.1%} | {s['interp']:.1%} | "
                     f"{s['sd']:.2f} | {s['p99']:.1f} | {s['jumps']} | {s['switches']} | {s['corr_ecb']:.3f} | "
                     f"{s['gap_ecb']:.1f} | {s['adj_mean']:.1f} | {s['adj_max']:.1f} | {s['lag_mean']:.1f} | {s['lag_max']:.1f} | "
                     f"{s['sd_lag']:.2f} | {s['gap']:.1f} |")
    # sauts > 25 bp : détail
    lines += ["", "## Sauts journaliers > 25 bp", ""]
    for T, start in L1_TENORS.items():
        g = be[(be["tenor"] == f"{T}y") & (be["date"] >= start)].set_index("date").sort_index()
        dv = g["be_zc"].diff() * 100
        j = dv[dv.abs() > 25]
        lines.append(f"- {T}y : {len(j)} saut(s)" + ("" if j.empty else " — " + ", ".join(
            f"{d.date()} ({x:+.0f} bp)" for d, x in j.items())))
    # bruit des titres individuels (rendement réel)
    lines += ["", "## Bruit par titre (Δ point mort brut du titre, bp/jour)", "", "| ISIN | échéance | σ | sauts > 25 bp |", "|---|---|---|---|"]
    for isin, g in bl.sort_values("date").groupby("isin"):
        d = g["b_raw"].diff() * 100
        lines.append(f"| {isin} | {BONDS[isin]['maturity']} | {d.std():.2f} | {int((d.abs() > 25).sum())} |")
    s10, s5 = stats[10], stats[5]
    reco = "10y" if (s10["cov"] >= s5["cov"] - 0.02 and s10["sd"] <= s5["sd"] * 1.1) else "à arbitrer"
    lines += ["", "## Recommandation", "",
              f"**Cible principale : {reco}.** Le 10y a une valeur {s10['cov']:.1%} des jours depuis 2015 "
              f"(5y : {s5['cov']:.1%} depuis 2018-04). Bruit journalier : σ {s10['sd']:.2f} bp contre {s5['sd']:.2f} bp. "
              f"Sauts > 25 bp : {s10['jumps']} contre {s5['jumps']}. "
              f"Saisonnalité : +{s10['adj_mean']:.0f} bp en moyenne en 10y, +{s5['adj_mean']:.0f} bp en 5y. "
              f"Lag d'indexation : {s10['lag_mean']:+.1f} bp en moyenne, jusqu'à {s10['lag_max']:.0f} bp en 10y "
              f"({s5['lag_max']:.0f} bp en 5y). "
              "Le 5y reste exploratoire : historique plus court, paires encadrantes plus proches de l'échéance, "
              "ajustement saisonnier proportionnellement plus fort. ",
              f"Limite du 10y : depuis 2023-04, il est interpolé entre le 2033 et le 2046 (écart actuel "
              f"{be[be['tenor'] == '10y']['bracket_gap_y'].dropna().iloc[-1]:.0f} ans), plutôt qu'entre deux titres proches de 10 ans. "
              "Les analyses journalières sont à recouper en hebdomadaire (corrélation des Δ avec le contrôle ECB : "
              f"{s10['corr_ecb']:.2f} en journalier)."]
    lines += _seasonality_comparison()
    DIAGNOSE_MD.write_text("\n".join(lines) + "\n")
    print("\n".join(lines))
    return 0


# ================================================================ L8 : courbe réelle Nelson-Siegel
# Chaque jour, une courbe réelle ZC (continue, corrigée de la saisonnalité) est ajustée sur
# les prix de tous les Bund€i retenus ce jour-là ; be_ns = z_nominal(τ) − r_réel(τ).
NS_MIN_BONDS = 3        # < 3 titres : pas d'ajustement (NaN)
NS_SV_MIN_BONDS = 5     # Svensson (4 facteurs) seulement à partir de 5 titres, et si gain net
NS_RMSE_MAX_BP = 15.0   # ajustement rejeté (NaN) au-delà
NS_LAM_BOUNDS = (0.3, 30.0)  # bornes de λ (années) pour le pré-ajustement libre
NS_FITS = REPORT_DIR / "ns_fits.parquet"
NS_MD = REPORT_DIR / "ns.md"
NS_COLS = ["be_ns", "be_ns_ecb", "ns_n_bonds", "ns_rmse_bp"]


def ns_loadings(m: np.ndarray, lam: float, lam2: float | None = None) -> np.ndarray:
    """Charges Nelson-Siegel (3 colonnes) ou Svensson (4 colonnes si lam2) du taux ZC en m années."""
    m = np.maximum(np.asarray(m, dtype=float), 1e-6)
    a = m / lam
    fa = (1 - np.exp(-a)) / a
    cols = [np.ones_like(m), fa, fa - np.exp(-a)]
    if lam2 is not None:
        b = m / lam2
        fb = (1 - np.exp(-b)) / b
        cols.append(fb - np.exp(-b))
    return np.column_stack(cols)


def ns_zero(beta: np.ndarray, m, lam: float, lam2: float | None = None) -> np.ndarray:
    """Taux ZC continu (%) de la courbe NS(S) de paramètres beta."""
    return ns_loadings(np.atleast_1d(m), lam, lam2) @ np.asarray(beta)


def real_bond_inputs(isin: str, d: pd.Timestamp, clean: float, lns: pd.Series) -> dict:
    """Flux réels d'un Bund€i au règlement de d, corrigés de la saisonnalité de l'indexation.

    Prix sale réel = Σ CF_k · S_ref(T_k)/S_ref(s) · exp(−r_sa(t_k) t_k) : chaque flux est multiplié par
    le facteur saisonnier de sa date de paiement relatif au règlement (même correction que `adjust`,
    qui donne b_sa = b_raw − [ln S_ref(T) − ln S_ref(s)]/τ pour un point mort plat).
    """
    s = _settle(d)
    mat = pd.Timestamp(BONDS[isin]["maturity"])
    dates, _ = _schedule(*_terms(isin), s)
    t, cf, ai, _ = _bond_cf(isin, s)
    ls = _lns_ref(s, lns)
    cf_sa = cf * np.exp(np.array([_lns_ref(x, lns) for x in dates]) - ls)
    dirty = clean + ai
    from scipy.optimize import brentq
    y = brentq(lambda y: (cf_sa * np.exp(-y * t)).sum() - dirty, -0.5, 0.5)
    dur = float((t * cf_sa * np.exp(-y * t)).sum() / dirty)
    return {"isin": isin, "t": t, "cf": cf_sa, "dirty": dirty, "y": 100 * y, "dur": dur,
            "resid_y": (mat - d).days / 365.25, "lag_y": (s - d).days / 365.25}


def _stack(bonds: list[dict]) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    t = np.concatenate([b["t"] for b in bonds])
    cf = np.concatenate([b["cf"] for b in bonds])
    starts = np.cumsum([0] + [len(b["t"]) for b in bonds[:-1]])
    return t, cf, starts, np.array([b["dirty"] for b in bonds]), np.array([b["dur"] for b in bonds])


def _ns_resid(beta, bonds, lam, lam2, weights, stacked=None):
    t, cf, starts, dirty, dur = stacked if stacked is not None else _stack(bonds)
    r = ns_zero(beta, t, lam, lam2) / 100
    p = np.add.reduceat(cf * np.exp(-r * t), starts)
    # erreur de prix relative / duration = erreur de rendement (bp) ; "equal" : erreur de prix brute (centimes)
    return (p - dirty) / dirty / dur * 1e4 if weights == "inv_dur" else (p - dirty) * 100


def fit_ns_day(bonds: list[dict], lam: float, lam2: float | None = None, weights: str = "inv_dur") -> dict:
    """Ajuste NS (ou Svensson si lam2) sur les titres d'un seul jour ; ne lit que `bonds`.

    Départ déterministe : MCO des rendements continus des titres sur les charges à leur échéance
    (approximation ZC, coupons ≤ 0,5 %), puis moindres carrés non linéaires sur les prix.
    Retourne beta, rmse_bp (erreur de rendement équivalente, toujours en bp) et n.
    """
    from scipy.optimize import least_squares
    X = ns_loadings(np.array([b["t"][-1] for b in bonds]), lam, lam2)
    y = np.array([b["y"] for b in bonds])
    beta0 = np.linalg.lstsq(X, y, rcond=None)[0]
    st = _stack(bonds)
    k = X.shape[1]
    with np.errstate(over="ignore", invalid="ignore"):
        if not np.isfinite(_ns_resid(beta0, bonds, lam, lam2, weights, st)).all():
            beta0 = np.r_[y.mean(), np.zeros(k - 1)]
        try:
            res = least_squares(_ns_resid, beta0, args=(bonds, lam, lam2, weights, st), method="lm",
                                xtol=1e-12, ftol=1e-12)
        except ValueError:  # résidus non finis : ajustement impossible ce jour-là
            return {"beta": beta0, "n": len(bonds), "k": k, "sse_bp": np.inf, "rmse_bp": np.inf, "ok": False}
        ybp = _ns_resid(res.x, bonds, lam, lam2, "inv_dur", st)
    ok = bool(res.success) and bool(np.isfinite(ybp).all())
    return {"beta": res.x, "n": len(bonds), "k": k, "sse_bp": float((ybp ** 2).sum()) if ok else np.inf,
            "rmse_bp": float(np.sqrt((ybp ** 2).mean())) if ok else np.inf, "ok": ok}


def _ns_day_inputs(raw: dict[str, pd.DataFrame],
                   known: Callable[[pd.Timestamp], pd.Timestamp] = last_known_month) -> dict[pd.Timestamp, list[dict]]:
    """Titres retenus par jour : mêmes filtres que `bond_level` (cotations cohérentes, ≥ 6 mois, courbe BBK du jour)."""
    lk = _wide_quotes(raw["linkers"])
    lk = lk.dropna(subset=["KCP"])
    qc = quote_consistency(raw["linkers"])
    bad = set(map(tuple, qc.loc[~qc["ok"], ["date", "isin"]].itertuples(index=False)))
    hicp = raw["hicpxt"].set_index("month")["hicpxt"]
    bbk_dates = set(raw["bbk_sv"]["date"])
    lns_cache: dict[pd.Timestamp, pd.Series] = {}
    out: dict[pd.Timestamp, list[dict]] = {}
    for r in lk.itertuples(index=False):
        d, isin = r.date, r.isin
        if (d, isin) in bad or d not in bbk_dates:
            continue
        if (pd.Timestamp(BONDS[isin]["maturity"]) - _settle(d)).days < MIN_SETTLED_DAYS:
            continue
        L = known(d)
        if L not in lns_cache:
            lns_cache[L] = seasonal_logs(hicp, L)
        out.setdefault(d, []).append(real_bond_inputs(isin, d, r.KCP, lns_cache[L]))
    return out


def prefit_lambda(days: dict[pd.Timestamp, list[dict]], min_bonds: int = 4, every: int = 5) -> dict:
    """Pré-ajustement libre (β, λ) un jour sur `every` parmi les jours à ≥ min_bonds titres ;
    λ d'un jour = médiane des pré-ajustements faits jusqu'à ce jour inclus, NaN avant le premier.
    Le sous-échantillonnage ne sert qu'à borner le temps de calcul."""
    from scipy.optimize import least_squares
    lams = []
    eligible = [d for d in sorted(days) if len(days[d]) >= min_bonds][::every]
    if not eligible:
        return {"lam": pd.Series(np.nan, index=sorted(days)), "n_days": 0, "p10": None, "p90": None, "share_at_bounds": None}
    for d in eligible:
        bonds = days[d]
        st = _stack(bonds)

        def f(p, bonds=bonds, st=st):
            return _ns_resid(p[:3], bonds, p[3], None, "inv_dur", st)
        best = None
        for l0 in (1.0, 3.0, 10.0):  # plusieurs départs : λ mal identifié avec 4-5 titres
            st = fit_ns_day(bonds, l0)["beta"]
            r = least_squares(f, np.r_[st, l0], bounds=([-np.inf] * 3 + [NS_LAM_BOUNDS[0]], [np.inf] * 3 + [NS_LAM_BOUNDS[1]]))
            if best is None or r.cost < best.cost:
                best = r
        lams.append(best.x[3])
    path = pd.Series(lams, index=eligible).expanding().median().reindex(sorted(days), method="ffill")
    lams = np.array(lams)
    return {"lam": path, "n_days": len(lams), "p10": float(np.quantile(lams, 0.1)),
            "p90": float(np.quantile(lams, 0.9)), "share_at_bounds": float(np.mean(
                (lams <= NS_LAM_BOUNDS[0] * 1.01) | (lams >= NS_LAM_BOUNDS[1] * 0.99)))}


def prefit_lambda2(days: dict[pd.Timestamp, list[dict]], lam: pd.Series) -> pd.Series:
    """λ2 Svensson de chaque jour : minimise la SSE (grille) cumulée sur les jours à ≥ 5 titres jusqu'à ce
    jour inclus, chacun avec son λ1 ; NaN avant le premier."""
    five = [d for d in sorted(days) if len(days[d]) >= NS_SV_MIN_BONDS]
    if not five:
        return pd.Series(np.nan, index=lam.index)
    grid = np.arange(1.0, 30.01, 1.0)
    sse = np.cumsum([[fit_ns_day(days[d], lam[d], l2)["sse_bp"] for l2 in grid] for d in five], axis=0)
    sse[np.abs(grid - lam[five].to_numpy()[:, None]) <= 0.5] = np.inf  # λ2 ≈ λ1 : charges colinéaires
    return pd.Series(grid[sse.argmin(axis=1)], index=five).reindex(lam.index, method="ffill")


def ns_curves(days: dict[pd.Timestamp, list[dict]], lam: float | pd.Series, lam2: float | pd.Series | None,
              weights: str = "inv_dur") -> pd.DataFrame:
    """Une ligne par jour : modèle retenu, β, n, rmse. Svensson si n ≥ 5 et gain net en variance
    résiduelle ajustée des degrés de liberté (SSE/(n−k) strictement plus faible).
    `lam` et `lam2` : constantes, ou une valeur par jour ; pas d'ajustement les jours où λ est NaN."""
    rows = []
    lams, lams2 = pd.Series(lam, index=sorted(days)), pd.Series(lam2, index=sorted(days), dtype=float)
    for d in sorted(days):
        lam, lam2 = lams[d], lams2[d]
        bonds = days[d]
        n = len(bonds)
        rec = {"date": d, "n": n, "model": None, "beta": None, "lam": lam, "lam2": np.nan, "rmse_bp": np.nan,
               "m_min": min(b["resid_y"] for b in bonds), "m_max": max(b["resid_y"] for b in bonds),
               "lag_y": bonds[0]["lag_y"], "isins": ",".join(sorted(b["isin"] for b in bonds))}
        if n >= NS_MIN_BONDS and np.isfinite(lam):
            fit = fit_ns_day(bonds, lam, None, weights)
            model = "NS"
            if np.isfinite(lam2) and n >= NS_SV_MIN_BONDS:
                sv = fit_ns_day(bonds, lam, lam2, weights)
                if sv["sse_bp"] / (n - 4) < fit["sse_bp"] / (n - 3):
                    fit, model = sv, "NSS"
            rec.update(model=model, beta=list(fit["beta"]), rmse_bp=fit["rmse_bp"],
                       lam2=lam2 if model == "NSS" else np.nan)
        rows.append(rec)
    return pd.DataFrame(rows)


def ns_breakeven(fits: pd.DataFrame, bbk: pd.DataFrame, ecb: pd.DataFrame, dates: pd.DatetimeIndex) -> pd.DataFrame:
    """be_ns(τ) = exp(z_n(τ) − r_sa(τ)) − 1 (Fisher exact, %), τ = T ans depuis la négociation.

    Comme `spread_to_nominal`, le nominal est lu en maturité depuis la négociation et le réel en
    maturité depuis le règlement. NaN si < 3 titres, rmse > seuil, τ hors de [m_min, m_max] des
    titres cotés ce jour-là, ou avant le début de cible du tenor.
    """
    f = fits.set_index("date")
    rows = []
    for d in dates:
        for T, start in L1_TENORS.items():
            rec = {"date": d, "tenor": f"{T}y", "be_ns": np.nan, "be_ns_ecb": np.nan, "ns_n_bonds": 0, "ns_rmse_bp": np.nan}
            if d in f.index:
                r = f.loc[d]
                rec.update(ns_n_bonds=int(r["n"]), ns_rmse_bp=r["rmse_bp"])
                usable = (r["model"] is not None and r["rmse_bp"] <= NS_RMSE_MAX_BP
                          and r["m_min"] <= T <= r["m_max"] and d >= pd.Timestamp(start))
                if usable:
                    lam2 = None if r["model"] == "NS" else r["lam2"]
                    zr = float(ns_zero(r["beta"], T - r["lag_y"], r["lam"], lam2)[0])
                    zn = float(bbk_zero(bbk.loc[d].to_numpy(), np.array([T]))[0])
                    rec["be_ns"] = float(np.expm1((zn - zr) / 100) * 100)
                    if d in ecb.index:
                        ze = float(svensson(ecb.loc[d].to_numpy(), np.array([T]))[0])
                        rec["be_ns_ecb"] = float(np.expm1((ze - zr) / 100) * 100)
            rows.append(rec)
    return pd.DataFrame(rows)


def _num(x: float | None, spec: str, unit: str = "") -> str:
    return "indisponible" if x is None else format(x, spec) + unit


def build_ns(raw: dict[str, pd.DataFrame], dates: pd.DatetimeIndex, weights: str = "inv_dur",
             verbose: bool = True, known: Callable[[pd.Timestamp], pd.Timestamp] | None = None,
             known_out: Callable[[pd.Timestamp], pd.Timestamp] | None = None) -> tuple[pd.DataFrame, pd.DataFrame, dict]:
    """`known` : dernier mois HICPxT connu un jour donné ; `known_out` : la même règle pour les courbes de `dates`, sans effet sur λ."""
    days = _ns_day_inputs(raw) if known is None else _ns_day_inputs(raw, known)
    pre = prefit_lambda(days)
    lam = pre["lam"]
    lam2 = prefit_lambda2(days, lam)
    if known_out is not None:
        days |= _ns_day_inputs({**raw, "linkers": raw["linkers"][raw["linkers"]["date"].isin(dates)]}, known_out)
    fits = ns_curves(days, lam, lam2, weights)
    bbk = raw["bbk_sv"].set_index("date")[SV_COLS]
    ecb = raw["ecb_sv"].set_index("date")[SV_COLS]
    ns = ns_breakeven(fits, bbk, ecb, dates)
    meta = {**pre, "weights": weights,
            **{k: None if np.isnan(x.iloc[-1]) else float(x.iloc[-1]) for k, x in (("lam", lam), ("lam2", lam2))},
            "n_nss_days": int((fits["model"] == "NSS").sum()),
            "n_rejected_rmse": int((fits["rmse_bp"] > NS_RMSE_MAX_BP).sum())}
    if verbose:
        print(f"NS : dernier λ = {_num(meta['lam'], '.2f', ' a')} (médiane de {pre['n_days']} pré-ajustements libres, "
              f"p10 {_num(pre['p10'], '.2f')}, p90 {_num(pre['p90'], '.2f')}) ; "
              f"dernier λ2 Svensson = {_num(meta['lam2'], '.1f', ' a')} ; "
              f"jours NSS : {meta['n_nss_days']} ; jours rejetés (rmse > {NS_RMSE_MAX_BP:.0f} bp) : {meta['n_rejected_rmse']}")
    return ns, fits, meta


POST_2023 = "2023-04-17"  # 10y interpolé entre le 2033 et le 2046 à partir de cette date


def _dcorr(a: pd.Series, b: pd.Series, weekly: bool, step: int = 1) -> tuple[float, int]:
    """Corrélation des Δ (jours ouvrés consécutifs de la série, ou fin de semaine) ; NaN cassent la Δ."""
    if weekly:
        a, b = a.resample("W-FRI").last(), b.resample("W-FRI").last()
    da, db = a.diff(step), b.diff(step)
    ok = da.notna() & db.notna()
    return float(da[ok].corr(db[ok])), int(ok.sum())


def ns_quality(be: pd.DataFrame, T: int, start: str, cols: tuple[str, ...] = ("be_ns", "be_ns_ecb")) -> dict:
    """Statistiques L8 sur l'échantillon commun (be_ns, be_ns_ecb, be_zc, be_zc_ecb tous présents)."""
    ns, ns_ecb = cols
    g = be[(be["tenor"] == f"{T}y") & (be["date"] >= start)].set_index("date").sort_index()
    g = g.where(g[[ns, ns_ecb, "be_zc", "be_zc_ecb"]].notna().all(axis=1))  # garde le calendrier, NaN = trou
    out = {}
    for label, s0 in (("all", start), ("post2023", POST_2023)):
        h = g.loc[s0:]
        for w in (False, True):
            k = f"{label}_{'w' if w else 'd'}"
            out[f"ns_vs_nsecb_{k}"], out[f"n_{k}"] = _dcorr(h[ns], h[ns_ecb], w)
            out[f"ns_vs_zcecb_{k}"], _ = _dcorr(h[ns], h["be_zc_ecb"], w)
            out[f"zc_vs_zcecb_{k}"], _ = _dcorr(h["be_zc"], h["be_zc_ecb"], w)
        k = f"{label}_2d"
        out[f"ns_vs_nsecb_{k}"], out[f"n_{k}"] = _dcorr(h[ns], h[ns_ecb], False, 2)
        out[f"ns_vs_zcecb_{k}"], _ = _dcorr(h[ns], h["be_zc_ecb"], False, 2)
        out[f"zc_vs_zcecb_{k}"], _ = _dcorr(h["be_zc"], h["be_zc_ecb"], False, 2)
        out[f"ns_vs_zc_{label}_d"], _ = _dcorr(h[ns], h["be_zc"], False)
        # autocorrélation d'ordre 1 des Δ : un bruit de mesure iid la rend négative (−σ²e / (σ²Δ + 2σ²e))
        for c, nm in ((ns, "ns"), ("be_zc", "zc")):
            dd = h[c].diff()
            out[f"ac1_{nm}_{label}"] = float(dd.corr(dd.shift()))
    dns, dzc = g[ns].diff() * 100, g["be_zc"].diff() * 100
    out.update(sd_ns=float(dns.std()), sd_zc=float(dzc.std()), jumps_ns=int((dns.abs() > 25).sum()),
               jumps_zc=int((dzc.abs() > 25).sum()), gap_mean_bp=float(((g[ns] - g["be_zc"]) * 100).mean()),
               gap_sd_bp=float(((g[ns] - g["be_zc"]) * 100).std()), level_corr=float(g[ns].corr(g["be_zc"])),
               days_common=int(g[ns].notna().sum()))
    return out


_MIN_LAG_PAIRS = 100
_EQUIVALENT = "pas de corrélation au-delà de ±0,10"


def _lag_interval(x: np.ndarray, y: np.ndarray) -> tuple[float, float] | None:
    """90% percentile interval from paired, non-circular moving blocks."""
    n, block = len(x), 10
    if n < _MIN_LAG_PAIRS or not np.isfinite(x).all() or not np.isfinite(y).all():
        return None
    rng = np.random.default_rng(0)
    starts = rng.choice(n - block + 1, size=(2000, (n + block - 1) // block))
    offsets = np.arange(block)
    correlations = []
    for draw in starts:
        idx = (draw[:, None] + offsets).ravel()[:n]
        a, b = x[idx], y[idx]
        if a.min() == a.max() or b.min() == b.max():
            return None
        a = a - a.mean()
        b = b - b.mean()
        correlations.append((a @ b) / np.sqrt((a @ a) * (b @ b)))
    lo, hi = np.quantile(correlations, [0.05, 0.95])
    return (lo, hi) if np.isfinite([lo, hi]).all() else None


def _lag_verdict(interval: tuple[float, float] | None) -> str:
    if interval is None or not np.isfinite(interval).all():
        return "non évaluable"
    lo, hi = interval
    if -0.10 < lo and hi < 0.10:
        return _EQUIVALENT
    if lo > 0.10 or hi < -0.10:
        return "corrélation présente"
    return "non tranché"


def timing_diagnostic(raw: dict[str, pd.DataFrame], since: str = "2021-03-01") -> dict[str, dict[int, float] | None]:
    """Corrélations décalées des Δ : rendement réel Bund€i vs nominal ZC BBK / BCE, et BBK vs BCE (10y).
    None pour un titre sans aucun `REN` dans l'historique."""
    return _timing_diagnostic(raw, since)[0]


def _timing_diagnostic(raw: dict[str, pd.DataFrame], since: str = "2021-03-01"):
    bbk = raw["bbk_sv"].set_index("date")[SV_COLS]
    ecb = raw["ecb_sv"].set_index("date")[SV_COLS]
    lk = raw["linkers"]
    ren = lk[lk["item"] == "REN"].pivot_table(index="date", columns="isin", values="value")

    def z(zero, curve, T):
        return pd.Series(zero(curve.to_numpy().T, T), index=curve.index)

    pairs = {}

    def lags(a, b, year=None):
        j = pd.concat([a, b], axis=1, keys=["a", "b"]).dropna().loc[since:].diff()
        result = {}
        for k in (-1, 0, 1):
            shifted = j["b"].shift(k)
            result[k] = float(j["a"].corr(shifted))
            if year and k:
                pairs[year, k] = pd.concat([j["a"], shifted], axis=1).dropna().to_numpy().T
        return result

    out = {"nominal BBK 10y vs nominal BCE 10y": lags(z(bbk_zero, bbk, 10.0), z(svensson, ecb, 10.0))}
    for isin in ("DE0001030583", "DE0001030575"):
        year = BONDS[isin]["maturity"][:4]
        if isin not in ren:
            out[f"réel {year}"] = None
            for k in (-1, 1):
                pairs[year, k] = None
            continue
        T = round((pd.Timestamp(BONDS[isin]["maturity"]) - pd.Timestamp("2024-01-01")).days / 365.25)
        out[f"réel {year} vs nominal BBK {T}y"] = lags(ren[isin], z(bbk_zero, bbk, float(T)), year)
        out[f"réel {year} vs nominal BCE {T}y"] = lags(ren[isin], z(svensson, ecb, float(T)))
    return out, pairs


def cmd_diagnose_ns() -> int:
    be = pd.read_parquet(PROCESSED)
    fits = pd.read_parquet(NS_FITS)
    meta = json.loads((REPORT_DIR / "ns_meta.json").read_text())
    lines = ["# Diagnostic L8 — point mort `be_ns` (courbe réelle Nelson-Siegel ajustée chaque jour)", "",
             f"Source : `{PROCESSED.relative_to(ROOT)}` (`python -m src.breakeven build`), ajustements journaliers "
             f"`{NS_FITS.relative_to(ROOT)}`. Généré par `python -m src.breakeven diagnose-ns`.", ""]
    # colonnes existantes inchangées
    before = REPORT_DIR / "breakeven_before.parquet"
    if before.exists():
        b0 = pd.read_parquet(before)
        same = b0.columns.isin(be.columns).all() and len(b0) == len(be) and \
            be[b0.columns].reset_index(drop=True).equals(b0.reset_index(drop=True))
        lines += [f"Colonnes existantes identiques à `{before.relative_to(ROOT)}` : **{'oui' if same else 'NON'}** "
                  f"({len(b0.columns)} colonnes, {len(b0)} lignes).", ""]
    lines += ["## Méthode", "",
              "- Chaque jour, courbe réelle ZC continue r(m) = β0 + β1·f1(m/λ) + β2·f2(m/λ) ajustée sur les **prix "
              "clean `KCP`** de tous les Bund€i retenus ce jour-là (mêmes filtres que `be_zc` : cotations cohérentes, "
              "≥ 6 mois de vie). Flux réels multipliés par le facteur saisonnier S_ref(T_k)/S_ref(s) : la courbe est "
              "corrigée de la saisonnalité comme `be_zc`.",
              "- Les erreurs de prix relatives divisées par la duration approchent les erreurs de rendement. "
              "La variante à poids égaux en prix utilise les écarts de prix en centimes.",
              "- λ d'un jour = médiane des pré-ajustements libres (β, λ) faits **jusqu'à ce jour inclus**, un jour sur 5 "
              f"parmi ceux à ≥ 4 titres ; NaN avant le premier. Dernière valeur : {_num(meta['lam'], '.2f', ' an(s)')}, sur "
              f"{meta['n_days']} pré-ajustements (p10 : {_num(meta['p10'], '.2f')} ; p90 : {_num(meta['p90'], '.2f')} ; "
              f"part aux bornes {NS_LAM_BOUNDS} : {_num(meta['share_at_bounds'], '.0%')}).",
              f"- Svensson (λ2 par grille sur les seuls jours passés, dernière valeur : {_num(meta['lam2'], '.0f', ' a')}) seulement "
              f"les jours à ≥ 5 titres et si la variance résiduelle ajustée SSE/(n−k) baisse : {meta['n_nss_days']} jour(s).",
              "- Départ déterministe tiré des seules cotations du jour (MCO des rendements continus), puis moindres "
              "carrés non linéaires sur les prix : l'ajustement d'un jour ne dépend des jours précédents que par λ et λ2.",
              "- `be_ns` = exp(z_BBK(τ) − r(τ)) − 1 (Fisher exact, %), `be_ns_ecb` avec la courbe BCE AAA. NaN si "
              f"< {NS_MIN_BONDS} titres, si `ns_rmse_bp` > {NS_RMSE_MAX_BP:.0f} bp, ou si τ sort de [maturité min, max] "
              "des titres cotés (pas d'extrapolation).", ""]
    # ajustements
    f = fits[fits["model"].notna()]
    nb = fits["n"].value_counts().sort_index()
    lines += ["## Ajustements journaliers", "",
              f"Jours avec titres : {len(fits)} ; ajustés (≥ {NS_MIN_BONDS} titres) : {len(f)} ; rejetés pour rmse > "
              f"{NS_RMSE_MAX_BP:.0f} bp : {int((f['rmse_bp'] > NS_RMSE_MAX_BP).sum())}. Titres par jour : "
              + ", ".join(f"{k} → {v} j" for k, v in nb.items()) + ".", "",
              "| Titres | Jours | `ns_rmse_bp` médian | p95 | max |", "|---|---|---|---|---|"]
    for n, g in f.groupby("n"):
        lines.append(f"| {n} | {len(g)} | {g['rmse_bp'].median():.2f} | {g['rmse_bp'].quantile(0.95):.2f} | {g['rmse_bp'].max():.2f} |")
    lines.append(f"| tous | {len(f)} | {f['rmse_bp'].median():.2f} | {f['rmse_bp'].quantile(0.95):.2f} | {f['rmse_bp'].max():.2f} |")
    lines += ["", "Avec 3 titres et 3 facteurs, la courbe NS peut interpoler les trois prix. "
              "Une erreur d'ajustement faible ne garantit donc pas que les cotations soient peu bruitées.", ""]
    # qualité
    lines += ["## Qualité vs `be_zc` (échantillon commun : jours où `be_ns`, `be_ns_ecb`, `be_zc`, `be_zc_ecb` existent)", "",
              "Corrélation des Δ. Contrôles : `be_ns_ecb` (même courbe réelle, nominal BCE) et `be_zc_ecb` "
              "(méthode L1, nominal BCE). Référence L1 : corr(Δ`be_zc`, Δ`be_zc_ecb`).", "",
              "| Tenor | Fenêtre | Fréq. | n Δ | corr(Δbe_ns, Δbe_ns_ecb) | corr(Δbe_ns, Δbe_zc_ecb) | réf. corr(Δbe_zc, Δbe_zc_ecb) |",
              "|---|---|---|---|---|---|---|"]
    stats = {}
    for T, start in L1_TENORS.items():
        q = ns_quality(be, T, start)
        stats[T] = q
        for label, lab in (("all", f"{start} →"), ("post2023", f"{POST_2023} →")):
            for k, fr in (("d", "jour"), ("2d", "2 jours"), ("w", "hebdo")):
                kk = f"{label}_{k}"
                if f"n_{kk}" not in q:
                    continue
                lines.append(f"| {T}y | {lab} | {fr} | {q[f'n_{kk}']} | {q[f'ns_vs_nsecb_{kk}']:.3f} | "
                             f"{q[f'ns_vs_zcecb_{kk}']:.3f} | {q[f'zc_vs_zcecb_{kk}']:.3f} |")
    lines += ["", "| Tenor | Jours communs | % jours cible avec `be_ns` | σ Δbe_ns (bp) | σ Δbe_zc (bp) | sauts > 25 bp ns / zc | "
              "écart moyen be_ns − be_zc (bp) | σ écart (bp) | corr niveaux |", "|---|---|---|---|---|---|---|---|---|"]
    for T, start in L1_TENORS.items():
        q = stats[T]
        g = be[(be["tenor"] == f"{T}y") & (be["date"] >= start)]
        jumps = f"{q['jumps_ns']} / {q['jumps_zc']}" if q["n_all_d"] else "indisponible"
        lines.append(f"| {T}y | {q['days_common']} | {g['be_ns'].notna().mean():.1%} | {q['sd_ns']:.2f} | {q['sd_zc']:.2f} | "
                     f"{jumps} | {q['gap_mean_bp']:+.1f} | {q['gap_sd_bp']:.1f} | {q['level_corr']:.3f} |")
    lines += ["", "Bruit de mesure et autocorrélation des Δ journaliers. Une erreur de mesure indépendante dans les niveaux "
              "peut rendre les variations successives négativement corrélées. L'autocorrélation seule ne permet pas "
              "de quantifier ce bruit.", "",
              "| Tenor | Fenêtre | AC1 Δbe_ns | AC1 Δbe_zc | corr(Δbe_ns, Δbe_zc) |", "|---|---|---|---|---|"]
    for T, start in L1_TENORS.items():
        q = stats[T]
        for label, lab in (("all", f"{start} →"), ("post2023", f"{POST_2023} →")):
            lines.append(f"| {T}y | {lab} | {q[f'ac1_ns_{label}']:.3f} | {q[f'ac1_zc_{label}']:.3f} | {q[f'ns_vs_zc_{label}_d']:.3f} |")
    tm, pairs = _timing_diagnostic(_load_raw())
    timing_complete = all(v is not None and all(np.isfinite(x) for x in v.values()) for v in tm.values())
    lines += ["", "## Synchronisation des courbes", "",
              "Corrélation des Δ journaliers depuis mars 2021, sur les dates de cotation communes aux deux séries "
              "de chaque ligne. On compare la variation de la première série à celle de la seconde à la séance "
              "suivante (k = −1), le même jour (k = 0) ou à la séance précédente (k = +1). "
              "Le rendement réel est celui publié par la Bundesbank (`REN`).", "",
              "| Série | k = −1 | k = 0 | k = +1 |", "|---|---|---|---|"]
    for name, v in tm.items():
        if v is None:
            lines.append(f"| {name} | absent : aucun rendement `REN` dans l'historique | | |")
            continue
        lines.append(f"| {name} | {v[-1]:.3f} | {v[0]:.3f} | {v[1]:.3f} |")
    lines += ["", "Test d'équivalence à 5 % face au nominal BBK (±0,10). Bootstrap par blocs de 10 jours, 2 000 tirages.",
              f"Minimum de {_MIN_LAG_PAIRS} paires valides par titre et décalage. Les bornes sont comparées avant arrondi.", "",
              "| Bund€i | k | IC à 90 % | Verdict |", "|---|---|---|---|"]
    lag_verdicts = []
    for (year, k), xy in pairs.items():
        interval = _lag_interval(*xy) if xy is not None else None
        verdict = _lag_verdict(interval)
        lag_verdicts.append(verdict)
        bounds = f"[{interval[0]:.3f}, {interval[1]:.3f}]" if interval else "indisponible"
        lines.append(f"| {year} | {k:+d} | {bounds} | {verdict} |")
    if lag_verdicts.count(_EQUIVALENT) == 4:
        lines += ["", f"Ensemble des quatre décalages : {_EQUIVALENT}."]
    if timing_complete:
        lines += ["", "La Bundesbank et la BCE pourraient relever leurs cotations à des heures différentes. "
                  "Ces corrélations ne suffisent pas à vérifier cette hypothèse, à établir l'ordre des relevés "
                  "ou à distinguer un effet d'horaire du bruit de mesure.", ""]
    else:
        lines += ["", "Certaines corrélations décalées sont indisponibles.", ""]
    # variantes (pondération alternative, λ)
    lines += ["", "## Variantes testées (même échantillon de jours, critère sur le jour, contrôle `be_ns_ecb`)", "",
              "| Variante | 10y jour (tout / après 2023-04) | réf. be_zc | 10y hebdo | 5y jour (tout / après 2023-04) | réf. be_zc | "
              "σ Δ 10y (bp) | écart 10y (bp) |", "|---|---|---|---|---|---|---|---|"]
    raw = _load_raw()
    days = _ns_day_inputs(raw)
    bbk = raw["bbk_sv"].set_index("date")[SV_COLS]
    ecb = raw["ecb_sv"].set_index("date")[SV_COLS]
    dates = pd.DatetimeIndex(sorted(be["date"].unique()))
    base = be.drop(columns=NS_COLS)
    lam = prefit_lambda(days)["lam"]
    lam2 = prefit_lambda2(days, lam)
    variants = [("retenue : 1/duration, λ du passé, NSS si gain", "inv_dur", lam, lam2),
                ("poids égaux en prix, λ du passé, NSS si gain", "equal", lam, lam2),
                ("1/duration, λ du passé, NS seul", "inv_dur", lam, None),
                ("1/duration, λ = 1, NS seul", "inv_dur", 1.0, None),
                ("1/duration, λ = 5, NS seul", "inv_dur", 5.0, None)]
    runs = [(name, base.merge(ns_breakeven(ns_curves(days, lm, l2, w), bbk, ecb, dates), on=["date", "tenor"]))
            for name, w, lm, l2 in variants]
    common = np.logical_and.reduce([v["be_ns"].notna() for _, v in runs])  # λ constant existe avant le premier λ calé
    windows = {"all": "sur toute la période", "post2023": f"depuis le {POST_2023}"}
    differences = {(T, window): [] for T in L1_TENORS for window in windows}
    for name, v in runs:
        v["be_ns"] = v["be_ns"].where(common)
        q10, q5 = ns_quality(v, 10, L1_TENORS[10]), ns_quality(v, 5, L1_TENORS[5])
        for T, q in ((10, q10), (5, q5)):
            for window in windows:
                diff = q[f"ns_vs_nsecb_{window}_d"] - q[f"zc_vs_zcecb_{window}_d"]
                if np.isfinite(diff):
                    differences[T, window].append(diff)
        lines.append(f"| {name} | {q10['ns_vs_nsecb_all_d']:.3f} / {q10['ns_vs_nsecb_post2023_d']:.3f} | "
                     f"{q10['zc_vs_zcecb_all_d']:.3f} / {q10['zc_vs_zcecb_post2023_d']:.3f} | {q10['ns_vs_nsecb_all_w']:.3f} | "
                     f"{q5['ns_vs_nsecb_all_d']:.3f} / {q5['ns_vs_nsecb_post2023_d']:.3f} | "
                     f"{q5['zc_vs_zcecb_all_d']:.3f} / {q5['zc_vs_zcecb_post2023_d']:.3f} | {q10['sd_ns']:.2f} | {q10['gap_mean_bp']:+.1f} |")
    lines += ["", f"Jours communs à toutes les variantes : {q10['days_common']} en 10y, {q5['days_common']} en 5y "
              "(un jour sans `be_ns` dans une variante est retiré de toutes).", "",
              "Écarts de corrélation journalière des variantes par rapport à `be_zc` (variante − référence)", ""]
    for (T, window), diffs in differences.items():
        span = f"de {min(diffs):+z.3f} à {max(diffs):+z.3f}" if diffs else "indisponible"
        lines.append(f"- {T}y {windows[window]} {span} ({len(diffs)}/{len(runs)} variantes).")
    # sauts
    lines += ["", "## Sauts journaliers de `be_ns` > 25 bp", ""]
    for T, start in L1_TENORS.items():
        g = be[(be["tenor"] == f"{T}y") & (be["date"] >= start)].set_index("date").sort_index()
        dv = g["be_ns"].diff().dropna() * 100
        if dv.empty:
            lines.append(f"- {T}y : indisponible")
            continue
        j = dv[dv.abs() > 25]
        lines.append(f"- {T}y : {len(j)} saut(s)" + ("" if j.empty else " — " + ", ".join(
            f"{d.date()} ({x:+.0f} bp)" for d, x in j.items())))
    # critère L8
    lines += ["", "## Critère L8", "",
              "Avant arrondi, la corrélation journalière de `be_ns` avec son contrôle doit dépasser celle de `be_zc` "
              "avec le sien sur les deux périodes. L'écart moyen de niveau doit être inférieur à 10 bp en valeur absolue.", ""]
    verdicts = {}
    for T, q in stats.items():
        checks = []
        details = []
        for window, label in windows.items():
            ns, zc = q[f"ns_vs_nsecb_{window}_d"], q[f"zc_vs_zcecb_{window}_d"]
            if np.isfinite(ns) and np.isfinite(zc):
                passed = ns > zc
                checks.append(passed)
                details.append(f"{label} {ns:.3f} vs {zc:.3f} ({'✓' if passed else '✗'})")
            else:
                details.append(f"{label} indisponible")
        gap = q["gap_mean_bp"]
        if np.isfinite(gap):
            passed = abs(gap) < 10
            checks.append(passed)
            details.append(f"écart de niveau {gap:+.1f} bp ({'✓' if passed else '✗'})")
        else:
            details.append("écart de niveau indisponible")
        if not all(checks):
            verdicts[T] = False
        else:
            verdicts[T] = True if len(checks) == len(windows) + 1 else None
        lines.append(f"- {T}y corr Δ jour " + ", ".join(details) + ".")
    lines += ["", "`be_ns` et `be_ns_ecb` partagent la même courbe réelle. Leurs variations peuvent donc être corrélées "
              "même si les courbes nominales divergent. La comparaison de `be_ns` avec `be_zc_ecb` change à la fois "
              "la méthode de calcul du taux réel et la courbe nominale.", "",
              "## Conclusion", ""]
    for T, verdict in verdicts.items():
        status = "non évaluable" if verdict is None else "atteint" if verdict else "non atteint"
        lines.append(f"- {T}y **Critère L8 {status}**")
    q = stats[10]
    findings = []
    if np.isfinite(q["ns_vs_zc_all_d"]) and np.isfinite(q["gap_mean_bp"]):
        findings.append(f"`be_ns` et `be_zc` ont une corrélation des Δ journaliers de {q['ns_vs_zc_all_d']:.3f} "
                        f"en 10y et un écart de niveau moyen de {q['gap_mean_bp']:+.1f} bp.")
    if np.isfinite(q["ac1_zc_all"]):
        findings.append(f"L'autocorrélation d'ordre 1 des Δ journaliers de `be_zc` en 10y vaut {q['ac1_zc_all']:.3f}.")
    if timing_complete:
        daily, two_days, weekly = (q[f"ns_vs_nsecb_all_{k}"] for k in ("d", "2d", "w"))
        if np.isfinite([daily, two_days, weekly]).all():
            findings.append(f"La corrélation des Δ de `be_ns` et `be_ns_ecb` en 10y vaut {daily:.3f} en journalier, "
                            f"{two_days:.3f} sur deux jours et {weekly:.3f} en hebdo. Un **décalage d'horaire** "
                            "entre les relevés reste une hypothèse.")
    if findings:
        lines += ["", {1: "Un constat", 2: "Deux constats", 3: "Trois constats"}[len(findings)], ""]
        lines.extend(f"{i}. {text}" for i, text in enumerate(findings, 1))
    if all(verdict is False for verdict in verdicts.values()):
        lines += ["", "Recommandation : garder `be_zc` comme cible principale et utiliser `be_ns` comme robustesse."]
    elif None in verdicts.values():
        lines += ["", "Pas de recommandation en raison de données manquantes pour au moins une maturité."]
    elif len(set(verdicts.values())) > 1:
        lines += ["", "Pas de recommandation commune car les deux maturités donnent des résultats différents."]
    if timing_complete:
        lines += ["", "La correction de Dimson et les Δ sur deux jours servent de contrôles de robustesse "
                  "dans les analyses journalières (stats L9)."]
    lines.append("")
    # figure
    try:
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
        g = be[(be["tenor"] == "10y") & (be["date"] >= L1_TENORS[10])].set_index("date").sort_index()
        fig, ax = plt.subplots(2, 1, figsize=(11, 7), sharex=True, gridspec_kw={"height_ratios": [3, 1]})
        ax[0].plot(g.index, g["be_zc"], lw=0.8, label="be_zc (interpolation 2 titres)")
        ax[0].plot(g.index, g["be_ns"], lw=0.8, label="be_ns (Nelson-Siegel réel)")
        ax[0].set_ylabel("point mort 10y DE (%)")
        ax[0].legend()
        ax[0].axvline(pd.Timestamp(POST_2023), color="grey", ls=":", lw=0.8)
        ax[1].plot(g.index, (g["be_ns"] - g["be_zc"]) * 100, lw=0.6, color="black")
        ax[1].axhline(0, color="grey", lw=0.5)
        ax[1].set_ylabel("ns − zc (bp)")
        fig.tight_layout()
        fig.savefig(REPORT_DIR / "ns_10y.png", dpi=120)
        plt.close(fig)
        lines += ["![be_zc vs be_ns 10y](ns_10y.png)", "",
                  "L'écart entre `be_ns` et `be_zc` peut varier quand un titre entre dans l'ajustement ou en sort.", ""]
    except ImportError:
        lines += ["(matplotlib indisponible : pas de figure)", ""]
    NS_MD.write_text("\n".join(lines) + "\n")
    print("\n".join(lines))
    (REPORT_DIR / "ns_quality.json").write_text(json.dumps(stats, indent=2))
    return 0


def main(argv: list[str]) -> int:
    cmds = {"probe": cmd_probe, "fetch": cmd_fetch, "build": cmd_build, "diagnose": cmd_diagnose,
            "diagnose-ns": cmd_diagnose_ns, "diagnose-lag": cmd_diagnose_lag}
    if not argv or argv[0] not in cmds or (len(argv) > 1 and argv[1:] != ["--refresh"]) \
            or (len(argv) > 1 and argv[0] != "fetch"):
        print(f"usage: python -m src.breakeven {{{'|'.join(cmds)}}} [--refresh pour fetch]", file=sys.stderr)
        return 2
    try:
        if argv[0] == "fetch":
            return cmd_fetch(refresh="--refresh" in argv)
        return cmds[argv[0]]()
    except requests.RequestException as e:
        print(f"erreur réseau : {type(e).__name__}", file=sys.stderr)
        return 1
    except RuntimeError as e:
        print(f"erreur : {e}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
