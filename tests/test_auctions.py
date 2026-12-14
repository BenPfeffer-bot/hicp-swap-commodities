"""Adjudications DE (XLSX Finanzagentur) et ES (fiches HTML Tesoro) sur fixtures jouets, et concession Bund."""
import io
from datetime import datetime

import numpy as np
import openpyxl
import pandas as pd
import pytest

from src import auctions as A
from src import bund_rv as R

HEAD = [{2: "ISIN", 7: "Issuance", 11: "Competi-", 12: "Non-", 13: "Allotted", 14: "Lowest", 15: "Weighted",
         17: "Retention", 18: "Bid-to-", 20: "Bid / Offer"},
        {0: "No.", 1: "Date", 3: "Bond1", 4: "Coupon", 5: "Maturity", 6: "Maturity-", 7: "volume", 8: "Type2",
         9: "Issuance", 10: "Bids", 11: "tive Bids", 12: "competi-", 13: "Volumes", 14: "accepted", 15: "Average",
         16: "Average", 17: "Quote", 18: "Cover-", 19: "Retention /"},
        {6: "segment", 7: "(€ m)", 9: "process6", 10: "(€ m)", 11: "(€ m)", 12: "tive Bids", 13: "(€ m)", 14: "Price",
         15: "Price3", 16: "Yield (%)4", 17: "(€ m)", 18: "Ratio5", 19: "Percentage"},
        {12: "(€ m)"}]
BUND = [114, datetime(2026, 11, 25), "DE000BU2Z072", "Bund", 0.03, datetime(2036, 8, 15), "10 Y", 5000, "R", "Auc",
        5180, 3652, 1528, 3820.8, 98.18, 98.19, 3.22, 1179.2, 1.4, 0.23584, 1.036]
OH = [None, datetime(2026, 7, 1), "DE0001102614", "Bund", 0.018, datetime(2053, 8, 15), "30 Y", 1000, "R", "OH",
      None, None, None, None, None, None, None, 1000, None, 1, None]
BUBILL = [113, datetime(2026, 11, 23), "DE000BU0E394", "Bubill", None, datetime(2027, 3, 17), "12 M", 3000, "R", "M-A",
          5936, 5021, 915, 2621, 99.14039, 99.14467, 2.773, 379, 2.3, 0.126, 1.98]
USD = [None, datetime(2006, 1, 1), "DE0001030500", "USD-Bond", 0.025, datetime(2009, 1, 1), "3 Y", 4000, "N", "Syn"]


def de_xlsx(head=HEAD, rows=(BUND, OH, BUBILL, USD)) -> bytes:
    ws = (wb := openpyxl.Workbook()).active
    lines = [{0: "Auction Results since 1999"}, {}, *head, *[dict(enumerate(r)) for r in rows], {},
             {0: "Sources: Federal Republic of Germany - Finance Agency"}, {0: 1, 1: "Bund = Federal bond"}]
    for i, line in enumerate(lines, 3):
        for j, v in line.items():
            if v is not None:
                ws.cell(i, j + 1, v)
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def test_parse_de_keeps_isin_rows_in_percent_and_berlin_noon_utc():
    w = A.parse_de(de_xlsx(), retrieved_at=pd.Timestamp("2026-12-13 20:00", tz="UTC")).set_index("isin")
    assert list(w.index) == ["DE000BU2Z072", "DE0001102614", "DE000BU0E394"]  # USD-Bond et notes écartés
    b = w.loc["DE000BU2Z072"]
    assert (b["office"], b["instrument"], b["procedure"], b["new_or_reopening"]) == ("de", "bund", "Auc", "R")
    assert b["coupon"] == pytest.approx(3.0) and b["maturity"] == pd.Timestamp("2036-08-15")
    assert (b["offered_eur_m"], b["bid_eur_m"], b["allotted_eur_m"], b["retained_eur_m"]) == (5000, 5180, 3820.8, 1179.2)
    assert (b["low_price"], b["avg_price"], b["avg_yield"], b["bid_to_cover"]) == (98.18, 98.19, 3.22, 1.4)
    assert b["noncomp_eur_m"] == 1528 and np.isnan(b["stop_yield"])
    assert b["available_at"] == pd.Timestamp("2026-11-25 11:00", tz="UTC")  # 12:00 CET
    assert w.loc["DE0001102614", "available_at"] == pd.Timestamp("2026-07-01 10:00", tz="UTC")  # 12:00 CEST
    assert np.isnan(w.loc["DE000BU0E394", "coupon"]) and w.loc["DE000BU0E394", "label"] == "DE000BU0E394"
    assert (w["source_url"] == A.DE_URL).all() and (w["retrieved_at"] == pd.Timestamp("2026-12-13 20:00", tz="UTC")).all()


