"""Fiche du matin (`src/daily_sheet.py`) sur des cotations et des fixings synthétiques."""
from __future__ import annotations

import numpy as np
import pandas as pd
import pytest
import requests

from src import breakeven as B
from src import daily_sheet as D

I26, I30, I33, I46 = "DE0001030567", "DE0001030559", "DE0001030583", "DE0001030575"
MORNING = pd.Timestamp("2026-12-22 08:00", tz=D.PARIS)  # mardi ; dernier jour TARGET clos : lundi 21
SEASON = [-0.6, -0.3, 0.5, 0.4, 0.1, 0.0, -0.3, -0.1, 0.1, 0.2, -0.1, 0.1]  # 100·ln S(janvier..décembre), somme nulle


def price(isin: str, trade: pd.Timestamp, real: float) -> float:
    """Prix clean réel au taux réel continu `real` (%)."""
    t, cf, accrued, _ = B._bond_cf(isin, B._settle(trade))
    return float((cf * np.exp(-real / 100 * t)).sum() - accrued)


def quotes(days, isins, real=1.0) -> pd.DataFrame:
    rows = []
    for d in days:
        for i in isins:
            p = price(i, d, real)
            rows += [(d, i, "KCP", p), (d, i, "REN", B.isma_yield(i, B._settle(d), p))]
    return pd.DataFrame(rows, columns=["date", "isin", "item", "value"])


def make_raw(last="2026-12-21") -> dict[str, pd.DataFrame]:
    """Nominal plat à 3 % continu, réel plat à 1 % : point mort brut 2 %. Le 2026, éteint depuis, sert à définir λ."""
    old = pd.bdate_range("2025-09-01", periods=3)
    days = pd.date_range(end=last, periods=62, freq=B._TARGET_DAY)
    both = old.append(days)
    curve = pd.DataFrame({"date": both, "B0": 3.0, "B1": 0.0, "B2": 0.0, "B3": 0.0, "T1": 1.0, "T2": 2.0})
    return {"linkers": pd.concat([quotes(old, [I26, I30, I33, I46]), quotes(days, [I30, I33, I46])], ignore_index=True),
            "bbk_sv": curve.assign(B0=100 * np.expm1(0.03)), "ecb_sv": curve, "estr": pd.DataFrame({"date": both, "value": 2.4})}


def write_fixings(path, last="2026-11", drop=(), extra=()):
    """2 % par an plus SEASON, en base 2015 puis 2025 ; publication le 18 du mois suivant à 10 h UTC."""
    def level(m: pd.Period) -> float:
        k = (m - pd.Period("2010-01", "M")).n
        return 80 * np.exp(0.02 * k / 12 + SEASON[m.month - 1] / 100)
    to_2025 = 100 / np.mean([level(m) for m in pd.period_range("2025-01", "2025-12", freq="M")])
    head = "index_id,ref_month,base,value,vintage,revision,publisher,published_on,source_key,retrieved_on\n"
    lines = []
    for m in pd.period_range("2010-01", last, freq="M"):
        for base, scale in (("2015=100", 1), ("2025=100", to_2025)):
            if str(m) not in drop:
                lines.append(f"HICPXT_EA,{m},{base},{level(m) * scale:.10f},final,0,EUROSTAT,{(m + 1).start_time:%Y-%m}-18T10:00:00Z,x,x")
    path.write_text(head + "\n".join([*lines, *extra]) + "\n")
    return path


@pytest.fixture(scope="module")
def raw() -> dict[str, pd.DataFrame]:
    return make_raw()


@pytest.fixture(scope="module")
def fixings(tmp_path_factory):
    return write_fixings(tmp_path_factory.mktemp("fix") / "f.csv")


@pytest.fixture(scope="module")
def fiche(raw, fixings) -> pd.DataFrame:
    return D.sheet(MORNING, raw, fixings)


def row(t: pd.DataFrame, element: str, bloc: str | None = None) -> pd.Series:
    g = t[t["element"].str.contains(element) & ((t["bloc"] == bloc) | (bloc is None))]
    assert len(g) == 1, g
    return g.iloc[0]


def test_every_line_has_date_source_and_value_or_reason(fiche):
    assert set(fiche["bloc"]) == {"points morts", "portage 1 mois", "saisonnalité", "fixings"}
    assert fiche["date"].notna().all() and (fiche["source"] != "").all()
    assert (fiche["valeur"].notna() | fiche["mention"].str.contains("vide")).all()
    assert fiche["valeur"].notna().all()
    assert str(fiche["date"].dt.tz) == D.PARIS


def test_fresh_prices_have_no_alert_and_the_ecb_day_is_said_to_be_normal(fiche):
    assert row(fiche, I30, "points morts")["mention"] == "niveau avec 2026-11, signal avec 2026-10"
    ecb = row(fiche, "10 ans, nominal BCE")
    assert ecb["date"].date().isoformat() == "2026-12-18"  # à 8 h, la courbe de lundi n'est pas parue
    assert "EN RETARD" in ecb["mention"] and "délai normal" in ecb["mention"]


