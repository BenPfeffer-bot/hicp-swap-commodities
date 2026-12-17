"""IPCH flash et définitif de DE, ES, FR et IT, lus aux sources officielles.

Usage
-----
    uv run python -m src.official_releases fetch [--month AAAA-MM]   # → data/processed/official_releases.csv
    uv run python -m src.official_releases compare                   # écarts ; lit aussi le cache de data_macro

Une ligne par pays et par source : taux annuel (%), stade, heure de publication UTC. Sans `--month`,
le mois est le plus récent connu des sources, ou celui du flash zone euro dont la date est arrivée
(`due_month`). Une valeur absente reste vide et `note` dit pourquoi.

Sources et documentation
------------------------
- Eurostat, page du flash zone euro, tableau par pays (trouvée par `flash_vintages.resolve_month`).
- Eurostat, API Statistics, `prc_hicp_minr` ; le drapeau « e » marque un flash :
  https://ec.europa.eu/eurostat/cache/metadata/en/prc_hicp_esms.htm (17.2).
- INSEE, BDM SDMX, idbank 011812232 : https://www.insee.fr/en/information/2868055
- INE, Tempus3, série IPCA8090 : https://www.ine.es/dyngs/DAB/index.htm?cid=1100
- Istat, SDMX (5 requêtes par minute au plus) :
  https://www.istat.it/en/classifications-and-tools/sdmx-web-services/
- Destatis : non couvert, l'API GENESIS-Online exige un compte :
  https://genesis.destatis.de/datenbank/online/docs/GENESIS-Webservices_Introduction.pdf (2.1.3)

Codes de sortie : 0 complet ; 1 source injoignable ou format inattendu ; 2 argument refusé ;
3 valeur absente pour le mois.
"""

from __future__ import annotations

import argparse
import csv
import io
import re
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

import pandas as pd
import requests

from src import data_macro as dm
from src import flash_vintages as fv
from src.schema import OFFICIAL_RELEASES, check_frame

OUT = Path(__file__).resolve().parents[1] / "data" / "processed" / "official_releases.csv"

COUNTRIES = {"de": "Germany", "es": "Spain", "fr": "France", "it": "Italy"}
SINCE = "2026-01"  # premier mois publié en ECOICOP v2, base 2025

EUROSTAT_URL = (dm.EUROSTAT_URL.format(ds="prc_hicp_minr") + "?" + "&".join(f"geo={c.upper()}" for c in COUNTRIES)
                + f"&coicop18=TOTAL&unit=RCH_A&sinceTimePeriod={SINCE}")
INSEE_ID = "011812232"
INSEE_URL = f"https://bdm.insee.fr/series/sdmx/data/SERIES_BDM/{INSEE_ID}?startPeriod={SINCE}&includeHistory=true"
INE_SERIES_URL = "https://servicios.ine.es/wstempus/js/ES/SERIE/IPCA8090?det=2&tip=M"
INE_DATA_URL = f"https://servicios.ine.es/wstempus/js/ES/DATOS_SERIE/IPCA8090?date={SINCE.replace('-', '')}01:&tip=AM"
ISTAT_FLOW = "168_761_DF_DCSP_IPCA1B2025_1"
ISTAT_URL = f"https://esploradati.istat.it/SDMXWS/rest/data/IT1,{ISTAT_FLOW},1.0/M.IT.87.7.00?startPeriod={SINCE}"
ISTAT_KEY = {"FREQ": "M", "REF_AREA": "IT", "DATA_TYPE": "87", "MEASURE": "7", "ECOICOP_2": "00"}

EUROSTAT_FLASH, EUROSTAT_API, DESTATIS = "Eurostat flash", "Eurostat API", "Destatis"
UNIT = "% a/a"
UNEXPECTED = "statut inattendu"
FLASH_MAX_SECONDS = 600  # attente due au quota ou aux 5xx ; le quota se rétablit en 3 min environ


# ---------------------------------------------------------------------------
# Lecture stricte
# ---------------------------------------------------------------------------
def expect(ok: bool, msg: str) -> None:
    if not ok:
        raise ValueError(msg)


def _num(x) -> float:
    if isinstance(x, str):
        expect(re.fullmatch(r"-?\d+(\.\d+)?", x) is not None, f"valeur non numérique : {x!r}")
    else:
        expect(isinstance(x, (int, float)) and not isinstance(x, bool), f"valeur non numérique : {x!r}")
    return float(x)