def test_parse_de_refuses_a_moved_column():
    head = [{**HEAD[0], 14: "Highest"}, *HEAD[1:]]
    with pytest.raises(ValueError, match="low_price"):
        A.parse_de(de_xlsx(head), retrieved_at=pd.Timestamp("2026-12-13", tz="UTC"))


@pytest.mark.parametrize("s, v", [("3.898,69", 3898.69), ("98,23", 98.23), ("336.93", 336.93), ("0.00", 0.0),
                                  ("199.835,00", 199835.0), ("1,186.63", 1186.63), ("12", 12.0), ("-0,123", -0.123)])
def test_es_number_reads_both_decimal_marks(s, v):
    assert A.es_number(s) == pytest.approx(v)


@pytest.mark.parametrize("s", ["[1]", "-", "", "n.d."])
def test_es_number_blank_is_nan(s):
    assert np.isnan(A.es_number(s))


BONO = [("Term", "5 AÑOS"), ("Coupon", "B 2.35%"), ("Auction date", "12/10/2026"), ("Maturity date", "03/30/2029"),
        ("Settlement date", "12/15/2026"), ("Nominal bid amount", "3.898,69"), ("Nominal allotted amount", "1.783,32"),
        ("Nominal allotted amount (2nd round)", "[1]"), ("Stop-out price", "98,23"),
        ("Tipo de interés marginal", "3,147"), ("Weighted average price (excoupon)", "98,35"),
        ("Weighted average price", "100,02"), ("Weighted average rate", "3,091"),
        ("Non-competitive bids (nominal)", "13,00"), ("Cover ratio", "2,19"), ("Previous stop-out rate", "3,315")]
LETRA = [("Term", "3 MESES"), ("Auction date", "07/09/2026"), ("Maturity date", "10/05/2026"),
         ("Nominal bid amount", "1.935,43"), ("Nominal allotted amount", "795,23"), ("Stop-out price", "99,367"),
         ("Stop-out rate", "2,732"), ("Weighted average price", "99,369"), ("Weighted average rate", "2,723"),
         ("Non-competitive bids (nominal)", "127,34"), ("Cover ratio", "2,43")]


def page(pairs) -> str:
    return "<html><body><table>" + "".join(f"<tr><th>{k}</th><td> {v} </td></tr>" for k, v in pairs) + "</table></body></html>"


def es_raw(entries) -> pd.DataFrame:
    return pd.DataFrame([(i, t, f"u{i}", pd.Timestamp("2026-12-13 20:00", tz="UTC"), k, v)
                         for i, t, pairs in entries for k, v in A.parse_es_entry(page(pairs))], columns=A.ES_RAW_COLS)


def test_parse_es_entry_reads_label_value_pairs():
    assert A.parse_es_entry(page(BONO[:2])) == [("Term", "5 AÑOS"), ("Coupon", "B 2.35%")]