def test_breakeven_by_hand(fiche):
    # Coupon 0,10 au 15 avril ; règlement 21/12 + 2 jours TARGET = 23/12/2026 ; τ = 2305 j / 365,25.
    # Le prix à 1 % réel, comparé à 3 % nominal, donne 2 % brut. Indice de référence : poids 22/31 (23/12, sept-oct)
    # et 14/30 (15/04, janv-févr). b_sa = 2 − [ln S_ref(T) − ln S_ref(s)] / τ.
    tau = (pd.Timestamp("2033-04-15") - pd.Timestamp("2026-12-23")).days / 365.25
    start = SEASON[8] * 9 / 31 + SEASON[9] * 22 / 31
    end = SEASON[0] * 16 / 30 + SEASON[1] * 14 / 30
    assert row(fiche, I33, "points morts")["valeur"] == pytest.approx(2 - (end - start) / tau, abs=1e-6)
    assert row(fiche, I33, "saisonnalité")["valeur"] == pytest.approx(-100 * (end - start) / tau, abs=1e-4)
    assert row(fiche, "facteur de décembre")["valeur"] == pytest.approx(SEASON[11], abs=1e-6)
    assert row(fiche, "variation de décembre")["valeur"] == pytest.approx(SEASON[11] - SEASON[10], abs=1e-6)


def test_carry_by_hand():
    # Bund€i 2030, 0,50 %, vendredi 20/11/2026 à 98 : règlement 24/11, horizon 24/12, 30 jours.
    # Couru 0,5·223/365 puis 0,5·253/365. Ref(24/11) = 100 + 23/30 ; Ref(24/12) = 101 + 23/31.
    fix = pd.Series([100.0, 101.0, 102.0], index=pd.to_datetime(["2026-08-01", "2026-09-01", "2026-10-01"]))
    bp, prix, h = D.carry(I30, pd.Timestamp("2026-11-20"), 98.0, 2.4, fix)
    assert h == pd.Timestamp("2026-12-24")
    ratio = (101 + 23 / 31) / (100 + 23 / 30)
    paid = (98 + 0.5 * 223 / 365) * (1 + 0.024 * 30 / 360)
    assert prix == pytest.approx((98 + 0.5 * 253 / 365) * ratio - paid)

    def real_yield(dirty, days):  # flux 0,5 / 0,5 / 0,5 / 100,5 en avril 2027..2030, par dichotomie
        lo, hi = -0.5, 0.5
        for _ in range(60):
            y = (lo + hi) / 2
            pv = sum(c / (1 + y) ** (days / 365 + k) for k, c in enumerate((0.5, 0.5, 0.5, 100.5)))
            lo, hi = (y, hi) if pv > dirty else (lo, y)
        return y
    expected = 1e4 * (real_yield(paid / ratio, 112) - real_yield(98 + 0.5 * 223 / 365, 142))
    assert bp == pytest.approx(expected, abs=1e-6)


def test_carry_counts_a_coupon_paid_before_the_horizon():
    # Indice constant, financement nul : le portage en prix est le seul coupon couru du 24/03 au 26/04/2027 (le 24 est
    # un samedi). Période finie le 15/04/2027 : 365 jours ; la suivante : 366.
    fix = pd.Series(100.0, index=pd.date_range("2026-10-01", periods=8, freq="MS"))
    _, prix, h = D.carry(I30, pd.Timestamp("2027-03-22"), 98.0, 0.0, fix)
    s, coupon = pd.Timestamp("2027-03-24"), pd.Timestamp("2027-04-15")
    assert s < coupon < h
    assert prix == pytest.approx(0.5 * ((coupon - s).days / 365 + (h - coupon).days / 366))


@pytest.mark.parametrize("trade, s, h, coupon", [
    ("2021-03-29", "2021-03-31", "2021-04-30", 0.0),                       # anniversaire du 15/04/2021 : rien n'est payé
    ("2022-03-28", "2022-03-30", "2022-05-02", 0.1 * (1 + 63 / 365))])     # premier coupon, 428 jours
def test_carry_in_the_first_coupon_period(trade, s, h, coupon):
    # Bund€i 2033, jouissance 11/02/2021. Indice constant, financement à 10 % : un coupon faux déplace le portage.
    fix = pd.Series(100.0, index=pd.date_range("2020-10-01", "2022-04-01", freq="MS"))
    _, prix, horizon = D.carry(I33, pd.Timestamp(trade), 98.0, 10.0, fix)
    s, h = pd.Timestamp(s), pd.Timestamp(h)
    dated, turn, paid = (pd.Timestamp(d) for d in ("2021-02-11", "2021-04-15", "2022-04-15"))
    if coupon:
        at_s, at_h = 0.1 * (63 + (s - turn).days) / 365, 0.1 * (h - paid).days / 365
    else:
        at_s, at_h = 0.1 * (s - dated).days / 365, 0.1 * (h - dated).days / 365
    expected = 98 + at_h + coupon * (1 + 0.1 * (h - paid).days / 360) - (98 + at_s) * (1 + 0.1 * (h - s).days / 360)
    assert horizon == h and prix == pytest.approx(expected, abs=1e-9)