def _month(s: str) -> str:
    expect(re.fullmatch(r"\d{4}-(0[1-9]|1[0-2])", s) is not None, f"mois illisible : {s!r}")
    return s


def _stage(code: str, stages: dict[str, str]) -> str:
    """Stade, ou le statut inattendu tel quel : `pick` ne le refuse que pour le mois demandé."""
    return stages.get(code, f"{UNEXPECTED} : {code!r}")


def _utc(ts: pd.Timestamp) -> str:
    expect(ts.tzinfo is not None, f"heure sans fuseau : {ts}")
    return f"{ts.tz_convert('UTC'):%Y-%m-%dT%H:%M:%SZ}"


def _row(country: str, month: str, stage: str, value: float, published: str = "", note: str = "") -> dict:
    return {"country": country, "ref_period": month, "stage": stage, "value": value,
            "published_at_utc": published, "note": note}


def pick(rows: list[dict], country: str, month: str) -> dict | None:
    """Ligne du pays pour le mois ; None si la source ne l'a pas."""
    hits = [r for r in rows if (r["country"], r["ref_period"]) == (country, month)]
    expect(len(hits) < 2, f"{country} {month} en double : {[r['value'] for r in hits]}")
    if not hits:
        return None
    expect(not hits[0]["stage"].startswith(UNEXPECTED), f"{country} {month}, {hits[0]['stage']}")
    return hits[0]


def parse_eurostat_api(j: dict) -> list[dict]:
    dims = j["dimension"]
    expect(j["id"] == ["freq", "unit", "coicop18", "geo", "time"], f"dimensions inattendues : {j['id']}")
    for dim, code in (("freq", "M"), ("unit", "RCH_A"), ("coicop18", "TOTAL")):
        expect(list(dims[dim]["category"]["index"]) == [code], f"{dim} : {code} attendu")
    geos, times = dims["geo"]["category"]["index"], dims["time"]["category"]["index"]
    expect(set(geos) == {c.upper() for c in COUNTRIES}, f"geo inattendus : {list(geos)}")
    updated, last = _utc(pd.Timestamp(j["updated"])), max(times)
    rows = []
    for c in COUNTRIES:
        for t, k in times.items():
            i = str(geos[c.upper()] * len(times) + k)
            if j["value"].get(i) is None:
                continue
            stage = _stage(j.get("status", {}).get(i, ""), {"": "final", "e": "flash"})
            # `updated` date le dernier chargement du jeu : il ne vaut que pour le mois le plus récent
            rows.append(_row(c, _month(t), stage, _num(j["value"][i]), updated if t == last else "",
                             "heure du dernier chargement du jeu" if t == last
                             else "heure non donnée pour un mois antérieur"))
    return rows


def parse_flash_page(html: str, month: str) -> list[dict]:
    """Taux annuel du mois, colonne suffixée « e », pour chaque pays du tableau."""
    m = re.search(r"article:published_time' content='([^']+)'", html)
    expect(m is not None, "métadonnée article:published_time absente")
    published = _utc(pd.Timestamp(m.group(1)))
    lines = fv.html_lines(html)[1]
    title = "Inflation rates (%) measured by the HICP"
    expect(lines.count(title) == 1, f"tableau « {title} » introuvable")
    lines = lines[lines.index(title) + 1:]
    head = []
    for ln in lines[2:]:
        m = re.fullmatch(r"([A-Z][a-z]{2})[a-z]* (\d{2})", ln)  # Eurostat écrit « Sep 26 » ou « Sept 26 »
        if m is None:
            break
        head.append(f"{m.group(1)} {m.group(2)}")
    label = f"{pd.Timestamp(month):%b %y}"
    expect(lines[:2] == ["Annual rate", "Monthly rate"] and len(head) > 2 and head[-2:] == [label, label],
           f"colonnes inattendues pour {label} : {lines[:2] + head}")
    rows = []
    for c, name in COUNTRIES.items():
        expect(lines.count(name) == 1, f"pays introuvable : {name}")
        i = lines.index(name) + 1
        cells = lines[i:i + len(head)]
        expect(all(re.fullmatch(r"-?\d+\.\d ?[er]?|:", x) for x in cells), f"{c} : ligne inattendue {cells}")
        if cells[-2] == ":":
            continue
        expect(cells[-2].endswith("e"), f"{c} : {cells[-2]} n'est pas marqué comme estimation")
        rows.append(_row(c, month, "flash", _num(cells[-2][:-1].strip()), published))
    return rows


