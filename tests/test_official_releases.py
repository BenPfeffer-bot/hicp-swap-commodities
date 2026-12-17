"""Extraction des chiffres officiels d'IPCH : réponses publiques enregistrées, aucun réseau.

Chaque source a son cas nominal et ses cas de format cassé, qui doivent lever au lieu de deviner.
"""

from __future__ import annotations

import json
from pathlib import Path

import pandas as pd
import pytest
import requests

from src import data_macro as dm
from src import official_releases as off

FIX = Path(__file__).parent / "fixtures" / "official_releases"
NOV = "2026-11"
REAL_FLASH_PAGE = off.flash_page


def text(name: str) -> str:
    return (FIX / name).read_text()


def js(name: str):
    return json.loads(text(name))


def at(rows: list[dict], month: str = NOV, country: str | None = None) -> dict:
    hit = [r for r in rows if r["ref_period"] == month and country in (None, r["country"])]
    assert len(hit) == 1
    return hit[0]


# --- Eurostat, API -------------------------------------------------------------------
def test_eurostat_api_values_stage_and_utc_time():
    rows = off.parse_eurostat_api(js("eurostat_api.json"))
    assert {c: at(rows, NOV, c)["value"] for c in off.COUNTRIES} == {"de": 2.7, "es": 4.1, "fr": 3.1, "it": 5.6}
    assert at(rows, NOV, "fr")["stage"] == "final"
    assert at(rows, NOV, "fr")["published_at_utc"] == "2026-12-17T10:00:00Z"
    # `updated` date le dernier chargement : il ne dit rien de la publication des mois antérieurs
    assert at(rows, "2026-10", "fr")["published_at_utc"] == ""


def test_eurostat_api_estimated_flag_is_flash():
    j = js("eurostat_api.json")
    j["status"] = {"10": "e"}  # DE 2026-11
    rows = off.parse_eurostat_api(j)
    assert at(rows, NOV, "de")["stage"] == "flash" and at(rows, NOV, "es")["stage"] == "final"


@pytest.mark.parametrize("breakage, message", [
    (lambda j: j["dimension"]["unit"]["category"].update(index={"INX_A_AVG": 0}), "unit"),
    (lambda j: j.pop("updated"), "updated"),
    (lambda j: j.update(updated="2026-12-17T11:00:00"), "fuseau"),
    (lambda j: j["value"].update({"10": "2,7"}), "2,7"),
    (lambda j: j.update(status={"10": "p"}), "statut"),
    (lambda j: j["dimension"]["geo"]["category"]["index"].pop("DE"), "geo"),
])
def test_eurostat_api_broken_format_raises(breakage, message):
    j = js("eurostat_api.json")
    breakage(j)
    with pytest.raises((ValueError, KeyError), match=message):
        off.pick(off.parse_eurostat_api(j), "de", NOV)


# --- Eurostat, page du flash -----------------------------------------------------------
def test_flash_page_takes_annual_rate_of_the_month():
    rows = off.parse_flash_page(text("eurostat_flash.html"), NOV)
    assert {r["country"]: r["value"] for r in rows} == {"de": 2.7, "es": 4.1, "fr": 3.2, "it": 5.6}
    assert {r["stage"] for r in rows} == {"flash"}
    assert {r["published_at_utc"] for r in rows} == {"2026-12-01T10:00:00Z"}


@pytest.mark.parametrize("old, new, message", [
    ("Inflation rates (%) measured by the HICP", "Inflation rates", "tableau"),
    ("<th>Nov 26</th><th>Nov 26</th>", "<th>Nov 26</th>", "colonnes"),
    ("<th>Annual rate</th>", "<th>Index</th>", "colonnes"),
    ("<td>2.7e</td>", "<td>2.7</td>", "de"),
    ("<td>2.7e</td>", "", "de"),
    ("<th>Germany</th>", "<th>Deutschland</th>", "Germany"),
    ("article:published_time", "published", "published_time"),
])
def test_flash_page_broken_format_raises(old, new, message):
    html = text("eurostat_flash.html")
    assert old in html
    with pytest.raises(ValueError, match=message):
        off.parse_flash_page(html.replace(old, new), NOV)


def test_flash_page_accepts_longer_month_names():
    html = text("eurostat_flash.html").replace("Sep 26", "Sept 26").replace("Nov 26", "November 26")
    assert at(off.parse_flash_page(html, NOV), NOV, "de")["value"] == 2.7


def test_flash_page_of_another_month_raises():
    with pytest.raises(ValueError, match="colonnes"):
        off.parse_flash_page(text("eurostat_flash.html"), "2026-10")


