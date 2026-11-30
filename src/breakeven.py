"""Point mort d'inflation euro reconstruit à partir de sources publiques (spec L0/L1).

Sous-commandes :
    uv run python -m src.breakeven probe     # inventaire des sources -> .team/reports/breakeven/probe.json

Le probe interroge chaque source candidate (courbes nominales ZC, titres indexés €,
fixings HICPxT) et note pour chacune : statut ok/ko, URL, 1re et dernière date,
fréquence, titres couverts. Il calcule aussi, pour les indexés trouvés, la part des
jours ouvrés où au moins deux titres encadrent chaque maturité (critère L0).

Aucune clé d'API n'est nécessaire pour ces sources. Les sources protégées (Cloudflare,
CGU) ne sont pas contournées : elles sont notées ko avec la raison.
"""

from __future__ import annotations

import io
import json
import re
import sys
from datetime import date, datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd
import requests

ROOT = Path(__file__).resolve().parents[1]
REPORT_DIR = ROOT / ".team" / "reports" / "breakeven"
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

# Fiche des Bund€i (Finanzagentur) : coupon réel annuel, échéance 15 avril, base HICPxT.
# Les coupons sont vérifiés à chaque build : rendement ISMA recalculé depuis le prix clean
# BBSSY (KCP) vs rendement publié (REN).
BONDS = {
    "DE0001030542": {"coupon": 0.10, "maturity": "2023-04-15"},
    "DE0001030567": {"coupon": 0.10, "maturity": "2026-04-15"},
    "DE0001030559": {"coupon": 0.50, "maturity": "2030-04-15"},
    "DE0001030583": {"coupon": 0.10, "maturity": "2033-04-15"},
    "DE0001030575": {"coupon": 0.10, "maturity": "2046-04-15"},
}
L1_TENORS = {10: "2015-01-02", 5: "2018-04-16"}  # tenor -> début de la cible (décision orchestrator)
OUT_START = "2012-03-22"                           # 1re cotation BBSSY
SV_COLS = ["B0", "B1", "B2", "B3", "T1", "T2"]
T2_SWITCH = pd.Timestamp("2014-10-06")             # Bunds : règlement T+3 avant, T+2 après (CSDR)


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
    cols = {}
    for k, c in names.items():
        df = _ecb_csv(ECB_YC.format(key=f"B.U2.EUR.4F.G_N_A.SV_C_YM.{k}"))
        cols[c] = df.set_index(pd.to_datetime(df["TIME_PERIOD"]))["OBS_VALUE"].astype(float)
    return pd.DataFrame(cols).dropna().rename_axis("date").reset_index()


def cmd_fetch(refresh: bool = False) -> int:
    _cache("linkers", refresh, _fetch_linkers)
    _cache("hicpxt", refresh, _fetch_hicpxt)
    _cache("bbk_sv", refresh, _fetch_bbk_sv)
    _cache("ecb_sv", refresh, _fetch_ecb_sv)
    return 0


# ---------------------------------------------------------------- maths obligataires
def svensson(p: np.ndarray, m: np.ndarray) -> np.ndarray:
    """Taux zéro-coupon continu (%) de Svensson ; p = (B0,B1,B2,B3,T1,T2), m en années."""
    b0, b1, b2, b3, t1, t2 = p
    m = np.maximum(np.asarray(m, dtype=float), 1e-6)
    a, b = m / t1, m / t2
    fa, fb = (1 - np.exp(-a)) / a, (1 - np.exp(-b)) / b
    return b0 + b1 * fa + b2 * (fa - np.exp(-a)) + b3 * (fb - np.exp(-b))


def _settle(d: pd.Timestamp) -> pd.Timestamp:
    return d + pd.offsets.BDay(3 if d < T2_SWITCH else 2)


def _schedule(settle: pd.Timestamp, maturity: pd.Timestamp) -> tuple[list[pd.Timestamp], pd.Timestamp]:
    """Dates de coupon annuelles (15 avril) strictement après le règlement, et coupon précédent."""
    dates = [maturity]
    while dates[0] - pd.DateOffset(years=1) > settle:
        dates.insert(0, dates[0] - pd.DateOffset(years=1))
    return dates, dates[0] - pd.DateOffset(years=1)