def parse_insee(xml: str) -> list[dict]:
    """Valeurs de la dernière version ; chacune porte l'heure de la version où elle est parue."""
    root = ET.fromstring(xml)
    versions = [d for d in root if d.tag.endswith("}DataSet")]
    expect(bool(versions), "aucun DataSet")
    rows: dict[str, dict] = {}
    for d in sorted(versions, key=lambda d: d.attrib["validFromDate"]):
        series = d.findall("Series")
        expect([s.attrib["IDBANK"] for s in series] == [INSEE_ID], f"série {INSEE_ID} attendue seule")
        s = series[0].attrib
        expect(s["FREQ"] == "M" and "Glissement annuel" in s["TITLE_FR"] and s["TITLE_FR"].endswith("00 - Ensemble"),
               f"série mensuelle « Glissement annuel… 00 - Ensemble » attendue : {s['TITLE_FR']}")
        # validFromDate est en heure de Paris, sans fuseau écrit (comparé à l'en-tête HTTP Date)
        published = _utc(pd.Timestamp(d.attrib["validFromDate"]).tz_localize("Europe/Paris"))
        obs = series[0].findall("Obs")
        months = [o.attrib["TIME_PERIOD"] for o in obs]
        expect(len(set(months)) == len(months), f"mois en double dans la version du {published}")
        previous, rows = rows, {}  # chaque version est complète : un mois qui n'y est plus est retiré
        for o in obs:
            status = o.attrib["OBS_STATUS"]
            if status == "O":  # valeur manquante
                continue
            month, value = _month(o.attrib["TIME_PERIOD"]), _num(o.attrib["OBS_VALUE"])
            stage = _stage(o.attrib["OBS_QUAL"], {"DEF": "final", "P": "flash"}) if status == "A" else _stage(status, {})
            old = previous.get(month)
            same = old is not None and (old["value"], old["stage"]) == (value, stage)
            rows[month] = old if same else _row("fr", month, stage, value, published)
    return list(rows.values())


def parse_ine(series: dict, data: dict) -> list[dict]:
    expect(series["COD"] == data["COD"] == "IPCA8090", f"série inattendue : {series['COD']}, {data['COD']}")
    expect(data["T3_Unidad"] == "Tasas", f"unité inattendue : {data['T3_Unidad']}")
    names = [m["Nombre"] for m in data["MetaData"]]
    expect(names == ["Total Nacional", "Índice general", "Variación anual"],
           f"« Total Nacional, Índice general, Variación anual » attendu : {names}")
    pub = series["Publicacion"]["PubFechaAct"]
    last = f"{pub['Anyo']}-{pub['FK_Periodo']:02d}"
    published = _utc(pd.Timestamp(pub["Fecha"], unit="ms", tz="UTC"))
    rows = []
    for o in data["Data"]:
        if o["Valor"] is None:
            continue
        expect(re.fullmatch(r"M\d{2}", o["T3_Periodo"]) is not None, f"période inattendue : {o['T3_Periodo']}")
        month = _month(f"{o['Anyo']}-{o['T3_Periodo'][1:]}")
        stage = _stage(o["T3_TipoDato"], {"Definitivo": "final", "Provisional": "flash"})
        if month == last and stage != "flash" and "avance" in pub["Nombre"].lower():
            stage = f"{UNEXPECTED} : {o['T3_TipoDato']!r} pour la publication « {pub['Nombre']} »"
        rows.append(_row("es", month, stage, _num(o["Valor"]), published if month == last else "",
                         "" if month == last else "heure non donnée pour un mois antérieur"))
    return rows


def parse_istat(text: str) -> list[dict]:
    """Istat ne marque pas le définitif : sans drapeau, le stade reste « unspecified »."""
    rows = []
    for o in csv.DictReader(io.StringIO(text)):
        for col, code in ISTAT_KEY.items():
            expect(o[col] == code, f"{col} : {code} attendu, {o[col]!r} reçu")
        if o["OBS_VALUE"] == "":
            continue
        stage = _stage(o["OBS_STATUS"], {"": "unspecified", "p": "flash"})
        rows.append(_row("it", _month(o["TIME_PERIOD"]), stage, _num(o["OBS_VALUE"]), "",
                         "heure non donnée par la source"
                         + (" ; flash ou définitif non précisé" if stage == "unspecified" else "")))
    expect(bool(rows), "aucune observation")
    return rows