def test_stale_source_shows_the_alert_and_the_last_date(raw, fixings):
    old = {**raw, "linkers": raw["linkers"][raw["linkers"]["date"] <= "2026-12-16"]}
    t = D.sheet(MORNING, old, fixings)
    for bloc in ("points morts", "portage 1 mois", "saisonnalité"):
        r = row(t, I30, bloc)
        assert r["date"].date().isoformat() == "2026-12-16"
        assert "EN RETARD : dernière donnée 2026-12-16, attendue 2026-12-21" in r["mention"]
        assert "délai normal" not in r["mention"]
    old = {**raw, "estr": raw["estr"][raw["estr"]["date"] <= "2026-12-10"]}
    assert "€STR EN RETARD : dernière donnée 2026-12-10" in row(D.sheet(MORNING, old, fixings), I30, "portage 1 mois")["mention"]


def test_nothing_after_the_reference_date(raw, fixings, fiche, tmp_path):
    later = pd.date_range("2026-12-22", periods=5, freq=B._TARGET_DAY)
    curve = pd.DataFrame({"date": later, "B0": 9.0, "B1": 0.0, "B2": 0.0, "B3": 0.0, "T1": 1.0, "T2": 2.0})
    future = {"linkers": quotes(later, [I30, I33, I46], real=5.0), "bbk_sv": curve, "ecb_sv": curve,
              "estr": pd.DataFrame({"date": later, "value": 9.0})}
    # La courbe BCE et l'€STR de lundi existent dans `raw` : €STR paru à 8 h, courbe BCE seulement à 12 h.
    more = {k: pd.concat([raw[k], future[k]], ignore_index=True) for k in raw}
    more["ecb_sv"].loc[more["ecb_sv"]["date"] == "2026-12-21", "B0"] = 9.0
    csv = write_fixings(tmp_path / "f.csv", extra=[
        "HICPXT_EA,2026-12,2025=100,999,final,0,EUROSTAT,2027-01-19T10:00:00Z,x,x",
        "HICPXT_EA,2026-10,2025=100,999,revised,1,EUROSTAT,,x,x"])
    pd.testing.assert_frame_equal(D.sheet(MORNING, more, csv), fiche)


def test_missing_fixing_gives_an_empty_value_and_the_reason(raw, tmp_path):
    t = D.sheet(MORNING, raw, write_fixings(tmp_path / "nov.csv", drop=("2026-11",)))
    r = row(t, I30, "portage 1 mois")
    assert np.isnan(r["valeur"])
    assert "vide : fixing 2026-11 paru le 2026-12-17 mais absent" in r["mention"]
    assert "EN RETARD : fixing 2026-11" in row(t, "dernier HICPxT définitif, 2026-10")["mention"]
    # Octobre, dernier mois réputé connu : les piliers sont vides, les titres gardent une valeur qui le dit.
    t = D.sheet(MORNING, raw, write_fixings(tmp_path / "oct.csv", drop=("2026-10", "2026-11")))
    r = row(t, "pilier ZC synthétique 5 ans")
    assert np.isnan(r["valeur"]) and "vide : fixing 2026-10" in r["mention"]
    r = row(t, I30, "points morts")
    assert np.isfinite(r["valeur"]) and "saisonnalité sans ce mois : fixing 2026-10" in r["mention"]


def test_fixing_not_yet_published_is_not_used(tmp_path):
    # Au 16/12 au soir, novembre (paru le 18/12 dans ce fichier, prévu le 17/12 au calendrier) reste inconnu.
    t = D.sheet(D.parse_asof("2026-12-16"), make_raw("2026-12-16"), write_fixings(tmp_path / "f.csv"))
    r = row(t, I30, "portage 1 mois")
    assert np.isnan(r["valeur"]) and "pas encore publié (prévu le 2026-12-17)" in r["mention"]
    assert "2026-10" in row(t, "dernier HICPxT")["element"]
    assert row(t, "prochain définitif, 2026-11")["valeur"] == 1


def copy_without(text: str, path):
    path.write_text("".join(x for x in D.Z.FIXINGS.read_text().splitlines(keepends=True) if text not in x))
    return path


@pytest.mark.parametrize("asof, last", [("2026-03-23T09:00", "2026-03-20"), ("2026-02-26T10:00", "2026-02-25")])
def test_a_hole_in_the_fixings_is_an_error(asof, last, tmp_path, monkeypatch, capsys):
    path = copy_without(",2025-06,2015=100,", tmp_path / "f.csv")
    with pytest.raises(ValueError, match="2025-06"):
        D.sheet(D.parse_asof(asof), make_raw(last), path)
    monkeypatch.setattr(D, "load_raw", lambda asof, refresh: make_raw(last))
    monkeypatch.setattr(D.sheet, "__defaults__", (path, D.CALENDAR))
    assert D.main(["--asof", asof]) == 1
    out = capsys.readouterr()
    assert out.out == "" and "2025-06" in out.err


def test_the_vendored_copy_has_no_hole():
    fix = D.published_fixings(pd.Timestamp.now(D.PARIS))[0]
    assert list(fix.index) == list(pd.date_range(fix.index[0], fix.index[-1], freq="MS"))


def test_every_value_is_there_just_after_the_first_2026_fixing():
    t = D.sheet(D.parse_asof("2026-02-26T10:00"), make_raw("2026-02-25"))
    assert t["valeur"].notna().all() and t["element"].str.startswith("pilier").sum() == 4