def test_parse_es_bond_and_bill_with_madrid_1pm_utc():
    w = A.parse_es(es_raw([(305299, "BONOS", BONO), (304376, "LETRAS", LETRA)])).set_index("label")
    b = w.loc["20290330_2.35"]
    assert (b["office"], b["instrument"], b["coupon"], b["maturity"]) == ("es", "bono", 2.35, pd.Timestamp("2029-03-30"))
    assert b["date"] == pd.Timestamp("2026-12-10") and np.isnan(b["isin"]) and np.isnan(b["offered_eur_m"])
    assert (b["bid_eur_m"], b["allotted_eur_m"], b["noncomp_eur_m"], b["bid_to_cover"]) == (3898.69, 1783.32, 13.0, 2.19)
    assert (b["avg_price"], b["low_price"], b["avg_yield"], b["stop_yield"]) == (98.35, 98.23, 3.091, 3.147)  # ex-coupon
    assert b["available_at"] == pd.Timestamp("2026-12-10 12:00", tz="UTC")  # 13:00 CET
    bill = w.loc["20261005"]
    assert bill["instrument"] == "letra" and np.isnan(bill["coupon"]) and bill["avg_price"] == 99.369
    assert bill["stop_yield"] == 2.732 and bill["available_at"] == pd.Timestamp("2026-07-09 11:00", tz="UTC")  # CEST
    assert b["source_url"] == "u305299"
    for text, coupon in (("O  2,15% (TM 10y 3m)", 2.15), ("GOVERNMENT BOND 5.15% (T10 10 years)", 5.15), ("O €i 1", 1.0)):
        assert A.parse_es(es_raw([(1, "OBLIGACIONES", [*BONO[:1], ("Coupon", text), *BONO[2:]])]))["coupon"][0] == coupon
    raw = es_raw([(305299, "BONOS", BONO)])
    late = raw.assign(retrieved_at=raw["retrieved_at"] + pd.to_timedelta(range(len(raw)), unit="ms"))
    assert A.parse_es(late)["retrieved_at"].tolist() == [raw["retrieved_at"].iloc[0]]  # une fiche, une ligne
    twice = es_raw([(1, "BONOS", BONO), (2, "BONOS", BONO), (3, "BONOS", [*BONO[:-2], ("Cover ratio", "9,99")])])
    assert A.parse_es(twice)["source_url"].tolist() == ["u1", "u3"]  # doublon identique retiré, l'autre gardé
    with pytest.raises(ValueError, match="doublons"):
        A.observations(A.parse_es(twice))
    with pytest.raises(ValueError, match="montant ambigu"):
        A.parse_es(es_raw([(4, "BONOS", [*BONO[:5], ("Nominal bid amount", "1.500"), *BONO[6:]])]))
    ok = es_raw([(5, "BONOS", [*BONO[:13], ("Non-competitive bids (nominal)", "0,002"), *BONO[14:]])])
    assert A.parse_es(ok)["noncomp_eur_m"][0] == pytest.approx(0.002)  # virgule décimale : pas ambigu


LISTING = ('<a href="https://x/r?p_p_id=P&amp;{p}entryId=305299&amp;{p}type=BONOS">a</a>'
           '<a href="https://x/r?p_p_id=P&amp;{p}entryId=305299&amp;{p}type=BONOS">a</a>'
           '<a href="https://x/r?p_p_id=P&amp;{p}entryId=304376&amp;{p}type=LETRAS">b</a>'
           '<a href="https://x/r?p_p_id=P&amp;{p}cur=2&amp;{p}type=">2</a>').format(p=A.ES_PORTLET)


def test_es_listing_reads_entry_ids_and_types_once():
    assert A.es_listing(LISTING) == [(305299, "BONOS"), (304376, "LETRAS")]


def test_fetch_es_pages_until_empty_and_skips_known_entries():
    pages = {A.es_url(cur=1): LISTING, A.es_url(cur=2): LISTING.replace("305299", "1").replace("304376", "2"),
             A.es_url(cur=3): "<html>rien</html>", A.es_url(entryId=304376, type="LETRAS"): page(LETRA),
             A.es_url(entryId=1, type="BONOS"): page(BONO), A.es_url(entryId=2, type="LETRAS"): page(LETRA)}
    seen = []
    got = pd.concat(A.fetch_es(lambda u: seen.append(u) or pages[u], known={305299}))
    assert A.es_url(entryId=305299, type="BONOS") not in seen and seen[-1] == A.es_url(cur=3)
    assert sorted(got["entry_id"].unique()) == [1, 2, 304376] and list(got.columns) == A.ES_RAW_COLS