# ---------------------------------------------------------------------------
# Réseau
# ---------------------------------------------------------------------------
def _get(url: str, **headers) -> requests.Response:
    resp = requests.get(url, headers=headers, timeout=dm.TIMEOUT)
    if resp.status_code != 200:
        raise RuntimeError(f"HTTP {resp.status_code} sur {url}")
    return resp


def _today() -> pd.Timestamp:
    """Date du jour à Bruxelles, sans heure, comme les dates de règle de `data_macro`."""
    return pd.Timestamp(pd.Timestamp.now(tz="Europe/Brussels").date())


class _Live(fv.Fetcher):
    """Comme `Fetcher`, avec une attente bornée et sans cache : une page demandée avant sa parution
    n'y reste pas comme « introuvable »."""

    html: str | None = None

    def _wait_seconds(self, headers) -> float:
        w = super()._wait_seconds(headers)
        if self.clock() + w - self.started > FLASH_MAX_SECONDS:
            raise fv.FetchBlocked(f"pages du flash indisponibles (quota ou HTTP 5xx) : encore {w:.0f} s à attendre, "
                                  f"plafond {FLASH_MAX_SECONDS} s")
        return w

    def get(self, d: pd.Timestamp, suffix: str = "ap") -> str | None:
        if d > _today():
            return None
        resp = self.request(fv.url_for(d, suffix))
        if resp.status_code != 200:
            return None
        if fv.is_cloudflare(resp.text):
            raise fv.FetchBlocked(f"page anti-bot sur {resp.url}")
        self.html = resp.text
        return self.html


def flash_page(month: str) -> str | None:
    """HTML du communiqué flash zone euro du mois ; None s'il n'est pas paru."""
    ref, live = pd.Timestamp(month), _Live(network=True)
    return live.html if fv.resolve_month(ref, dm.rule_flash_ea(ref), live) else None


SOURCES = {
    EUROSTAT_API: (tuple(COUNTRIES), lambda: parse_eurostat_api(_get(EUROSTAT_URL).json())),
    "INSEE": (("fr",), lambda: parse_insee(_get(INSEE_URL).text)),
    "INE": (("es",), lambda: parse_ine(_get(INE_SERIES_URL).json(), _get(INE_DATA_URL).json())),
    "Istat": (("it",), lambda: parse_istat(_get(ISTAT_URL, Accept="application/vnd.sdmx.data+csv;version=1.0.0").text)),
}


# ---------------------------------------------------------------------------
# Commandes
# ---------------------------------------------------------------------------
def due_month(today: pd.Timestamp) -> str:
    """Dernier mois dont le flash zone euro a pu paraître : la règle peut retarder d'un jour ouvré."""
    months = pd.period_range(end=today, periods=3, freq="M")
    return max(str(m) for m in months if dm.rule_flash_ea(m.to_timestamp()) - dm.BDAY <= today)


def fetch(month: str | None = None) -> int:
    OUT.unlink(missing_ok=True)  # un échec ne laisse pas l'extraction précédente à `compare`
    failed: dict[str, str] = {}

    def attempt(what: str, read):
        try:
            return read()
        except Exception as exc:  # noqa: BLE001 — on agrège puis exit != 0
            failed[what] = f"{type(exc).__name__}: {exc}"
            return None

    found = {s: attempt(s, read) or [] for s, (_, read) in SOURCES.items()}
    month = month or max([due_month(_today())] + [r["ref_period"] for rows in found.values() for r in rows])

    def flash() -> list[dict]:
        html = flash_page(month)
        expect(html is not None or month not in {r["ref_period"] for r in found[EUROSTAT_API]},
               f"communiqué flash de {month} introuvable alors que l'API contient ce mois")
        return parse_flash_page(html, month) if html else []

    found[EUROSTAT_FLASH] = attempt(EUROSTAT_FLASH, flash) or []
    due = f"{dm.rule_flash_ea(pd.Timestamp(month)):%Y-%m-%d}"
    covers = {EUROSTAT_FLASH: tuple(COUNTRIES)} | {s: countries for s, (countries, _) in SOURCES.items()}
    out, absent = [], []
    for source, countries in covers.items():
        for c in countries:
            what = source if source in failed else f"{source} {c}"
            hit = attempt(what, lambda: pick(found[source], c, month))
            if hit is None:
                absent.append(f"{source} {c}")
                why = (f"échec : {failed[what]}" if what in failed
                       else f"absent : communiqué introuvable, attendu vers le {due}"
                       if source == EUROSTAT_FLASH and not found[source]
                       else "absent : mois non publié par la source")
                hit = _row(c, month, "", float("nan"), note=why)
            out.append(hit | {"source": source, "unit": UNIT})
    out.append(_row("de", month, "", float("nan"), note="non couvert : l'API GENESIS-Online exige un compte")
               | {"source": DESTATIS, "unit": UNIT})
    df = pd.DataFrame(out)[list(OFFICIAL_RELEASES.columns)].sort_values(["country", "source"])
    check_frame(df, OFFICIAL_RELEASES)
    OUT.parent.mkdir(parents=True, exist_ok=True)
    df.to_csv(OUT, index=False)
    print(dm.md_table(df.astype(object).where(df.notna(), "").set_index("country")))
    print(f"lu à {_utc(pd.Timestamp.now(tz='UTC'))} → {OUT.name}")  # hors du fichier, qui reste identique
    for s, e in failed.items():
        print(f"ÉCHEC {s}: {e}")
    if absent:
        print(f"INCOMPLET {month} : {', '.join(absent)}")
    return 1 if failed else 3 if absent else 0