def test_old_prices_read_the_fixings_across_the_base_change():
    r = row(D.sheet(D.parse_asof("2026-02-25T12:00"), make_raw("2026-01-21")), I30, "portage 1 mois")
    assert r["valeur"] == pytest.approx(-2.008626, abs=1e-6)
    assert "EN RETARD : dernière donnée 2026-01-21" in r["mention"]


def test_a_copy_with_only_the_2015_base_is_enough_before_2026(tmp_path):
    asof, data = D.parse_asof("2025-12-10T08:00"), make_raw("2025-12-09")
    path = copy_without(",2025=100,", tmp_path / "f.csv")
    pd.testing.assert_frame_equal(D.sheet(asof, data, path), D.sheet(asof, data))


def test_levels_do_not_read_a_future_fixing(tmp_path):
    asof = pd.Timestamp("2025-11-25 09:00", tz=D.PARIS)
    text = D.Z.FIXINGS.read_text()
    assert "HICPXT_EA,2025-12,2015=100,128.89," in text
    (tmp_path / "f.csv").write_text(text.replace("HICPXT_EA,2025-12,2015=100,128.89,", "HICPXT_EA,2025-12,2015=100,999,"))
    fix = D.published_fixings(asof)[0]
    pd.testing.assert_series_equal(D.published_fixings(asof, tmp_path / "f.csv")[0], fix)
    assert fix[pd.Timestamp("2025-10-01")] == 129.07  # base d'origine


def test_a_bare_date_stays_on_that_day(tmp_path):
    asof = D.parse_asof("2026-12-31")
    assert asof.date().isoformat() == "2026-12-31"
    assert asof < pd.Timestamp("2027-01-01", tz=D.PARIS) <= asof + pd.Timedelta(seconds=1)
    assert D.last_due(asof).date().isoformat() == "2026-12-30"  # le prix du 31 paraît à minuit, borne exclue
    # Novembre sans date de publication : réputé connu le 1er janvier, pas le 31 décembre.
    path = write_fixings(tmp_path / "f.csv")
    path.write_text(path.read_text().replace("2026-12-18T10:00:00Z", ""))
    t = D.sheet(asof, make_raw("2026-12-31"), path)
    assert row(t, "facteur de décembre")["valeur"] == pytest.approx(SEASON[11], abs=1e-6)
    assert "2026-10" in row(t, "dernier HICPxT")["element"]


def test_days_to_a_release_across_the_clock_change(tmp_path):
    t = D.sheet(pd.Timestamp("2026-03-28 08:00", tz=D.PARIS), make_raw("2026-03-27"))
    assert row(t, "prochain flash, 2026-03")["valeur"] == 3  # du 28 au 31 mars, heure d'été le 29


def test_fitted_curves_say_which_fixing_is_missing(raw, tmp_path):
    t = D.sheet(MORNING, raw, write_fixings(tmp_path / "f.csv", drop=("2026-10", "2026-11")))
    curves = t[t["element"].str.startswith("courbe ajustée")]
    assert len(curves) == 4
    assert curves["mention"].str.contains("saisonnalité sans ce mois : fixing 2026-10").all()


def test_ecb_rows_in_any_order(raw, fixings, fiche):
    pd.testing.assert_frame_equal(D.sheet(MORNING, {**raw, "ecb_sv": raw["ecb_sv"][::-1]}, fixings), fiche)


def test_no_common_ecb_day_is_printed_empty(raw, monkeypatch, capsys):
    none = {**raw, "ecb_sv": raw["ecb_sv"].assign(date=pd.Timestamp("2020-01-02")).head(1)}
    monkeypatch.setattr(D, "load_raw", lambda asof, refresh: none)
    assert D.main(["--asof", "2026-12-22T08:00"]) == 0
    assert "vide : aucune date commune" in capsys.readouterr().out


@pytest.mark.parametrize("asof, bbk, ecb, estr", [
    ("2026-12-23T00:08", "2026-12-22", "2026-12-21", "2026-12-21"),
    ("2026-12-23T08:00", "2026-12-22", "2026-12-21", "2026-12-22"),
    ("2026-12-23T12:00", "2026-12-22", "2026-12-22", "2026-12-22"),
    ("2026-12-26T15:00", "2026-12-24", "2026-12-23", "2026-12-23"),  # 25, 26 et 27 : TARGET fermé, rien ne paraît
])
def test_last_due_follows_each_publication_hour(asof, bbk, ecb, estr):
    got = [D.last_due(D.parse_asof(asof), D.HOUR[k]).date().isoformat() for k in ("bbk_sv", "ecb_sv", "estr")]
    assert got == [bbk, ecb, estr]


def test_asof_needs_a_timezone(raw):
    with pytest.raises(ValueError, match="fuseau"):
        D.sheet(pd.Timestamp("2026-12-22"), raw)


def test_unreachable_source_keeps_its_cache(tmp_path, monkeypatch, capsys):
    def down(*a, **k):
        raise requests.ConnectionError
    monkeypatch.setattr(B, "_get", down)
    monkeypatch.setattr(D, "FILES", {"estr": tmp_path / "estr.parquet"})
    with pytest.raises(RuntimeError, match="ni cache"):
        D.load_raw(asof=MORNING)
    pd.DataFrame({"date": [pd.Timestamp("2026-12-21")], "value": [2.4]}).to_parquet(tmp_path / "estr.parquet")
    assert len(D.load_raw(asof=D.parse_asof("2026-12-23T13:15"), refresh=True)["estr"]) == 1
    assert "cache conservé" in capsys.readouterr().err