def test_observations_long_rows_with_tail_and_unique_key():
    w = pd.concat([A.parse_de(de_xlsx(), retrieved_at=pd.Timestamp("2026-12-13", tz="UTC")),
                   A.parse_es(es_raw([(305299, "BONOS", BONO)]))], ignore_index=True)
    obs = A.observations(w)
    s = obs.set_index("series_id")
    assert s.loc["auction_de_DE000BU2Z072_bid_to_cover", "value"] == 1.4
    assert s.loc["auction_de_DE000BU2Z072_tail_price", "value"] == pytest.approx(0.01)
    assert s.loc["auction_es_20290330_2.35_tail_price", "value"] == pytest.approx(0.12)
    assert s.loc["auction_es_20290330_2.35_tail_price", "available_at"] == pd.Timestamp("2026-12-10 12:00", tz="UTC")
    assert "auction_de_DE0001102614_bid_eur_m" not in s.index  # NaN non stockés
    assert obs["value"].notna().all() and str(obs["available_at"].dt.tz) == "UTC"
    with pytest.raises(ValueError, match="doublons"):
        A.observations(pd.concat([w, w.iloc[:1]]))


def panel_for(isin, dates, resid):
    return pd.DataFrame({"date": dates, "isin": isin, "resid_bp": resid})


def test_concession_and_recovery_on_valid_quotes_of_the_same_isin():
    obs = A.observations(A.parse_de(de_xlsx(rows=(BUND, OH, BUBILL)), retrieved_at=pd.Timestamp("2026-12-13", tz="UTC")))
    ev = A.events(obs)
    assert list(ev["isin"]) == ["DE000BU2Z072"]  # OH et Bubill hors protocole
    e = ev.iloc[0]
    assert e["bid_offer"] == pytest.approx(5180 / 5000) and e["retained_share"] == pytest.approx(1179.2 / 5000)
    assert e["tail_bp"] == pytest.approx(0.01 / R._dv01(3.0, pd.Timestamp("2036-08-15"), pd.Timestamp("2026-11-25"), 3.22))
    days = pd.bdate_range(end="2026-12-09", periods=20)
    t = days.get_loc(pd.Timestamp("2026-11-25"))
    resid = np.arange(20, dtype=float) ** 2
    resid[t - 3] = np.nan  # cotation rejetée : T−5 recule d'un jour
    got = A.concession(ev, pd.concat([panel_for("DE000BU2Z072", days, resid), panel_for("OTHER", days, 0.0)]))
    assert got["concession_bp"].iloc[0] == pytest.approx(resid[t - 1] - resid[t - 6])
    assert got["recovery_bp"].iloc[0] == pytest.approx(resid[t + 5] - resid[t])
    short = A.concession(ev, panel_for("DE000BU2Z072", days[t - 2:t + 2], 1.0))
    assert short[["concession_bp", "recovery_bp"]].isna().all(axis=None)  # moins de 5 cotations de part et d'autre
    absent = A.concession(ev, panel_for("OTHER", days, 0.0))
    assert len(absent) == 1 and absent[["concession_bp", "recovery_bp"]].isna().all(axis=None)


def test_mean_table_has_newey_west_t_by_instrument():
    ev = pd.DataFrame({"date": pd.bdate_range("2020-01-01", periods=40), "instrument": ["bund", "bobl"] * 20,
                       "concession_bp": np.r_[np.ones(20), -np.ones(20)] + np.tile([0.5, -0.5], 20),
                       "recovery_bp": np.nan})
    tab = A.mean_table(ev).set_index(["measure", "instrument"])
    assert tab.loc[("concession_bp", "bund"), "n"] == 20
    assert tab.loc[("concession_bp", "all"), "mean_bp"] == pytest.approx(0.0)
    assert tab.loc[("concession_bp", "bobl"), "mean_bp"] == pytest.approx(-0.5)
    assert np.isfinite(tab.loc[("concession_bp", "bobl"), "t_nw"])
    assert ("recovery_bp", "bund") not in tab.index


def test_regressions_recover_a_linear_rule():
    rng = np.random.default_rng(0)
    x = pd.DataFrame(rng.normal(size=(60, 3)), columns=list(A.REGRESSORS))
    ev = x.assign(date=pd.bdate_range("2020-01-01", periods=60), concession_bp=1 + 2 * x["bid_offer"] - x["tail_bp"],
                  recovery_bp=np.where(np.arange(60) < 10, np.nan, 0.5 * x["retained_share"]))
    got = A.regressions(ev)
    assert got.loc[("concession_bp", "bid_offer"), "coef"] == pytest.approx(2.0)
    assert got.loc[("concession_bp", "const"), "coef"] == pytest.approx(1.0)
    assert got.loc[("recovery_bp", "retained_share"), ["coef", "n"]].tolist() == pytest.approx([0.5, 50])
