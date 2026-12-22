"""Tests L3-bis — vraies valeurs flash HICP EA (communiqués Eurostat).

(a) parsing de 3 pages en cache de formats différents (2012, 2019 : titre seul ; 2025 : tableau) ;
(b) une page « EU Login » ou d'un autre communiqué (PIB) est rejetée ;
(c) chaque ligne `vintage='flash'` de releases.parquet est publiée au plus tard le jour du
    final du même mois, et porte la valeur et la date du communiqué ;
(d) le test anti look-ahead de `proxy_forecast` est dans tests/test_releases.py (inchangé,
    il recalcule désormais sur le calendrier corrigé des flashs).
"""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest
from conftest import need

from src import data_macro as dm
from src import flash_vintages as fv
from src import surprise as sp


def cached_html(day: str) -> str:
    hit, html = fv._cached(fv.slug(pd.Timestamp(day)))
    if not hit or html is None:
        pytest.skip(f"page {fv.slug(pd.Timestamp(day))} absente du cache — lancer `python -m src.flash_vintages fetch`")
    return html


# --- (a) parsing ---------------------------------------------------------------------
@pytest.mark.parametrize("day, ref, head, core, energy, status", [
    ("2012-11-30", "2012-11-01", 2.2, np.nan, np.nan, "title_only"),
    ("2019-02-01", "2019-01-01", 1.4, np.nan, np.nan, "title_only"),
    ("2025-10-01", "2025-09-01", 2.2, 2.3, -0.4, "ok"),
])
@pytest.mark.data
def test_parse_cached_pages(day, ref, head, core, energy, status):
    p = fv.parse_page(cached_html(day), pd.Timestamp(day))
    assert p.valid and p.parse_status == status
    assert p.ref_period == pd.Timestamp(ref)
    np.testing.assert_allclose([p.headline_yoy, p.core_yoy, p.energy_yoy], [head, core, energy],
                               equal_nan=True)


def test_parse_synthetic_new_format_negative_values():
    html = """<html><head><title>Euro area annual inflation down to -0.3% - Euro indicators</title></head>
    <body><div>Flash estimate - May 2020</div>
    <p>Euro area annual inflation is expected to be -0.3% in May 2020, down from 0.3% in April.</p>
    <table><caption>Euro area annual inflation and its components (%)</caption>
    <tr><td>All-items HICP</td><td>1000.0</td><td>1.2</td><td>0.3</td><td>&minus;0.3e</td><td>-0.1e</td></tr>
    <tr><td>All-items excluding:</td></tr><tr><td>energy</td><td>900</td><td>1.0</td><td>0.9e</td></tr>
    <tr><td>energy, food, alcohol &amp; tobacco</td><td>700</td><td>1.1</td><td>0.9e</td></tr>
    <tr><td>Energy</td><td>100</td><td>-5.0</td><td>&#8722;11.9e</td></tr></table></body></html>"""
    p = fv.parse_page(html, pd.Timestamp("2020-06-02"))
    assert p.valid and p.parse_status == "ok" and p.ref_period == pd.Timestamp("2020-05-01")
    assert (p.headline_yoy, p.core_yoy, p.energy_yoy) == (-0.3, 0.9, -11.9)


def test_table_with_weights_column_takes_annual_not_weight():
    lines = ["Euro area annual inflation and its components (%)", "Weights (‰)", "Annual rate",
             "All-items HICP", "1000.0e", "2.5", "2.0", "1.7e", "-0.5e",
             "energy, food, alcohol & tobacco", "720.1e", "2.7", "2.3", "2.2e", "-1.1e",
             "Energy", "90.4e", "1.9", "-2.0", "-4.1e", "0.7e"]
    assert fv.table_values(lines) == {"headline_yoy": 1.7, "core_yoy": 2.2, "energy_yoy": -4.1}


def test_ref_month_from_release_date():
    assert fv.ref_from_release_date(pd.Timestamp("2012-11-30")) == pd.Timestamp("2012-11-01")
    assert fv.ref_from_release_date(pd.Timestamp("2019-01-04")) == pd.Timestamp("2018-12-01")
    assert fv.ref_from_release_date(pd.Timestamp("2019-01-17")) is None  # date d'un final : ambigu


# --- (b) rejets ----------------------------------------------------------------------
@pytest.mark.parametrize("title", ["EU Login", "GDP up by 0.4% in the euro area and by 0.5% in the EU",
                                   "Euro area unemployment at 6.3%"])