NOV, OCT = pd.Timestamp("2026-11-01"), pd.Timestamp("2026-10-01")


@pytest.mark.parametrize("published, day, month", [
    ("2026-12-17T10:00:00Z", "2026-12-16", OCT),
    ("2026-12-17T10:00:00Z", "2026-12-17", OCT),  # jour de parution : prix relevé à une heure inconnue
    ("2026-12-17T10:00:00Z", "2026-12-18", NOV),
    ("2026-12-18T10:00:00Z", "2026-12-18", OCT),
    ("2026-12-18T10:00:00Z", "2026-12-21", NOV),  # week-end entre les deux
    ("2026-12-24T10:00:00Z", "2026-12-24", OCT),
    ("2026-12-24T10:00:00Z", "2026-12-28", NOV),  # Noël puis week-end
    ("", "2026-12-31", OCT),  # sans date : 1er de m+2
    ("", "2027-01-04", NOV),
    ("2026-12-17T10:00:00Z", "2027-01-04", NOV),  # les deux règles se rejoignent
    ("2027-01-05T10:00:00Z", "2027-01-05", OCT),  # parution après le 1er de m+2 : pas d'avance non plus
    ("2027-01-05T10:00:00Z", "2027-01-06", NOV),
])
def test_a_fixing_counts_from_the_target_day_after_its_release(published, day, month, tmp_path):
    path = write_fixings(tmp_path / "f.csv")
    path.write_text(path.read_text().replace("2026-12-18T10:00:00Z", published))
    origin = D.published_fixings(D.parse_asof("2027-01-07"), path)[1]
    assert D.known_month(pd.Timestamp(day), origin) == month


def test_a_missing_fixing_stays_the_expected_month(tmp_path):
    origin = D.published_fixings(MORNING, write_fixings(tmp_path / "f.csv", drop=("2026-10", "2026-11")))[1]
    assert D.known_month(pd.Timestamp("2026-12-21"), origin) == OCT


def bump_november(path, factor=1.01):
    """Novembre hors du profil saisonnier : les deux règles donnent des niveaux différents."""
    lines = path.read_text().splitlines()
    for k, x in enumerate(lines):
        c = x.split(",")
        if c[1] == "2026-11":
            lines[k] = ",".join([*c[:3], f"{float(c[3]) * factor:.10f}", *c[4:]])
    path.write_text("\n".join(lines) + "\n")
    return path


def test_levels_use_the_new_fixing_and_the_signal_does_not(raw, fixings, fiche, tmp_path):
    t = D.sheet(MORNING, raw, bump_november(write_fixings(tmp_path / "f.csv")))
    moved = ~np.isclose(t["valeur"], fiche["valeur"], rtol=0, atol=1e-9)
    levels = t["element"].str.contains("DE000|courbe ajustée 10 ans$|pilier") & t["bloc"].isin(["points morts", "saisonnalité"])
    assert moved[levels].all()
    assert not moved[t["element"].str.contains("nominal BCE")].any()  # prix du vendredi 18, jour de la parution
    assert "jusqu'à 2026-11" in row(t, "facteur de décembre")["mention"]
    pd.testing.assert_series_equal(t["z"], fiche["z"])
    pd.testing.assert_series_equal(t["signal"], fiche["signal"])


def test_pillars_keep_their_base_month_when_the_last_fixing_is_newer(raw, fixings, tmp_path):
    fix, origin = D.published_fixings(MORNING, fixings)
    cp = pd.DataFrame({"date": [pd.Timestamp("2026-12-21")], **{p: [2.0] for p in D.Z.PILLARS}, "lo": [3.0], "hi": [20.0]})
    # Profil saisonnier parfait : un mois de plus ne change ni la saisonnalité, ni les indices, ni le portage.
    new = D.Z.build(cp, fix, known=lambda d: D.known_month(d, origin))
    pd.testing.assert_frame_equal(new, D.Z.build(cp, fix), rtol=1e-9)


def test_a_bond_says_when_its_level_and_signal_use_different_months(fiche, fixings):
    said = fiche["mention"].str.contains("signal avec")
    assert list(fiche.loc[said, "bloc"]) == ["points morts"] * 3 and fiche.loc[said, "element"].str.startswith("Bund€i").all()
    for asof, last in (("2026-12-18T10:30", "2026-12-17"), ("2026-12-18T12:00", "2026-12-17"), ("2027-01-06T08:00", "2027-01-05")):
        t = D.sheet(D.parse_asof(asof), make_raw(last), fixings)
        assert not t["mention"].str.contains("signal avec").any(), asof