# --- INSEE -----------------------------------------------------------------------------
def test_insee_first_publication_time_paris_to_utc():
    rows = off.parse_insee(text("insee.xml"))
    nov, octo = at(rows), at(rows, "2026-10")
    assert (nov["value"], nov["stage"], nov["published_at_utc"]) == (3.1, "final", "2026-12-11T07:45:00Z")
    # octobre figure aussi dans la version de décembre : sa date reste celle de novembre
    assert (octo["value"], octo["published_at_utc"]) == (3.7, "2026-11-13T07:45:00Z")


def test_insee_revision_takes_the_new_value_and_its_date():
    xml = text("insee.xml").replace('TIME_PERIOD="2026-10" OBS_VALUE="3.7"', 'TIME_PERIOD="2026-10" OBS_VALUE="3.8"', 1)
    octo = at(off.parse_insee(xml), "2026-10")
    assert (octo["value"], octo["published_at_utc"]) == (3.8, "2026-12-11T07:45:00Z")


def test_insee_value_withdrawn_by_the_last_version_disappears():
    obs = 'TIME_PERIOD="2026-10" OBS_VALUE="3.7" OBS_STATUS="A"'
    xml = text("insee.xml")
    assert xml.count(obs) == 2  # version de décembre, puis de novembre
    for gone in ('TIME_PERIOD="2026-10" OBS_VALUE="" OBS_STATUS="O"', 'TIME_PERIOD="2026-08" OBS_VALUE="2.6" OBS_STATUS="A"'):
        rows = off.parse_insee(xml.replace(obs, gone, 1))
        assert "2026-10" not in {r["ref_period"] for r in rows}
        assert at(rows)["value"] == 3.1


def test_insee_month_given_twice_in_a_version_raises():
    xml = text("insee.xml").replace('TIME_PERIOD="2026-10" OBS_VALUE="3.7"', 'TIME_PERIOD="2026-11" OBS_VALUE="3.7"', 1)
    with pytest.raises(ValueError, match="double"):
        off.parse_insee(xml)


@pytest.mark.parametrize("old, new, message", [
    ('IDBANK="011812232"', 'IDBANK="011812231"', "011812232"),
    ("Glissement annuel", "Indice", "Glissement annuel"),
    ('OBS_QUAL="DEF"', 'OBS_QUAL="SD"', "SD"),
    (' OBS_QUAL="DEF"', "", "OBS_QUAL"),
    ('OBS_STATUS="A"', 'OBS_STATUS="P"', "statut inattendu : 'P'"),
    ('OBS_VALUE="3.1"', 'OBS_VALUE="n.d."', "n.d."),
    (' validFromDate="2026-12-11T08:45:00"', "", "validFromDate"),
])
def test_insee_broken_format_raises(old, new, message):
    xml = text("insee.xml")
    assert old in xml
    with pytest.raises((ValueError, KeyError), match=message):
        off.pick(off.parse_insee(xml.replace(old, new)), "fr", NOV)


# --- INE -------------------------------------------------------------------------------
def test_ine_value_stage_and_publication_time():
    rows = off.parse_ine(js("ine_series.json"), js("ine_data.json"))
    nov = at(rows)
    assert (nov["value"], nov["stage"], nov["published_at_utc"]) == (4.1, "final", "2026-12-15T08:00:00Z")
    assert at(rows, "2026-10")["published_at_utc"] == ""  # l'INE ne date que la dernière publication


def test_ine_provisional_is_flash():
    d = js("ine_data.json")
    d["Data"][-1]["T3_TipoDato"] = "Provisional"
    assert at(off.parse_ine(js("ine_series.json"), d))["stage"] == "flash"


def test_ine_flash_publication_with_a_final_value_is_refused_for_that_month_only():
    s, d = js("ine_series.json"), js("ine_data.json")
    s["Publicacion"]["PubFechaAct"] |= {"Nombre": "Índices de Precios de Consumo Armonizado. Avance. Diciembre 2026",
                                        "FK_Periodo": 12}
    d["Data"].append(d["Data"][-1] | {"T3_Periodo": "M12", "Valor": 3.9})
    rows = off.parse_ine(s, d)
    assert off.pick(rows, "es", NOV)["value"] == 4.1
    with pytest.raises(ValueError, match="Avance"):
        off.pick(rows, "es", "2026-12")
    d["Data"][-1]["T3_TipoDato"] = "Provisional"
    assert off.pick(off.parse_ine(s, d), "es", "2026-12")["stage"] == "flash"