def test_non_inflation_pages_rejected(title):
    html = f"<html><head><title>{title}</title></head><body><p>Euro area annual inflation down to 10.0%</p></body></html>"
    p = fv.parse_page(html, pd.Timestamp("2022-11-30"))
    assert not p.valid and p.reason == "not_inflation"


@pytest.mark.data
@pytest.mark.parametrize("day", ["2026-10-29", "2026-10-30"])
def test_cached_login_and_gdp_pages_rejected(day):
    """Pages réellement servies en HTTP 200 pour une date fausse (EU Login, PIB)."""
    p = fv.parse_page(cached_html(day), pd.Timestamp(day))
    assert not p.valid


def test_http_error_rejected():
    assert not fv.parse_page(None, pd.Timestamp("2020-01-31")).valid


def test_wrong_reference_month_not_accepted(monkeypatch):
    """Un flash valide mais d'un autre mois que celui visé n'est pas retenu."""
    html = "<html><head><title>Euro area annual inflation up to 2.0%</title></head></html>"

    class F:
        network = True

        def get(self, d, suffix="ap"):
            return html

    monkeypatch.setattr(fv, "_cached", lambda s: (True, html))
    # page publiée le 2020-03-31 → mois 2020-03, alors qu'on vise 2020-02
    assert fv.resolve_month(pd.Timestamp("2020-02-01"), pd.Timestamp("2020-03-31"), F()) is None
    r = fv.resolve_month(pd.Timestamp("2020-03-01"), pd.Timestamp("2020-03-31"), F())
    assert r["release_date"] == pd.Timestamp("2020-03-31") and r["headline_yoy"] == 2.0


# --- (c) cohérence releases.parquet --------------------------------------------------
@pytest.fixture(scope="module")
def releases() -> pd.DataFrame:
    need(sp.RELEASES_PARQUET)
    return pd.read_parquet(sp.RELEASES_PARQUET)


FINAL_OF = {"hicp_ea_flash_headline": "hicp_ea_final_headline", "hicp_ea_flash_core": "hicp_ea_final_core",
            "hicp_ea_flash_energy": "hicp_ea_final_energy"}


def final_due(indicator: str, ref: pd.Timestamp) -> bool:
    """Le final de `ref` était-il publié quand le cache Eurostat a été téléchargé ?"""
    raw = dm.load_raw(dm.IND_BY_NAME[indicator].raw)
    released = dm.ea_final_releases().get(ref)
    if released is None:  # date inconnue : le mois suivant dans la série prouve la publication
        return (raw["ref_period"] == ref + pd.DateOffset(months=1)).any()
    return released <= raw["fetched_at"].iloc[0]


def flash_final_errors(releases: pd.DataFrame) -> list:
    """Flashs publiés après leur final, ou sans final alors qu'il était déjà publié."""
    fin = releases.set_index(["indicator", "ref_period"])["release_date"]
    bad = []
    for r in releases[releases["vintage"] == "flash"].itertuples(index=False):
        f = fin.get((FINAL_OF[r.indicator], r.ref_period))
        if final_due(FINAL_OF[r.indicator], r.ref_period) if f is None else not r.release_date <= f:
            bad.append((r.indicator, r.ref_period.date(), r.release_date.date(), f))
    return bad


def test_flash_released_before_final(releases):
    if not (releases["vintage"] == "flash").any():
        pytest.skip("aucune ligne vintage='flash'")
    bad = flash_final_errors(releases)
    assert not bad, bad[:5]


def test_flash_rows_match_vintages(releases):
    need(fv.VINTAGES_PARQUET)
    v = fv.load_vintages().set_index("ref_period")
    fl = releases[releases["vintage"] == "flash"]
    assert set(fl["indicator"]) <= set(sp.FLASH_COLUMNS)
    assert (fl["date_source"] == "exact").all()
    for r in fl.itertuples(index=False):
        assert r.release_date == v.loc[r.ref_period, "release_date"]
        assert r.actual == v.loc[r.ref_period, sp.FLASH_COLUMNS[r.indicator]]
    # toute valeur flash trouvée est bien substituée
    n_expected = sum(v[c].notna().sum() for c in sp.FLASH_COLUMNS.values())
    assert len(fl) == n_expected


@pytest.mark.data
def test_vintages_schema():
    need(fv.VINTAGES_PARQUET)
    v = fv.load_vintages()
    assert list(v.columns) == fv.COLUMNS
    assert not v["ref_period"].duplicated().any()
    assert v["release_date"].notna().all() and (v["release_date"] >= v["ref_period"]).all()
    assert set(v["parse_status"]) <= {"ok", "title_only", "fail"}
    assert v["headline_yoy"].between(-5, 15).all()


