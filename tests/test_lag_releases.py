import numpy as np
import pandas as pd
import pytest

from src import breakeven as B
from src import panel as P
from src import zc_curve as Z


def _raw(*days):
    dates = pd.to_datetime(list(days))
    quotes = [(d, isin, "KCP", 100.0) for d in dates for isin, b in B.BONDS.items() if pd.Timestamp(b["dated"]) <= d]
    nominal = pd.DataFrame({"date": dates, "B0": 2.0, "B1": 0.0, "B2": 0.0, "B3": 0.0, "T1": 1.0, "T2": 2.0})
    return {"linkers": pd.DataFrame(quotes, columns=["date", "isin", "item", "value"]),
            "bbk_sv": nominal, "ecb_sv": nominal,
            "hicpxt": pd.DataFrame({"month": pd.date_range("2014-01", "2026-03", freq="MS"), "hicpxt": 200.0})}


@pytest.mark.parametrize(("published", "available"), [
    ("2024-03-28T10:00:00Z", False),
    ("2024-03-27T10:00:00Z", False),
    ("2024-03-26T23:30:00Z", False),  # March 27 in Berlin
    ("2024-03-26T22:30:00Z", True),
    ("", False),
])
def test_settlement_after_month_start_uses_both_first_releases(tmp_path, monkeypatch, published, available):
    path = tmp_path / "fixings.csv"
    path.write_text("ref_month,base,value,vintage,revision,published_on\n"
                    "2024-01,2015=100,100,final,0,2024-02-22T10:00:00Z\n"
                    f"2024-02,2015=100,103,final,0,{published}\n"
                    "2024-02,2015=100,105,revised,1,2024-03-01T10:00:00Z\n")
    monkeypatch.setattr(Z, "FIXINGS", path)
    bl = B.bond_level(_raw("2024-03-27"))
    be = B.interpolate_tenors(bl, pd.DatetimeIndex(bl["date"].unique()))
    assert bl["b_sa"].tolist() == pytest.approx(bl["b_raw"].tolist())
    for frame, col in [(bl, "b_lag"), (be, "be_zc_lag")]:
        assert frame[col].notna().eq(available).all()
        assert frame["lag_first_release"].eq(available).all()
    if available:
        # Settlement April 2. Ref = 100 + 3/30, anchor January, delta = -1 day.
        for r in bl.itertuples():
            tau = (pd.Timestamp(B.BONDS[r.isin]["maturity"]) - pd.Timestamp("2024-04-02")).days / 365.25
            assert r.b_lag == pytest.approx((tau * r.b_raw - 100 * np.log(100 / 100.1)) / (tau + 1 / 365.25))


def test_rebase_and_undated_anchor_stay_missing_but_zero_weight_needs_no_next_fixing():
    bl = B.bond_level(_raw("2016-02-29", "2026-02-27", "2024-01-30", "2024-01-15"))
    missing = bl["date"].isin(pd.to_datetime(["2016-02-29", "2026-02-27"]))
    assert bl["b_lag"].isna().equals(missing)
    assert not bl["lag_first_release"].any()
    assert bl.loc[~missing, "delta_y"].min() == 0


def test_published_dates_match_published_finals():
    calendar = pd.read_csv(Z.FIXINGS.with_name("HICPXT_EA_calendar.csv"), comment="#")
    finals = calendar[(calendar["release"] == "final") & (calendar["status"] == "published")]
    f = pd.read_csv(Z.FIXINGS).dropna(subset=["published_on"])
    joined = f.merge(finals, on="ref_month", validate="one_to_one")
    assert len(joined) == len(f) >= 131
    assert joined["tz"].eq("UTC").all()
    assert (joined["release_date"] + "T" + joined["release_time"] + ":00Z").equals(joined["published_on"])


def test_lag_control_requires_five_complete_years_and_reports_predictive_exclusion(monkeypatch, capsys):
    raw = _raw("2021-02-15", "2021-03-15", "2024-03-27")
    monkeypatch.setattr(B, "_load_raw", lambda: raw)
    assert B.main(["diagnose-lag"]) == 0
    text = capsys.readouterr().out
    assert "10y, valeurs disponibles 3, dates communes 2" in text
    assert "non dépassé" in text
    raw["hicpxt"].loc[raw["hicpxt"]["month"].dt.month == 1, "hicpxt"] = 205
    assert B.main(["diagnose-lag"]) == 0
    assert "aucun test prédictif" in capsys.readouterr().out


def test_interior_missing_month_disqualifies_control_only(monkeypatch, capsys):
    raw = _raw("2024-03-27")
    raw["hicpxt"] = raw["hicpxt"][raw["hicpxt"]["month"] != "2022-01-01"]
    monkeypatch.setattr(B, "_load_raw", lambda: raw)
    assert B.main(["diagnose-lag"]) == 0
    text = capsys.readouterr().out
    assert "10y, valeurs disponibles 1, dates communes 0" in text
    assert "non vérifiable" in text


def test_panel_keeps_the_lag_label(tmp_path, monkeypatch):
    bl = B.bond_level(_raw("2024-03-15", "2024-03-27"))
    be = B.interpolate_tenors(bl, pd.DatetimeIndex(bl["date"].unique()))
    monkeypatch.setattr(P, "BE_PATH", tmp_path / "breakeven.parquet")
    be.to_parquet(P.BE_PATH, index=False)
    panel = P.load_breakeven(pd.Timestamp("2024-03-31"))
    for t in ("10y", "5y"):
        assert panel[f"lag_first_release_{t}"].tolist() == [False, True]


def test_missing_next_month_only_matters_after_the_first(tmp_path, monkeypatch):
    f = pd.read_csv(Z.FIXINGS, dtype=str)
    path = tmp_path / "fixings.csv"
    f[f["ref_month"] != "2024-02"].to_csv(path, index=False)
    monkeypatch.setattr(Z, "FIXINGS", path)
    bl = B.bond_level(_raw("2024-03-15", "2024-03-27"))
    assert bl["b_lag"].isna().equals(bl["date"] == "2024-03-27")
    assert not bl["lag_first_release"].any()


def test_control_changes_only_seasonality_and_requires_all_dated_months(tmp_path, monkeypatch):
    raw = _raw("2024-03-15", "2024-03-27")
    fix = Z.load_fixings(strict=True)["2019-01":"2024-01"]
    raw["hicpxt"] = (fix * 2).rename_axis("month").reset_index(name="hicpxt")
    bl = B.bond_level(raw, lag_control=True)
    assert bl["b_lag"].notna().all()
    assert bl["b_lag_control"].tolist() == pytest.approx(bl["b_lag"].tolist(), abs=1e-10)
    path = tmp_path / "fixings.csv"
    f = pd.read_csv(Z.FIXINGS, dtype=str)
    f.loc[f["ref_month"] == "2022-07", "published_on"] = ""
    f.to_csv(path, index=False)
    monkeypatch.setattr(Z, "FIXINGS", path)
    incomplete = B.bond_level(raw, lag_control=True)
    assert incomplete["b_lag"].equals(bl["b_lag"])
    assert incomplete["b_lag_control"].isna().all()