def test_a_late_fixing_does_not_reach_the_signal_of_its_release_day(tmp_path):
    d, data = pd.Timestamp("2027-01-05"), make_raw("2027-01-05")
    lk = data["linkers"]
    data["linkers"] = pd.concat([lk[(lk["date"] != d) | (lk["isin"] != I30)], quotes([d], [I30], real=0.98)], ignore_index=True)
    path = write_fixings(tmp_path / "f.csv")
    path.write_text(path.read_text().replace("2026-12-18T10:00:00Z", "2027-01-05T10:00:00Z"))
    asof = D.parse_asof("2027-01-06T08:00")
    cols, before = ["element", "date", "valeur", "z", "signal"], D.sheet(asof, data, path)
    after = D.sheet(asof, data, bump_november(path))
    bonds = before["element"].str.startswith("Bund€i") & (before["bloc"] == "points morts")
    assert bonds.sum() == 3 and before.loc[bonds, "z"].notna().all()
    pd.testing.assert_frame_equal(after.loc[bonds, cols], before.loc[bonds, cols])


def test_lambda_is_estimated_with_the_cautious_rule_on_the_day_shown(monkeypatch):
    d, data, calls = pd.Timestamp("2025-09-23"), make_raw("2025-09-23"), []
    data["linkers"] = pd.concat([quotes([d], [i], r) for i, r in zip((I26, I30, I33, I46), (1.10, 1.15, 1.19, 1.25))])
    build_ns = B.build_ns

    def spy(raw, *a, **k):
        out = build_ns(raw, *a, **k)
        calls.append((raw, out[2]["lam"]))
        return out
    monkeypatch.setattr(B, "build_ns", spy)
    D.sheet(D.parse_asof("2025-09-24T13:00"), data)
    used, lam = calls[0]
    # λ recalculé ici : l'optimiseur ne donne pas les mêmes décimales sur toutes les machines.
    cautious, shown = (B.prefit_lambda(B._ns_day_inputs(used, lambda _, m=m: pd.Timestamp(m)))["lam"].iloc[-1]
                       for m in ("2025-07-01", "2025-08-01"))
    assert lam == pytest.approx(cautious, abs=1e-9)
    assert abs(cautious - shown) > 0.01


UNCHECKED = "prix non contrôlé : rendement publié absent"


def without(raw, item, day="2026-12-21"):
    lk = raw["linkers"]
    return {**raw, "linkers": lk[(lk["date"] != day) | ~lk["item"].isin([item] if isinstance(item, str) else item)]}


def test_a_day_without_published_yields_keeps_its_values(raw, fixings):
    asof = D.parse_asof("2026-12-22T13:00")
    t, full = D.sheet(asof, without(raw, "REN"), fixings), D.sheet(asof, raw, fixings)
    pd.testing.assert_frame_equal(t.drop(columns="mention"), full.drop(columns="mention"))
    said = t["mention"].str.contains(UNCHECKED)
    assert said.equals(t["bloc"].isin(["points morts", "portage 1 mois"]))
    assert not full["mention"].str.contains(UNCHECKED).any()


def no_yield(raw, isin, day="2026-12-21"):
    lk = raw["linkers"]
    return {**raw, "linkers": lk[(lk["date"] != day) | (lk["isin"] != isin) | (lk["item"] != "REN")]}


def flagged(t) -> dict[str, set]:
    g = t[t["mention"].str.contains(UNCHECKED)]
    return {b: set(x["element"]) for b, x in g.groupby("bloc")}


@pytest.mark.parametrize("isin, year, pillars", [(I30, 2030, (1, 2, 5)), (I33, 2033, (5, 10)), (I46, 2046, (10,))])
def test_an_unchecked_price_is_named_where_it_is_read(isin, year, pillars, raw, fixings):
    bond = f"Bund€i {year} {isin}"
    # À 8 h, la courbe au nominal BCE date du 18 : ses prix sont contrôlés.
    assert flagged(D.sheet(MORNING, no_yield(raw, isin), fixings)) == {
        "points morts": {bond, "courbe ajustée 5 ans", "courbe ajustée 10 ans", *(f"pilier ZC synthétique {p} ans" for p in pillars)},
        "portage 1 mois": {bond}}


def test_an_empty_value_only_gives_its_reason(raw, fixings):
    lk = raw["linkers"]
    two = {**no_yield({**raw, "linkers": lk[lk["isin"] != I33]}, I30), "estr": raw["estr"].head(0)}
    t = D.sheet(MORNING, two, fixings)  # deux titres : pas de courbe ajustée ; pas d'€STR : pas de portage
    empty = t["element"].str.startswith("courbe ajustée") | (t["bloc"] == "portage 1 mois")
    assert t.loc[empty, "valeur"].isna().all() and t.loc[empty, "mention"].str.contains("vide : ").all()
    assert flagged(t) == {"points morts": {f"Bund€i 2030 {I30}", *(f"pilier ZC synthétique {p} ans" for p in D.Z.PILLARS)}}


def test_a_bond_too_short_for_the_curves_does_not_flag_them(fixings):
    data, d = make_raw("2025-12-09"), pd.Timestamp("2025-12-09")
    short = quotes([d], [I26])  # moins de 6 mois à courir
    data["linkers"] = pd.concat([data["linkers"], short[short["item"] == "KCP"]], ignore_index=True)
    assert flagged(D.sheet(D.parse_asof("2025-12-10T13:00"), data, fixings)) == {}