def _bond_cf(isin: str, settle: pd.Timestamp):
    """(temps en années act/365.25, flux réels, coupon couru, fraction ISMA jusqu'au 1er coupon)."""
    b = BONDS[isin]
    mat = pd.Timestamp(b["maturity"])
    dates, prev = _schedule(settle, mat)
    c = b["coupon"]
    cf = np.full(len(dates), c)
    cf[-1] += 100.0
    t = np.array([(d - settle).days / 365.25 for d in dates])
    period = (dates[0] - prev).days
    accrued = c * (settle - prev).days / period
    frac = (dates[0] - settle).days / period
    return t, cf, accrued, frac


def isma_yield(isin: str, settle: pd.Timestamp, clean: float) -> float:
    from scipy.optimize import brentq
    t, cf, ai, frac = _bond_cf(isin, settle)
    expo = frac + np.arange(len(cf))
    f = lambda y: (cf / (1 + y) ** expo).sum() - (clean + ai)  # noqa: E731
    return 100 * brentq(f, -0.5, 0.5)


def spread_to_nominal(isin: str, settle: pd.Timestamp, clean: float, sv: np.ndarray, trade: pd.Timestamp) -> float:
    """Point mort continu b (%) tel que prix réel sale = Σ CF_k exp(-(z_n(t_k) - b) t_k).

    z_n = courbe nominale ZC continue (Svensson) lue à la date de négociation, maturités
    mesurées depuis la négociation (décalage de 2-3 jours de règlement négligeable).
    Hypothèse : point mort plat sur la vie du titre (un seul paramètre par titre).
    """
    from scipy.optimize import brentq
    t, cf, ai, _ = _bond_cf(isin, settle)
    t_tr = t + (settle - trade).days / 365.25
    zn = svensson(sv, t_tr) / 100
    f = lambda b: (cf * np.exp(-(zn - b) * t)).sum() - (clean + ai)  # noqa: E731
    return 100 * brentq(f, -0.2, 0.3)


# ---------------------------------------------------------------- lag d'indexation et saisonnalité
def _ref_index(d: pd.Timestamp, hicp: pd.Series) -> float:
    """Indice de référence quotidien Bund€i : interpolation linéaire de HICPxT(M-3) et (M-2)."""
    m0 = (d - pd.DateOffset(months=3)).to_period("M").to_timestamp()
    m1 = (d - pd.DateOffset(months=2)).to_period("M").to_timestamp()
    w = (d.day - 1) / d.days_in_month
    return (1 - w) * hicp[m0] + w * hicp[m1]


def last_known_month(trade: pd.Timestamp) -> pd.Timestamp:
    """Dernier mois HICPxT publié à la clôture de `trade` (règle prudente).

    L'HICP final du mois m sort vers le 17-23 de m+1 (janvier : fin février). Règle retenue :
    le mois m est réputé connu à partir du 1er jour de m+2. Jamais de look-ahead,
    au prix d'un mois de retard sur ~la moitié des jours.
    """
    return (trade.to_period("M") - 2).to_timestamp()


def seasonal_logs(hicp: pd.Series, last: pd.Timestamp, years: int = 5) -> pd.Series:
    """ln S(mois calendaire 1..12), estimé sur les `years` dernières années connues à `last`.

    Moyenne par mois calendaire des Δln m/m, centrée (somme nulle), cumulée puis centrée.
    """
    h = hicp[:last]
    dl = np.log(h).diff().dropna()
    dl = dl[dl.index > last - pd.DateOffset(years=years)]
    m = dl.groupby(dl.index.month).mean()
    m = m - m.mean()
    s = m.reindex(range(1, 13)).cumsum()
    return s - s.mean()


def _lns_ref(d: pd.Timestamp, lns: pd.Series) -> float:
    """ln S de l'indice de référence à la date d (même interpolation que _ref_index)."""
    m0 = (d - pd.DateOffset(months=3)).month
    m1 = (d - pd.DateOffset(months=2)).month
    w = (d.day - 1) / d.days_in_month
    return (1 - w) * lns[m0] + w * lns[m1]