@pytest.mark.parametrize("breakage, message", [
    (lambda d: d.update(T3_Unidad="Índice"), "Índice"),
    (lambda d: d["MetaData"][2].update(Nombre="Variación mensual"), "Variación anual"),
    (lambda d: d["Data"][-1].update(T3_TipoDato="Otro"), "Otro"),
    (lambda d: d["Data"][-1].update(Valor="4,1"), "4,1"),
    (lambda d: d["Data"][-1].pop("Anyo"), "Anyo"),
    (lambda d: d["Data"][-1].update(T3_Periodo="T4"), "T4"),
])
def test_ine_broken_format_raises(breakage, message):
    d = js("ine_data.json")
    breakage(d)
    with pytest.raises((ValueError, KeyError), match=message):
        off.pick(off.parse_ine(js("ine_series.json"), d), "es", NOV)


# --- Istat -----------------------------------------------------------------------------
def test_istat_unflagged_value_has_no_stage():
    nov = at(off.parse_istat(text("istat.csv")))
    assert (nov["value"], nov["stage"], nov["published_at_utc"]) == (5.6, "unspecified", "")


@pytest.mark.parametrize("old, new, message", [
    ("OBS_VALUE", "VALUE", "OBS_VALUE"),
    (",87,7,00,2026-11", ",87,6,00,2026-11", "MEASURE"),
    (",87,7,00,2026-11", ",41,7,00,2026-11", "DATA_TYPE"),
    ("2026-11,5.6,", "2026-11,5;6,", "5;6"),
    ("2026-11,5.6,,", "2026-11,5.6,r,", "statut"),
    ("2026-11,", "2026-Q4,", "2026-Q4"),
])
def test_istat_broken_format_raises(old, new, message):
    csv = text("istat.csv")
    assert old in csv
    with pytest.raises((ValueError, KeyError), match=message):
        off.pick(off.parse_istat(csv.replace(old, new)), "it", NOV)


# --- extraction complète ---------------------------------------------------------------
class Resp:
    status_code = 200

    def __init__(self, body: str):
        self.text = body

    def json(self):
        return json.loads(self.text)


BODIES = {off.EUROSTAT_URL: "eurostat_api.json", off.INSEE_URL: "insee.xml", off.INE_SERIES_URL: "ine_series.json",
          off.INE_DATA_URL: "ine_data.json", off.ISTAT_URL: "istat.csv"}


@pytest.fixture
def web(monkeypatch, tmp_path):
    """Réseau simulé : `web[url]` remplace le corps servi."""
    bodies = {u: text(n) for u, n in BODIES.items()}
    monkeypatch.setattr(off.requests, "get", lambda url, **kw: Resp(bodies[url]))
    monkeypatch.setattr(off, "flash_page", lambda month: text("eurostat_flash.html") if month == NOV else None)
    monkeypatch.setattr(off, "OUT", tmp_path / "official_releases.csv")
    on(monkeypatch, "2026-12-17")
    return bodies


def on(monkeypatch, day: str) -> None:
    monkeypatch.setattr(off, "_today", lambda: pd.Timestamp(day), raising=False)


def written() -> pd.DataFrame:
    return pd.read_csv(off.OUT, dtype=str, keep_default_na=False)


def test_fetch_is_byte_identical_and_complete(web):
    assert off.fetch() == 0
    first = off.OUT.read_bytes()
    assert off.fetch() == 0
    assert off.OUT.read_bytes() == first
    df = pd.read_csv(off.OUT, dtype=str, keep_default_na=False)
    assert set(df["ref_period"]) == {NOV} and len(df) == 12  # 4 flash, 4 API, 4 sources nationales
    de = df[df["source"] == "Destatis"].iloc[0]
    assert de["value"] == "" and de["note"].startswith("non couvert")


def test_fetch_missing_month_says_so_and_exits_3(web, capsys):
    assert off.fetch("2026-12") == 3
    df = pd.read_csv(off.OUT, dtype=str, keep_default_na=False)
    assert (df["value"] == "").all() and (df["stage"] == "").all()
    assert df[df["source"] != "Destatis"]["note"].str.startswith("absent").all()
    assert "2026-12" in capsys.readouterr().out


def test_fetch_broken_source_exits_1_and_keeps_no_value_for_it(web, capsys):
    web[off.ISTAT_URL] = web[off.ISTAT_URL].replace("OBS_VALUE", "VALUE")
    assert off.fetch() == 1
    df = pd.read_csv(off.OUT, dtype=str, keep_default_na=False).set_index("source")
    assert df.loc["Istat", "value"] == "" and df.loc["Istat", "note"].startswith("échec")
    assert df.loc["INSEE", "value"] == "3.1"
    assert "OBS_VALUE" in capsys.readouterr().out