def test_apply_flash_vintages_leaves_unmatched_rows():
    cal = pd.DataFrame({
        "indicator": ["hicp_ea_flash_headline", "hicp_ea_flash_headline", "hicp_ea_flash_core"],
        "ref_period": pd.to_datetime(["2020-01-01", "2020-02-01", "2020-01-01"]),
        "release_date": pd.to_datetime(["2020-01-31", "2020-02-28", "2020-01-31"]),
        "date_source": "rule", "actual": [1.4, 1.2, 1.1], "vintage": "latest", "unit": "% a/a"})
    v = pd.DataFrame({"ref_period": pd.to_datetime(["2020-01-01"]), "release_date": pd.to_datetime(["2020-02-03"]),
                      "headline_yoy": [1.3], "core_yoy": [np.nan], "energy_yoy": [np.nan],
                      "source_url": ["u"], "parse_status": ["title_only"]})
    out = sp.apply_flash_vintages(cal, v)
    assert out.loc[0, ["actual", "vintage", "date_source"]].tolist() == [1.3, "flash", "exact"]
    assert out.loc[0, "release_date"] == pd.Timestamp("2020-02-03")
    assert out.loc[1:, "vintage"].eq("latest").all() and out.loc[2, "actual"] == 1.1


# --- final jamais étiqueté avant sa publication ----------------------------------------
NOV = pd.Timestamp("2026-11-01")
FINALS = [i for i in dm.INDICATORS if i.kind == "eurostat_final"]


@pytest.fixture
def fetch_hicp(tmp_path, monkeypatch):
    """fetch(heure, statut, ref) : remplit le cache HICP EA (mois `ref` à 2,2 et mois précédent) comme `data_macro fetch`.

    Heure de Bruxelles sauf fuseau explicite ; sans statut, la réponse n'a pas de champ `status`."""
    monkeypatch.setattr(dm, "RAW_DIR", tmp_path)
    monkeypatch.setattr(dm, "RAW", [r for r in dm.RAW if r.key.startswith("hicp_ea_")])
    pd.DataFrame({"ref_period": pd.to_datetime(["2026-09-01", "2026-10-01"]),
                  "realtime_start": pd.to_datetime(["2026-10-16", "2026-11-18"]),
                  "realtime_end": pd.Timestamp("2262-04-11"), "value": [130.0, 130.2],
                  }).to_parquet(dm.cache_path("alfred_hicp_ez19"))

    class Resp:
        status_code = 200

        def __init__(self, status, ref):
            self.status = {"status": {"1": status}} if status else {}
            self.months = {f"{ref - pd.DateOffset(months=1):%Y-%m}": 0, f"{ref:%Y-%m}": 1}

        def json(self):
            return {"id": ["geo", "time"], "size": [1, 2], "value": {"0": 2.1, "1": 2.2}, **self.status,
                    "dimension": {"time": {"category": {"index": self.months}}}}

    def fetch(now, status=None, refresh=True, ref=NOV):
        now = pd.Timestamp(now)
        now = now if now.tzinfo else now.tz_localize("Europe/Brussels")
        monkeypatch.setattr(dm, "_now", lambda: now)
        monkeypatch.setattr(dm.requests, "get", lambda *a, **k: Resp(status, ref))
        dm.fetch_all(refresh=refresh)

    return fetch


@pytest.mark.parametrize("now, status, is_final", [
    ("2026-12-02 12:00", "e", False),    # flash
    ("2026-12-02 12:00", None, False),   # drapeau absent, mais final pas encore publié
    ("2026-12-17 10:59", None, False),
    ("2026-12-17 11:00", None, True),
    ("2026-12-18 12:00", "de", False),   # publication en retard sur la règle : toujours estimé
    ("2026-12-18 12:00", "d", True),
])
def test_final_not_before_release(fetch_hicp, now, status, is_final):
    fetch_hicp(now, status)
    for ind in FINALS:
        df = dm.build_indicator(ind).set_index("ref_period")["actual"]
        assert df.get(pd.Timestamp("2026-10-01")) == 2.1
        assert (NOV in df.index) == is_final
    assert (NOV in fv.final_values().index) == is_final
    flash = dm.build_indicator(dm.IND_BY_NAME["hicp_ea_flash_headline"]).set_index("ref_period")
    assert flash.loc[NOV, "actual"] == 2.2