def test_an_inconsistent_quote_is_still_excluded(raw, fixings):
    lk = raw["linkers"].copy()
    lk.loc[(lk["date"] == "2026-12-21") & (lk["isin"] == I30) & (lk["item"] == "REN"), "value"] += 1
    t = D.sheet(MORNING, {**raw, "linkers": lk}, fixings)
    assert row(t, I30, "points morts")["date"].date().isoformat() == "2026-12-18"
    assert not t["mention"].str.contains(UNCHECKED).any()


def test_a_day_without_prices_is_a_day_without_quotes(raw, fixings):
    asof = D.parse_asof("2026-12-22T13:00")
    t = D.sheet(asof, without(raw, "KCP"), fixings)
    assert len(t) == 23 and row(t, I30, "points morts")["date"].date().isoformat() == "2026-12-18"
    pd.testing.assert_frame_equal(t, D.sheet(asof, without(raw, ["KCP", "REN"]), fixings))


@pytest.mark.parametrize("item", ["REN", "KCP", ["KCP", "REN"]])
def test_the_displayed_rule_accepts_an_incomplete_day(item, raw, fixings):
    fix = D.published_fixings(MORNING, fixings)[0]
    data = {**without(raw, item), "hicpxt": pd.DataFrame({"month": fix.index, "hicpxt": fix.to_numpy()})}
    day = pd.DatetimeIndex(["2026-12-21"])
    out = B.build_ns(data, day, verbose=False, known_out=B.last_known_month)[0]
    pd.testing.assert_frame_equal(out, B.build_ns(data, day, verbose=False)[0])
    assert out["be_ns"].isna().all() == (item != "REN")


def test_before_eleven_on_the_release_day_the_fixing_is_unknown(tmp_path):
    asof, data = D.parse_asof("2026-12-18T10:59"), make_raw("2026-12-17")
    t = D.sheet(asof, data, write_fixings(tmp_path / "a.csv"))
    assert "2026-10" in row(t, "dernier HICPxT")["element"]
    pd.testing.assert_frame_equal(D.sheet(asof, data, bump_november(write_fixings(tmp_path / "b.csv"), 5)), t)


def test_pillar_note_uses_the_last_day_with_complete_levels(raw, fixings, monkeypatch):
    bond_level = B.bond_level

    def missing_level(data, known):
        levels = bond_level(data, known)
        levels.loc[(levels["date"] == "2026-12-21") & (levels["isin"] == I30), "b_sa"] = np.nan
        return levels

    monkeypatch.setattr(B, "bond_level", missing_level)
    pillar = row(D.sheet(MORNING, no_yield(raw, I30), fixings), "pilier ZC synthétique 2 ans")
    assert pillar["date"] == pd.Timestamp("2026-12-18", tz=D.PARIS)
    assert np.isfinite(pillar["valeur"])
    assert UNCHECKED not in pillar["mention"]


# ---------------------------------------------------------------- portage au changement de base du 02/03/2026
def published_ratios() -> pd.Series:
    """Coefficients d'indexation publiés par la Finanzagentur, par (isin, date) ; la même valeur dans les deux bases le 01/03/2026."""
    g = pd.concat([pd.read_csv(p, parse_dates=["date"]) for p in sorted((D.Z.VENDOR / "iice" / "golden").rglob("*.csv"))])
    return g[g["quantity"] == "index_ratio"].groupby(["instrument_id", "date"])["expected"].first()


def settle_and_horizon(trade: pd.Timestamp) -> tuple[pd.Timestamp, pd.Timestamp]:
    s = B._settle(trade)
    return s, B._TARGET_DAY.rollforward(s + pd.DateOffset(months=1))


@pytest.mark.parametrize("first, last, coupons", [
    ("2026-01-02", "2026-01-23", 0),    # règlement et horizon avant le 02/03
    ("2026-01-26", "2026-02-25", 0),    # à cheval
    ("2026-02-26", "2026-11-26", 20),   # règlement à partir du 02/03 ; coupon du 15/04 entre règlement et horizon
])
def test_carry_indexation_matches_the_published_ratios(first, last, coupons):
    published = published_ratios()
    new, old = D.issuer_fixings(D.published_fixings(MORNING)[1], MORNING)
    rebased, coupon = pd.Timestamp("2026-03-02"), pd.Timestamp("2026-04-15")
    gaps, n_coupons = {}, 0
    for trade in pd.date_range(first, last, freq=B._TARGET_DAY):
        s, h = settle_and_horizon(trade)
        assert ((s < rebased), (h < rebased)) == {"2026-01-02": (True, True), "2026-01-26": (True, False), "2026-02-26": (False, False)}[first]
        for isin in (I30, I33, I46):
            # Financement nul : prix = (P + AI(h))·R(h) + coupon·R(15/04) − (P + AI(s)). Deux prix P donnent R(h), puis R(15/04).
            low, high = (D.carry(isin, trade, p, 0.0, new, old)[1] for p in (90.0, 110.0))
            at_h = 1 + (high - low) / 20
            gaps[isin, trade, "horizon"] = at_h - published[isin, h] / published[isin, s]
            paid = low - (90 + B._bond_cf(isin, h)[2]) * at_h + 90 + B._bond_cf(isin, s)[2]
            if s < coupon <= h:
                n_coupons += 1
                gaps[isin, trade, "coupon"] = paid / B.BONDS[isin]["coupon"] - published[isin, coupon] / published[isin, s]
            else:
                assert paid == pytest.approx(0, abs=1e-9)
    bad = {k: v for k, v in gaps.items() if abs(v) > 2e-5}
    assert not bad, f"{len(bad)} écarts sur {len(gaps)}, au plus {max(map(abs, bad.values())):.1e}"
    assert n_coupons == 3 * coupons