def test_fetch_flash_page_not_found_after_release_exits_1(web, monkeypatch, capsys):
    monkeypatch.setattr(off, "flash_page", lambda month: None)
    assert off.fetch() == 1
    assert "introuvable" in capsys.readouterr().out


def test_fetch_gives_up_on_a_flash_page_that_stays_down(web, monkeypatch, capsys):
    """HTTP 503 permanent : l'attente est bornée et les sources déjà lues sont écrites."""
    class Down:
        status_code, headers, text = 503, {}, ""

    class Session:
        def get(self, url, **kw):
            return Down()

    clock = [0.0]

    def sleep(s):
        clock[0] += s
        if clock[0] > 3600:
            pytest.fail("toujours en attente après une heure")

    live = off._Live
    monkeypatch.setattr(off, "_Live", lambda network: live(network, session=Session(), sleep=sleep, clock=lambda: clock[0]))
    monkeypatch.setattr(off, "flash_page", REAL_FLASH_PAGE)
    assert off.fetch() == 1
    df = written()
    assert (df[df["source"].isin(["Eurostat API", "INSEE", "INE", "Istat"])]["value"] != "").all()
    assert df[df["source"] == "Eurostat flash"]["note"].str.startswith("échec").all()
    assert "ÉCHEC Eurostat flash" in capsys.readouterr().out


def test_fetch_refuses_two_rows_for_the_same_month(web, capsys):
    web[off.ISTAT_URL] += "IT1:168_761_DF_DCSP_IPCA1B2025_1(1.0),M,IT,87,7,00,2026-11,9.9,,,,,,,,,,\n"
    assert off.fetch() == 1
    assert written().set_index("source").loc["Istat", "value"] == ""
    assert "double" in capsys.readouterr().out


def flagged(month_index: int) -> str:
    return json.dumps(js("eurostat_api.json") | {"status": {str(month_index): "p"}})


def test_fetch_ignores_an_unexpected_status_on_another_month(web):
    web[off.EUROSTAT_URL] = flagged(0)  # DE 2026-01
    web[off.ISTAT_URL] = web[off.ISTAT_URL].replace("2026-08,3.2,,", "2026-08,3.2,r,")
    assert off.fetch() == 0


def test_fetch_unexpected_status_on_the_month_drops_only_that_country(web, capsys):
    web[off.EUROSTAT_URL] = flagged(10)  # DE 2026-11
    assert off.fetch() == 1
    api = written().query("source == 'Eurostat API'").set_index("country")
    assert api.loc["de", "value"] == "" and api.loc["de", "note"].startswith("échec")
    assert list(api["value"]) == ["", "4.1", "3.1", "5.6"]
    assert "statut inattendu : 'p'" in capsys.readouterr().out


DEC = "2026-12"  # règle : 7 janvier 2027 ; Eurostat l'annonce pour le 6


def test_fetch_on_flash_day_takes_the_new_month_before_the_api(web, monkeypatch):
    page = text("eurostat_flash.html").replace("Nov 26", "Dec 26").replace("2026-12-01T", "2027-01-06T")
    monkeypatch.setattr(off, "flash_page", lambda month: page if month == DEC else text("eurostat_flash.html"))
    on(monkeypatch, "2027-01-06")
    assert off.fetch() == 3
    df = written()
    assert set(df["ref_period"]) == {DEC}
    assert list(df[df["source"] == "Eurostat flash"]["value"]) == ["2.7", "4.1", "3.2", "5.6"]
    assert (df[df["source"] == "Eurostat API"]["value"] == "").all()


def test_fetch_says_when_an_expected_flash_is_not_out(web, monkeypatch, capsys):
    on(monkeypatch, "2027-01-06")
    assert off.fetch() == 3
    out = capsys.readouterr().out
    assert set(written()["ref_period"]) == {DEC}
    assert "INCOMPLET 2026-12" in out and "attendu vers le 2027-01-07" in out


@pytest.mark.parametrize("day, month", [
    ("2026-11-26", "2026-10"), ("2026-11-27", NOV), ("2026-12-31", NOV), ("2027-01-01", NOV), ("2027-01-05", NOV),
    ("2027-01-06", DEC), ("2027-01-27", DEC), ("2027-01-28", "2027-01"),
])
def test_due_month_allows_one_business_day_before_the_rule(day, month):
    assert off.due_month(pd.Timestamp(day)) == month


def test_month_before_the_first_one_read_is_refused(web, capsys):
    with pytest.raises(SystemExit) as exc:
        off.main(["fetch", "--month", "2025-12"])
    assert exc.value.code == 2
    assert "2026-01" in capsys.readouterr().err