@pytest.mark.parametrize("status", ["e", None])
def test_final_not_before_release_with_stale_cache(fetch_hicp, status):
    """Un cache du 2 décembre relu le 18 ne fait pas du flash un final ; un rafraîchissement, oui."""
    fetch_hicp("2026-12-02 12:00", status)
    fetch_hicp("2026-12-18 12:00", refresh=False)
    assert NOV not in dm.build_indicator(FINALS[0])["ref_period"].tolist()
    fetch_hicp("2026-12-18 12:00")
    assert NOV in dm.build_indicator(FINALS[0])["ref_period"].tolist()


def test_final_not_before_release_with_cache_without_fetch_time(fetch_hicp):
    """Cache d'avant `fetched_at` : refusé pour les finals, puis retéléchargé sans `--refresh`."""
    for r in dm.RAW:
        pd.DataFrame({"ref_period": [NOV], "value": [2.2]}).to_parquet(dm.cache_path(r.key))
    with pytest.raises(RuntimeError, match="data_macro fetch"):
        dm.build_indicator(FINALS[0])
    fetch_hicp("2026-12-18 12:00", refresh=False)
    assert NOV in dm.build_indicator(FINALS[0])["ref_period"].tolist()


def write_alfred(ref, release_date=None):
    """Cache ALFRED arrêté au mois avant `ref`, ou contenant `ref` si `release_date` est donnée."""
    months = [ref - pd.DateOffset(months=2), ref - pd.DateOffset(months=1)] + [ref] * (release_date is not None)
    starts = [dm.rule_final_ea(m) for m in months[:2]] + [pd.Timestamp(release_date)] * (release_date is not None)
    pd.DataFrame({"ref_period": months, "realtime_start": starts, "realtime_end": pd.Timestamp("2262-04-11"),
                  "value": 130.0}).to_parquet(dm.cache_path("alfred_hicp_ez19"))


@pytest.mark.parametrize("ref, release", [
    ("2026-10-01", "2026-11-18 10:00"),   # règle : 17/11
    ("2026-12-01", "2027-01-19 10:00"),   # règle : 18/01
    ("2027-04-01", "2027-05-20 09:00"),   # règle : 17/05 ; heure d'été
])
def test_final_not_before_release_uses_the_official_calendar(fetch_hicp, tmp_path, monkeypatch, ref, release):
    """Ni statut ni date ALFRED : la date et l'heure officielles filtrent et sont écrites dans releases.parquet."""
    ref, release = pd.Timestamp(ref), pd.Timestamp(release, tz="UTC")
    write_alfred(ref)
    monkeypatch.setattr(dm, "INDICATORS", FINALS)
    monkeypatch.setattr(dm, "CALENDAR_PARQUET", tmp_path / "calendar.parquet")
    monkeypatch.setattr(sp, "ROOT", tmp_path)
    monkeypatch.setattr(sp, "RELEASES_PARQUET", tmp_path / "releases.parquet")
    monkeypatch.setattr(sp, "FLASH_VINTAGES_PARQUET", tmp_path / "absent.parquet")

    def written() -> pd.DataFrame:
        dm.build_calendar().to_parquet(dm.CALENDAR_PARQUET)
        sp.build()
        rel = pd.read_parquet(sp.RELEASES_PARQUET)
        return rel[rel["ref_period"] == ref]

    fetch_hicp(release - pd.Timedelta(seconds=1), ref=ref)
    assert written().empty
    assert ref not in fv.final_values().index

    fetch_hicp(release, ref=ref)
    rel = written()
    assert set(rel["indicator"]) == {i.name for i in FINALS}
    assert (rel["release_date"] == release.tz_localize(None).normalize()).all()
    assert (rel["date_source"] == "exact").all()
    assert ref in fv.final_values().index


def test_final_not_before_release_waits_when_the_date_is_unknown(fetch_hicp):
    """Mois hors du calendrier officiel : il faut une date ALFRED, ou le mois suivant dans la série."""
    ref = pd.Timestamp("2027-12-01")

    def row():
        df = dm.build_indicator(FINALS[0]).set_index("ref_period")
        return tuple(df.loc[ref, ["release_date", "date_source"]]) if ref in df.index else None

    write_alfred(ref)
    fetch_hicp("2028-01-25 12:00", ref=ref)
    assert row() is None
    write_alfred(ref, "2028-01-19")
    assert row() == (pd.Timestamp("2028-01-19"), "exact")
    write_alfred(ref)
    fetch_hicp("2028-02-02 12:00", "e", ref=pd.Timestamp("2028-01-01"))
    assert row() == (dm.rule_final_ea(ref), "rule")