def adjust(b_raw: float, settle: pd.Timestamp, maturity: pd.Timestamp, trade: pd.Timestamp,
           hicp: pd.Series, lns: pd.Series) -> tuple[float, float, float]:
    """Retourne (b_sa, b_lag_sa, delta_years).

    b_sa (cible principale) : fenêtre Ref(s) -> Ref(T), corrigée de la saisonnalité aux deux
    bouts avec les facteurs interpolés quotidiennement comme l'indice de référence :
    b_sa = b_raw - (ln S_ref(T) - ln S_ref(s)) / τ. Varie continûment d'un jour à l'autre.

    b_raw (continu, %/an) mesure ln Ref(T)/Ref(s) / τ. La partie [Ref(s), I(L)] est déjà
    connue (L = dernier HICPxT publié). I(L) se situe, en temps de référence, au 1er jour
    de L+3 : Δ = (L+3 - s) années. b_lag = (τ·b_raw - ln(I(L)/Ref(s))) / (τ - Δ).
    Saisonnalité : b_lag_sa = b_lag - (ln S_ref(T) - ln S(L)) / (τ - Δ).
    """
    tau = (maturity - settle).days / 365.25
    L = last_known_month(trade)
    pos_L = L + pd.DateOffset(months=3)
    delta = (pos_L - settle).days / 365.25
    known = np.log(hicp[L] / _ref_index(settle, hicp))
    rem = tau - delta
    b_lag = (tau * b_raw / 100 - known) / rem * 100
    b_lag_sa = b_lag - (_lns_ref(maturity, lns) - lns[L.month]) / rem * 100
    b_sa = b_raw - (_lns_ref(maturity, lns) - _lns_ref(settle, lns)) / tau * 100
    return b_sa, b_lag_sa, delta


# ---------------------------------------------------------------- build
def _load_raw() -> dict[str, pd.DataFrame]:
    missing = [str(p.relative_to(ROOT)) for p in RAW_FILES.values() if not p.exists()]
    if missing:
        raise SystemExit(f"fichiers bruts manquants (lancer `fetch`) : {missing}")
    return {k: pd.read_parquet(p) for k, p in RAW_FILES.items()}


PRICE_TOL = 0.05    # points de prix : |ISMA(KCP) - REN| x durée résiduelle
YIELD_TOL_BP = 2.0  # et écart de rendement > 2 bp => cotation incohérente (exclue)


def quote_consistency(linkers: pd.DataFrame) -> pd.DataFrame:
    """Compare le rendement ISMA recalculé depuis le prix clean (KCP) au rendement publié (REN).

    Valide les coupons de BONDS et repère les jours où prix et rendement Bundesbank se
    contredisent (ex. 2022-06-16 : ~10 bp sur tous les titres ; 2023-09-13 : -128 bp sur le 2026).
    Écart converti en points de prix (× durée résiduelle) pour ne pas pénaliser les titres
    proches de l'échéance, dont le rendement est très sensible à l'arrondi du prix.
    """
    w = linkers.pivot_table(index=["date", "isin"], columns="item", values="value").reset_index().dropna()
    rows = []
    for r in w.itertuples(index=False):
        mat = pd.Timestamp(BONDS[r.isin]["maturity"])
        s = _settle(r.date)
        if s >= mat:
            continue
        err = isma_yield(r.isin, s, r.KCP) - r.REN
        resid = (mat - r.date).days / 365.25
        rows.append({"date": r.date, "isin": r.isin, "err_bp": err * 100, "price_err": abs(err) * resid})
    out = pd.DataFrame(rows)
    # REN publié à 0,01 % avant 2024 (arrondi jusqu'à 0,5 bp) : il faut les deux conditions.
    out["ok"] = ~((out["err_bp"].abs() > YIELD_TOL_BP) & (out["price_err"] > PRICE_TOL))
    return out


def bond_level(raw: dict[str, pd.DataFrame]) -> pd.DataFrame:
    """Une ligne par (date, isin) : rendement réel, contrôle ISMA, points morts par titre."""
    lk = raw["linkers"].pivot_table(index=["date", "isin"], columns="item", values="value").reset_index()
    lk = lk.dropna(subset=["KCP"])
    qc = quote_consistency(raw["linkers"])
    bad = set(map(tuple, qc.loc[~qc["ok"], ["date", "isin"]].itertuples(index=False)))
    lk = lk[[(d, i) not in bad for d, i in zip(lk["date"], lk["isin"])]]
    hicp = raw["hicpxt"].set_index("month")["hicpxt"]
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
        if (mat - s).days < 180:  # < 6 mois : rendement réel instable, exclu
            continue
        b_raw = spread_to_nominal(isin, s, r.KCP, bbk.loc[d].to_numpy(), d)
        b_ecb = spread_to_nominal(isin, s, r.KCP, ecb.loc[d].to_numpy(), d) if d in ecb.index else np.nan
        L = last_known_month(d)
        if L not in lns_cache:
            lns_cache[L] = seasonal_logs(hicp, L)
        b_sa, b_lag, delta = adjust(b_raw, s, mat, d, hicp, lns_cache[L])
        b_ecb_sa = adjust(b_ecb, s, mat, d, hicp, lns_cache[L])[0] if np.isfinite(b_ecb) else np.nan
        rows.append({"date": d, "isin": isin, "resid_y": (mat - d).days / 365.25,
                     "ren": r.REN, "isma_check": isma_yield(isin, s, r.KCP),
                     "b_raw": b_raw, "b_lag": b_lag, "b_sa": b_sa, "b_ecb_sa": b_ecb_sa, "delta_y": delta})
    return pd.DataFrame(rows)