def test_flash_page_never_asks_for_a_future_date(monkeypatch):
    asked = []
    monkeypatch.setattr(off._Live, "request", lambda self, url: asked.append(url))
    assert off.flash_page("2099-01") is None and asked == []


def test_fetch_http_error_exits_1(web, monkeypatch):
    def down(url, **kw):
        raise requests.ConnectionError("down")
    monkeypatch.setattr(off.requests, "get", down)
    assert off.fetch() == 1
    assert set(written()["ref_period"]) == {NOV}


def test_interrupted_fetch_leaves_no_previous_file(web, monkeypatch):
    off.fetch()

    def stop(month):
        raise KeyboardInterrupt
    monkeypatch.setattr(off, "flash_page", stop)
    with pytest.raises(KeyboardInterrupt):
        off.fetch()
    assert not off.OUT.exists()  # `compare` ne doit pas relire l'extraction précédente


# --- comparaison -----------------------------------------------------------------------
@pytest.fixture
def cached(web, monkeypatch, tmp_path):
    """Caches du pipeline (hicp_<pays>, CPI US) cohérents avec les réponses enregistrées."""
    monkeypatch.setattr(dm, "RAW_DIR", tmp_path)
    for c, v in {"de": 2.7, "es": 4.1, "fr": 3.1, "it": 5.6}.items():
        pd.DataFrame({"ref_period": [pd.Timestamp("2026-11-01")], "value": [v]}).to_parquet(dm.cache_path(f"hicp_{c}"))
    far = pd.Timestamp("2262-04-11")
    pd.DataFrame([("2026-09-01", "2026-10-14", far, 100.0), ("2026-10-01", "2026-11-12", far, 100.2),
                  ("2026-11-01", "2026-12-10", far, 100.5)],
                 columns=["ref_period", "realtime_start", "realtime_end", "value"]).astype(
        {"ref_period": "datetime64[ns]", "realtime_start": "datetime64[ns]"}).to_parquet(dm.cache_path("alfred_cpiaucsl"))
    off.fetch()


def test_compare_reports_revision_and_us_cpi(cached, capsys):
    assert off.compare() == 0
    out = capsys.readouterr().out
    fr = next(ln for ln in out.splitlines() if ln.startswith("| fr"))
    assert "Eurostat API - Eurostat flash = -0.1" in fr and "INSEE - Eurostat flash = -0.1" in fr
    assert "aucun" in next(ln for ln in out.splitlines() if ln.startswith("| es"))
    assert "2026-11" in out and "publié le 2026-12-10" in out


def test_compare_checks_pipeline_against_every_final_source(cached, capsys):
    pd.DataFrame({"ref_period": [pd.Timestamp("2026-11-01")], "value": [3.2]}).to_parquet(dm.cache_path("hicp_fr"))
    off.compare()
    fr = next(ln for ln in capsys.readouterr().out.splitlines() if ln.startswith("| fr"))
    assert "pipeline - Eurostat API = +0.1" in fr and "pipeline - INSEE = +0.1" in fr


def test_compare_flags_stale_pipeline_and_missing_us_month(cached, capsys):
    pd.DataFrame({"ref_period": [pd.Timestamp("2026-10-01")], "value": [3.7]}).to_parquet(dm.cache_path("hicp_fr"))
    v = pd.read_parquet(dm.cache_path("alfred_cpiaucsl"))
    v[v["ref_period"] < "2026-11-01"].to_parquet(dm.cache_path("alfred_cpiaucsl"))
    assert off.compare() == 3
    out = capsys.readouterr().out
    assert next(ln for ln in out.splitlines() if ln.startswith("| fr")).endswith("| pipeline |")  # colonne « absent »
    assert "alfred_cpiaucsl ne contient pas 2026-11" in out


def line(out: str, country: str) -> str:
    return next(ln for ln in out.splitlines() if ln.startswith(f"| {country}"))


def test_compare_national_source_against_the_api(cached, capsys):
    df = pd.read_csv(off.OUT)
    df.loc[df["source"] == "INSEE", "value"] = 3.3
    df.to_csv(off.OUT, index=False)
    off.compare()
    assert "INSEE - Eurostat API = +0.2" in line(capsys.readouterr().out, "fr")


def test_compare_never_says_none_when_a_value_is_missing(cached, capsys):
    df = pd.read_csv(off.OUT)
    df.loc[df["source"] == "Eurostat flash", "value"] = None
    df.to_csv(off.OUT, index=False)
    assert off.compare() == 3
    es = line(capsys.readouterr().out, "es")
    assert "aucun" not in es
    assert "non comparable : Eurostat API - Eurostat flash, INE - Eurostat flash" in es