def test_flash_final_check_before_and_after_release(fetch_hicp, monkeypatch):
    """Le même flash de novembre : seul avant la publication du final, avec un final obligatoire après."""
    monkeypatch.setattr(dm, "INDICATORS", [i for i in dm.INDICATORS if i.name in FINAL_OF or i in FINALS])
    flash = pd.DataFrame({"ref_period": [NOV], "release_date": [pd.Timestamp("2026-12-01")], "headline_yoy": [2.2],
                          "core_yoy": [2.2], "energy_yoy": [2.2]})

    def rel() -> pd.DataFrame:
        r = sp.apply_flash_vintages(dm.build_calendar(), flash)
        assert (r["vintage"] == "flash").sum() == 3
        return r

    def is_final(r):
        return r["indicator"].isin(FINAL_OF.values()) & (r["ref_period"] == NOV)

    fetch_hicp("2026-12-08 12:00", "e")
    before = rel()
    assert not is_final(before).any() and flash_final_errors(before) == []

    fetch_hicp("2026-12-17 11:00")
    after = rel()
    assert is_final(after).sum() == 3 and flash_final_errors(after) == []
    assert len(flash_final_errors(after[~is_final(after)])) == 3                # final publié mais absent
    late = after.assign(release_date=after["release_date"].mask(is_final(after), pd.Timestamp("2026-11-30")))
    assert len(flash_final_errors(late)) == 3                                   # final daté avant le flash


# --- quota / backoff (réponses simulées, sans réseau) ----------------------------------
class FakeResp:
    def __init__(self, status=200, headers=None, text="<html><head><title>EU Login</title></head></html>"):
        self.status_code, self.headers, self.text = status, headers or {}, text
        self.content, self.url = text.encode(), "u"


class FakeSession:
    def __init__(self, responses):
        self.responses, self.calls = list(responses), 0

    def get(self, url, headers=None, timeout=None):
        self.calls += 1
        assert headers["User-Agent"] == "hicp-research/0.1"
        return self.responses.pop(0)


class FakeClock:
    def __init__(self):
        self.t = 0.0

    def __call__(self):
        return self.t

    def sleep(self, s):
        self.t += s


def make_fetcher(responses, tmp_path, monkeypatch):
    monkeypatch.setattr(fv, "RAW_DIR", tmp_path)
    clk = FakeClock()
    f = fv.Fetcher(True, session=FakeSession(responses), sleep=clk.sleep, clock=clk, log=lambda m: None)
    return f, clk


def test_backoff_doubles_and_caps_without_retry_after(tmp_path, monkeypatch):
    n = 7
    f, clk = make_fetcher([FakeResp(429)] * n + [FakeResp(200, {"X-Rate-Limit-Remaining": "50"})],
                          tmp_path, monkeypatch)
    f.get(pd.Timestamp("2020-03-31"))
    assert f.waits == [60, 120, 240, 480, 900, 900, 900]
    assert f.session.calls == n + 1                    # la requête refusée est rejouée
    assert len(f.windows) == 1 and f.windows[0] >= sum(f.waits)
    assert f.backoff_k == 0                             # remis à zéro quand le quota revient
    assert (tmp_path / "2-31032020-ap.html.gz").exists()
    assert not list(tmp_path.glob("*.http429"))         # un 429 n'est jamais mis en cache


def test_retry_after_is_respected(tmp_path, monkeypatch):
    f, _ = make_fetcher([FakeResp(429, {"Retry-After": "37"}), FakeResp(200)], tmp_path, monkeypatch)
    f.get(pd.Timestamp("2020-03-31"))
    assert f.waits == [37]


def test_low_remaining_pauses_before_next_request(tmp_path, monkeypatch):
    f, clk = make_fetcher([FakeResp(200, {"X-Rate-Limit-Remaining": "1", "Retry-After": "12"}),
                           FakeResp(200, {"X-Rate-Limit-Remaining": "4"})], tmp_path, monkeypatch)
    f.get(pd.Timestamp("2020-03-31"))
    assert f.waits == [12] and f.exhausted_at is not None
    f.get(pd.Timestamp("2020-04-01"))
    assert f.windows and f.windows[0] >= 12 and f.quota_max == 4