@pytest.mark.parametrize("asof, last", [("2026-02-26T09:00", "2026-02-25"), ("2026-03-19T09:00", "2026-03-18")])
def test_sheet_carry_follows_the_published_ratios(asof, last):
    data, trade, published = make_raw(last), pd.Timestamp(last), published_ratios()
    s, h = settle_and_horizon(trade)
    r = row(D.sheet(D.parse_asof(asof), data), I30, "portage 1 mois")
    p = data["linkers"].query("item == 'KCP' and isin == @I30 and date == @trade")["value"].iloc[0]
    paid = (p + B._bond_cf(I30, s)[2]) * (1 + 0.024 * (h - s).days / 360)
    expected = (p + B._bond_cf(I30, h)[2]) * published[I30, h] / published[I30, s] - paid
    coupon = pd.Timestamp("2026-04-15")
    if s < coupon <= h:
        expected += 0.5 * published[I30, coupon] / published[I30, s] * (1 + 0.024 * (h - coupon).days / 360)
    # 2e-5 d'indexation sur 100 de nominal, plus l'arrondi d'affichage.
    assert float(r["mention"].split("en prix ")[1].split(",")[0]) == pytest.approx(expected, abs=0.0025)


def test_carry_waits_for_the_first_fixing_in_the_new_base():
    # Janvier 2026 paraît le 25/02 à 11 h ; règlement 26/02, horizon 26/03, qui lit décembre et janvier en base 2025.
    data = make_raw("2026-02-24")
    before, after = (row(D.sheet(D.parse_asof(f"2026-02-25T{hour}"), data), I30, "portage 1 mois") for hour in ("10:59", "11:00"))
    assert np.isnan(before["valeur"]) and "vide : fixing 2026-01 pas encore publié" in before["mention"]
    assert np.isfinite(after["valeur"])


@pytest.mark.parametrize("trade, on_main", [("2026-01-21", -2.048548), ("2026-11-20", None)])
def test_carry_with_one_series_in_one_base_is_unchanged(trade, on_main):
    # Cinq arguments : avant le raccord (mois lus : octobre à décembre 2025) ou après, la série n'a qu'une base.
    d = pd.Timestamp(trade)
    asof = (d + B._TARGET_DAY + pd.Timedelta(hours=9)).tz_localize(D.PARIS) if on_main else MORNING
    fix, origin = D.published_fixings(asof)
    got = D.carry(I30, d, 98.0, 2.4, fix)
    if on_main:
        assert got[0] == pytest.approx(on_main, abs=1e-6)
    assert got[:2] == pytest.approx(D.carry(I30, d, 98.0, 2.4, *D.issuer_fixings(origin, asof))[:2], abs=1e-9)


@pytest.mark.parametrize("trade", ["2026-01-26", "2026-02-25", "2026-02-26", "2026-03-18", "2026-03-27"])
def test_carry_refuses_one_series_across_the_join(trade):
    fix = D.published_fixings(MORNING)[0]
    with pytest.raises(ValueError, match="issuer_fixings"):
        D.carry(I30, pd.Timestamp(trade), 98.0, 2.4, fix)
    with pytest.raises(KeyError):  # un fixing absent reste une KeyError(mois)
        D.carry(I30, pd.Timestamp(trade), 98.0, 2.4, fix[:"2025-12"])


def december_in_the_new_base(path, value="100.61", published_on=""):
    line = "HICPXT_EA,2025-12,2025=100,{},final,0,EUROSTAT,{},"
    text = D.Z.FIXINGS.read_text()
    assert text.count(line.format("100.61", "")) == 1
    path.write_text(text.replace(line.format("100.61", ""), line.format(value, published_on)))
    return path


def test_carry_waits_for_the_release_of_december_in_the_new_base(tmp_path):
    path = december_in_the_new_base(tmp_path / "f.csv", published_on="2026-02-25T11:00:00Z")  # midi à Paris
    data = make_raw("2026-02-24")
    early, noon = (row(D.sheet(D.parse_asof(f"2026-02-25T{h}"), data, path), I30, "portage 1 mois") for h in ("11:00", "12:00"))
    assert np.isnan(early["valeur"]) and "vide : fixing 2025-12 indisponible dans la base de l'émetteur" in early["mention"]
    assert np.isfinite(noon["valeur"])


def test_carry_is_empty_when_december_has_no_value_in_the_new_base(tmp_path):
    path = december_in_the_new_base(tmp_path / "f.csv", value="")
    r = row(D.sheet(D.parse_asof("2026-02-26T09:00"), make_raw("2026-02-25"), path), I30, "portage 1 mois")
    assert np.isnan(r["valeur"]) and "vide : fixing 2025-12 indisponible dans la base de l'émetteur" in r["mention"]