def canonical_pair(d: pd.Timestamp, T: float, life: dict[str, tuple[pd.Timestamp, pd.Timestamp]]) -> tuple[str, str] | None:
    """Paire encadrante attendue parmi les titres *en vie* (entre 1re et dernière cotation retenue).

    Si un des deux titres de la paire n'est pas coté ce jour-là, on ne bascule pas sur une
    paire plus large (artefact observé le 2023-09-13 : +91 bp sur le 5y) : la valeur est NaN.
    """
    alive = {i: (pd.Timestamp(BONDS[i]["maturity"]) - d).days / 365.25
             for i, (f, l) in life.items() if f <= d <= l}
    lo = [i for i, r in alive.items() if r < T]
    hi = [i for i, r in alive.items() if r > T]
    if not lo or not hi:
        return None
    return max(lo, key=alive.get), min(hi, key=alive.get)


def interpolate_tenors(bl: pd.DataFrame, dates: pd.DatetimeIndex) -> pd.DataFrame:
    """Interpolation linéaire en durée résiduelle entre les 2 titres encadrants ; NaN sinon."""
    out = []
    by_date = {d: g.set_index("isin") for d, g in bl.groupby("date")}
    life = {i: (g["date"].min(), g["date"].max()) for i, g in bl.groupby("isin")}
    for d in dates:
        g = by_date.get(d)
        n = 0 if g is None else len(g)
        for T, start in L1_TENORS.items():
            rec = {"date": d, "tenor": f"{T}y", "issuer": "DE", "n_bonds": n, "flag_interp": False,
                   "bracket_gap_y": np.nan, "be_zc": np.nan, "be_zc_raw": np.nan, "be_zc_lag": np.nan,
                   "be_zc_ecb": np.nan, "isin_lo": None, "isin_hi": None}
            pair = canonical_pair(d, T, life) if d >= pd.Timestamp(start) else None
            if g is not None and pair and pair[0] in g.index and pair[1] in g.index:
                a, b = g.loc[pair[0]].copy(), g.loc[pair[1]].copy()
                a["isin"], b["isin"] = pair
                w = (T - a["resid_y"]) / (b["resid_y"] - a["resid_y"])

                def ip(col):
                    return (1 - w) * a[col] + w * b[col]
                rec.update(flag_interp=True, bracket_gap_y=b["resid_y"] - a["resid_y"],
                           isin_lo=a["isin"], isin_hi=b["isin"],
                           be_zc=float(np.expm1(ip("b_sa") / 100) * 100),
                           be_zc_lag=float(np.expm1(ip("b_lag") / 100) * 100),
                           be_zc_raw=float(np.expm1(ip("b_raw") / 100) * 100),
                           be_zc_ecb=float(np.expm1(ip("b_ecb_sa") / 100) * 100))
            out.append(rec)
    return pd.DataFrame(out)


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
    PROCESSED.parent.mkdir(parents=True, exist_ok=True)
    be.to_parquet(PROCESSED, index=False)
    cov = be.groupby("tenor").apply(lambda g: g.loc[g["date"] >= pd.Timestamp(L1_TENORS[int(g.name[:-1])]),
                                                     "be_zc"].notna().mean(), include_groups=False)
    print(f"écrit {PROCESSED.relative_to(ROOT)} : {len(be)} lignes ; couverture depuis le début de cible :",
          cov.round(3).to_dict())
    return 0


# ---------------------------------------------------------------- diagnose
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
    DIAGNOSE_MD.write_text("\n".join(lines) + "\n")
    print("\n".join(lines))
    return 0


def main(argv: list[str]) -> int:
    cmds = {"probe": cmd_probe, "fetch": cmd_fetch, "build": cmd_build, "diagnose": cmd_diagnose}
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