def test_min_interval_between_requests(tmp_path, monkeypatch):
    f, clk = make_fetcher([FakeResp(200), FakeResp(200)], tmp_path, monkeypatch)
    f.get(pd.Timestamp("2020-03-31"))
    t1 = clk.t
    f.get(pd.Timestamp("2020-04-01"))
    assert clk.t - t1 >= fv.MIN_INTERVAL


def test_403_and_max_duration_stop(tmp_path, monkeypatch):
    f, _ = make_fetcher([FakeResp(403)], tmp_path, monkeypatch)
    with pytest.raises(fv.FetchBlocked):
        f.get(pd.Timestamp("2020-03-31"))
    monkeypatch.setattr(fv, "MAX_HOURS", 0.1)          # 6 min : la 2e attente (120 s) dépasse
    f, _ = make_fetcher([FakeResp(429)] * 10, tmp_path, monkeypatch)
    with pytest.raises(fv.FetchBlocked):
        f.get(pd.Timestamp("2020-04-01"))


def test_candidate_dates_business_days():
    c = fv.candidate_dates(pd.Timestamp("2025-09-30"))
    assert c[:3] == [pd.Timestamp("2025-09-30"), pd.Timestamp("2025-10-01"), pd.Timestamp("2025-09-29")]
    assert all(d.weekday() < 5 for d in c) and len(set(c)) == 8


class OneFlash:
    """Eurostat ne sert qu'une page flash, à la date `day` ; toute autre date renvoie « EU Login »."""
    network = True

    def __init__(self, day):
        self.day = day

    def get(self, d, suffix="ap"):
        title = "Euro area annual inflation up to 2.1%" if d == self.day else "EU Login"
        return f"<html><head><title>{title}</title></head></html>"


def test_october_2027_flash_found_four_business_days_after_rule(monkeypatch):
    monkeypatch.setattr(fv, "_cached", lambda s: (False, None))
    ref, day = pd.Timestamp("2027-10-01"), pd.Timestamp("2027-11-04")
    assert dm.rule_flash_ea(ref) == pd.Timestamp("2027-10-29")
    r = fv.resolve_month(ref, dm.rule_flash_ea(ref), OneFlash(day))
    assert r is not None and r["release_date"] == day


def test_eurostat_calendar_flashes_found_at_their_date(monkeypatch):
    """143 flashs du calendrier Eurostat (2016-01 → 2027-11) : seul octobre 2027 a besoin du quatrième jour."""
    monkeypatch.setattr(fv, "_cached", lambda s: (False, None))
    cal = pd.read_csv(fv.ROOT / "vendor" / "iice" / "HICPXT_EA_calendar.csv", comment="#",
                      parse_dates=["ref_month", "release_date"])
    dates = cal[cal["release"] == "flash"].set_index("ref_month")["release_date"]
    assert len(dates) == 143

    def found() -> dict:
        res = {ref: fv.resolve_month(ref, dm.rule_flash_ea(ref), OneFlash(day)) for ref, day in dates.items()}
        return {ref: r["release_date"] for ref, r in res.items() if r}

    assert found() == dates.to_dict()
    monkeypatch.setattr(fv, "BDAY_OFFSETS", [0, 1, -1, 2, -2, 3, -3])
    assert found() == dates.drop(pd.Timestamp("2027-10-01")).to_dict()


def test_suffixes_tried_when_other_release_same_day(tmp_path, monkeypatch):
    """`-ap` = PIB du jour → on essaie `-bp` ; `-ap` = EU Login → date suivante directement."""
    gdp = "<html><head><title>GDP up by 0.4% in the euro area</title></head></html>"
    hicp = "<html><head><title>Euro area annual inflation up to 2.1%</title></head></html>"
    login = "<html><head><title>EU Login</title></head></html>"
    seen = []

    class F:
        network = True

        def get(self, d, suffix="ap"):
            seen.append((d.strftime("%d%m"), suffix))
            if d == pd.Timestamp("2025-10-31"):
                return {"ap": gdp, "bp": hicp}.get(suffix, login)
            return login

    monkeypatch.setattr(fv, "_cached", lambda s: (False, None))
    r = fv.resolve_month(pd.Timestamp("2025-10-01"), pd.Timestamp("2025-10-30"), F())
    assert r["source_url"].endswith("2-31102025-bp") and r["headline_yoy"] == 2.1
    assert seen == [("3010", "ap"), ("3110", "ap"), ("3110", "bp")]