def _pipeline_value(country: str, month: str) -> float:
    s = dm.load_raw(f"hicp_{country}").set_index("ref_period")["value"]
    return s.get(pd.Timestamp(month), float("nan"))


def compare() -> int:
    """Écarts au flash, écarts du cache `data_macro` aux sources, et présence du mois dans le CPI US."""
    df = pd.read_csv(OUT, keep_default_na=False, na_values={"value": [""]})
    month = df["ref_period"].iloc[0]
    rows, absent = [], False
    for c, g in df.groupby("country"):
        v = g.set_index("source")["value"]
        stage = g.set_index("source")["stage"]
        v["pipeline"] = _pipeline_value(c, month)
        missing = [s for s in v.index[v.isna()] if s != DESTATIS]
        absent |= bool(missing)
        others = [s for s in v.index if s not in (EUROSTAT_FLASH, DESTATIS, "pipeline")]
        pairs = ([(s, EUROSTAT_FLASH) for s in others] + [(s, EUROSTAT_API) for s in others if s != EUROSTAT_API]
                 + [("pipeline", s) for s in others])
        diffs = {f"{a} - {b}": round(v[a] - v[b], 2) for a, b in pairs}
        gaps = [f"{pair} = {d:+.1f}" for pair, d in diffs.items() if abs(d) > 0]
        if unknown := [pair for pair, d in diffs.items() if pd.isna(d)]:
            gaps.append(f"non comparable : {', '.join(unknown)}")
        rows.append({"country": c, "mois": month,
                     "valeurs": ", ".join(f"{s} {x} ({stage[s]})" if s in stage else f"{s} {x}"
                                          for s, x in v.dropna().items()),
                     "écarts": "; ".join(gaps) or "aucun",
                     "absent": ", ".join(missing)})
    print(dm.md_table(pd.DataFrame(rows).set_index("country")))
    us = dm.alfred_mom_first_release(dm.load_raw("alfred_cpiaucsl"))
    us = us[us["ref_period"] == pd.Timestamp(month)]
    if us.empty:
        absent = True
        print(f"us : alfred_cpiaucsl ne contient pas {month}")
    for r in us.itertuples():
        print(f"us {month} : CPI {r.actual:+.2f} % m/m CVS, première publication, publié le {r.release_date:%Y-%m-%d} "
              "(heure non donnée), source ALFRED CPIAUCSL")
    return 3 if absent else 0


def main(argv: list[str]) -> int:
    p = argparse.ArgumentParser(prog="python -m src.official_releases")
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("fetch").add_argument("--month", type=_month, help="AAAA-MM ; par défaut le dernier mois connu ou attendu")
    sub.add_parser("compare")
    a = p.parse_args(argv)
    if a.cmd == "fetch" and a.month and a.month < SINCE:
        p.error(f"--month {a.month} refusé : les sources ne sont lues que depuis {SINCE}")
    try:
        return fetch(a.month) if a.cmd == "fetch" else compare()
    except FileNotFoundError as exc:
        sys.exit(str(exc))


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
