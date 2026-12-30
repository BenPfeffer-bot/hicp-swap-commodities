"""Invented forecasts, surprises and prices. Only the HICP fixings already in vendor/ are real."""
import json

import numpy as np
import pandas as pd
import pytest
from scipy import stats as sps

from src import breakeven as B
from src import surprise_breakeven as E
from src import zc_curve as Z
from src.data_macro import BDAY

MONTHS = pd.date_range("2016-03-01", periods=120, freq="MS")
DAYS = pd.date_range("2016-01-04", "2026-06-30", freq=BDAY)
EXPECTED = {"events": {"10y": 120, "5y": 95}, "surprise_sd": [0.4, 0.6]}


def _events(seed=0):
    release = pd.Series(MONTHS + pd.offsets.MonthEnd(0))
    forecast = release - pd.Timedelta(days=5)
    entry, exit_ = E.window(forecast, release, DAYS)
    s = np.random.default_rng(seed).normal(0, 1, len(MONTHS))
    return pd.DataFrame({"month": MONTHS, "forecast_date": forecast, "release_date": release, "entry": entry,
                         "exit": exit_, "in_5y": entry >= "2018-04-16", "surprise": 0.5 * s / s.std(ddof=1)})


def _prices(ev, beta, noise=0.0, first=None, ns=None):
    """Entry price 2 %, exit price moved by beta bp per point of surprise. beta: tenor -> value or array."""
    rng, rows = np.random.default_rng(1), []
    for tenor, b in beta.items():
        main = b * ev["surprise"] + rng.normal(0, noise or 1e-9, len(ev))
        moves = {"be_zc": main,
                 "be_zc_first": main if first is None else first * ev["surprise"],
                 "be_ns": main if ns is None else ns * ev["surprise"]}
        for col in ("entry", "exit"):
            rows.append(pd.DataFrame({"date": ev[col], "tenor": tenor,
                                      **{k: 2 + (m / 100 if col == "exit" else 0) for k, m in moves.items()}}))
    out = pd.concat(rows, ignore_index=True)
    early = out["date"] < "2021-03-01"
    out.loc[early, "be_zc_first"] = np.nan
    return out


# ------------------------------------------------------------------ regression
def test_known_slope_is_recovered():
    ev = _events()
    r = E.analyze(ev, _prices(ev, {"10y": 7.0, "5y": -15.0}))["results"]
    assert r["10y"]["beta"] == pytest.approx(7, abs=1e-6) and r["10y"]["n"] == 120
    assert r["5y"]["beta"] == pytest.approx(-15, abs=1e-6) and r["5y"]["n"] == 95


def test_hc3_student_and_interval_match_the_formulas():
    rng = np.random.default_rng(3)
    x = rng.normal(0, 0.3, 40)
    y = 2 + 5 * x + rng.normal(0, 1 + 5 * abs(x))
    X = np.c_[np.ones(40), x]
    inv = np.linalg.inv(X.T @ X)
    b = inv @ X.T @ y
    e = y - X @ b
    u = e / (1 - np.einsum("ij,jk,ik->i", X, inv, X))
    se = np.sqrt((inv @ (X.T * u**2) @ X @ inv)[1, 1])
    r = E.fit(x, y)
    half = sps.t.ppf(1 - 0.025 / 2, 38) * se
    assert [r["beta"], r["se"], r["p"]] == pytest.approx([b[1], se, 2 * sps.t.sf(abs(b[1] / se), 38)])
    assert [r["lo"], r["hi"]] == pytest.approx([b[1] - half, b[1] + half])
    assert r["resid_ar1"] == pytest.approx((e[1:] * e[:-1]).sum() / (e**2).sum())


@pytest.mark.parametrize(("p", "adjusted"), [((0.01, 0.04), (0.02, 0.04)), ((0.03, 0.04), (0.06, 0.06)),
                                             ((0.6, 0.02), (0.6, 0.04)), ((0.7, 0.8), (1.0, 1.0))])
def test_holm_on_two_tests(p, adjusted):
    assert E.holm(p) == pytest.approx(adjusted)


# ------------------------------------------------------------------ fixed readings
@pytest.mark.parametrize(("beta", "p", "text"), [
    (3, 0.049, "association détectée, signe attendu (β > 0)"),
    (-3, 0.049, "association détectée, signe contraire (β < 0)"),
    (3, 0.05, "pas d'association détectée"),
    (-3, 0.9, "pas d'association détectée"),
])
def test_detection_sentence(beta, p, text):
    assert E.detection(beta, p) == text


@pytest.mark.parametrize(("lo", "hi", "text"), [
    (-5, 9.9, "au-dessous du repère"), (10.1, 20, "au-dessus du repère"),
    (5, 15, "non départagé du repère"), (5, 10, "non départagé du repère"), (10, 15, "non départagé du repère"),
])
def test_size_sentence(lo, hi, text):
    assert E.size(lo, hi, 10) == text


def test_the_two_sentences_are_independent_and_use_the_tenor_benchmark():
    ev = _events()
    r = E.analyze(ev, _prices(ev, {"10y": 15.0, "5y": 15.0}, noise=1.0))["results"]
    assert r["10y"]["size"] == "au-dessus du repère" and r["5y"]["size"] == "au-dessous du repère"
    assert r["10y"]["detection"] == r["5y"]["detection"] == "association détectée, signe attendu (β > 0)"


# ------------------------------------------------------------------ controls
def test_all_controls_pass():
    ev = _events()
    r = E.analyze(ev, _prices(ev, {"10y": 7.0, "5y": 7.0}))["results"]["10y"]
    assert r["status"] == "retenu, exploratoire" and r["mentions"] == []
    assert r["controls"]["sans_2021_2022"]["n"] == 96
    assert r["controls"]["saisonnalite"]["n"] == (ev["entry"] >= "2021-03-01").sum()


@pytest.mark.parametrize(("first", "ok"), [(7.9, True), (6.1, True), (8.1, False), (5.9, False), (-7.0, False)])
def test_seasonality_control_needs_the_same_sign_and_one_bp(first, ok):
    ev = _events()
    r = E.analyze(ev, _prices(ev, {"10y": 7.0, "5y": 7.0}, first=first))["results"]["10y"]
    assert (r["status"] == "retenu, exploratoire") is ok
    assert r["mentions"] == ([] if ok else ["dépend de la saisonnalité révisée"])


def test_opposite_signs_fail_even_within_one_bp():
    ev = _events()
    r = E.analyze(ev, _prices(ev, {"10y": 0.3, "5y": 0.3}, first=-0.3))["results"]["10y"]
    assert "dépend de la saisonnalité révisée" in r["mentions"]


def test_event_without_first_release_price_leaves_both_versions_and_under_50_is_unavailable():
    ev = _events()
    recent = ev.index[ev["entry"] >= "2021-03-01"]
    px = _prices(ev, {"10y": 7.0, "5y": 7.0})
    px.loc[px["date"].isin(ev.loc[recent[:len(recent) - 50], "exit"]), "be_zc_first"] = np.nan
    r = E.analyze(ev, px)["results"]["10y"]
    assert r["controls"]["saisonnalite"]["n"] == 50 and r["status"] == "retenu, exploratoire"
    px.loc[px["date"].isin(ev.loc[recent[-1:], "entry"]), "be_zc_first"] = np.nan
    r = E.analyze(ev, px)["results"]["10y"]
    assert r["mentions"] == ["contrôle de saisonnalité indisponible"] and r["status"] == "non retenu"


def test_result_carried_by_2021_2022_is_flagged():
    ev = _events()
    crisis = ev["month"].dt.year.isin([2021, 2022])
    beta = np.where(crisis, 40.0, -2.0)
    r = E.analyze(ev, _prices(ev, {"10y": beta, "5y": beta}))["results"]["10y"]
    assert r["beta"] > 0 > r["controls"]["sans_2021_2022"]["beta"]
    assert "porté par 2021-2022" in r["mentions"] and r["status"] == "non retenu"


def test_other_construction_with_the_opposite_sign_is_flagged():
    ev = _events()
    r = E.analyze(ev, _prices(ev, {"10y": 7.0, "5y": 7.0}, ns=-1.0))["results"]["10y"]
    assert r["mentions"] == ["dépend de la construction"] and r["status"] == "non retenu"


def test_missing_other_construction_is_unavailable_and_blocks_retention():
    ev = _events()
    px = _prices(ev, {"10y": 7.0, "5y": 7.0})
    px.loc[px["date"] == ev["exit"].iloc[50], "be_ns"] = np.nan
    r = E.analyze(ev, px)["results"]["10y"]
    assert r["mentions"] == ["contrôle be_ns indisponible"] and r["status"] == "non retenu"


def _with_moved_bounds():
    """Four events whose entry is one TARGET day earlier than the calendar rule."""
    ev = _events()
    moved = [40, 60, 80, 100]
    ev.loc[moved, "entry"] = ev.loc[moved, "entry"].map(lambda d: d - BDAY)
    return ev, moved


def test_result_without_moved_bounds_is_reported_apart():
    ev, moved = _with_moved_bounds()
    assert ev.index[E.moved_bounds(ev)].tolist() == moved
    r = E.analyze(ev, _prices(ev, {"10y": 7.0, "5y": 7.0}))
    apart = r["without_moved_bounds"]
    assert (apart["10y"]["n"], apart["5y"]["n"]) == (116, 91)
    assert apart["10y"]["beta"] == pytest.approx(7, abs=1e-6) and apart["10y"]["same_reading"]
    assert r["results"]["10y"]["status"] == "retenu, exploratoire"


def test_a_reading_that_depends_on_moved_bounds_is_told_without_changing_the_main_result():
    ev, moved = _with_moved_bounds()
    ev["surprise"] *= 0.5
    ev.loc[moved, "surprise"] = [3.0, -3.0, 3.0, -3.0]
    beta = np.where(ev.index.isin(moved), 30.0, 0.0)
    r = E.analyze(ev, _prices(ev, {"10y": beta, "5y": beta}, noise=0.5))
    main, apart = r["results"]["10y"], r["without_moved_bounds"]["10y"]
    assert main["n"] == 120 and main["size"] == "au-dessus du repère"
    assert apart["size"] == "au-dessous du repère" and apart["same_reading"] is False


def test_a_missing_bound_stops():
    ev = _events()
    px = _prices(ev, {"10y": 7.0, "5y": 7.0})
    with pytest.raises(SystemExit, match="borne"):
        E.analyze(ev, px[px["date"] != ev["exit"].iloc[50]])


# ------------------------------------------------------------------ events
def test_window_uses_days_with_a_curve_strictly_outside():
    def window(forecast, release, days=DAYS):
        return [x[0] for x in E.window(pd.Series([pd.Timestamp(forecast)]), pd.Series([pd.Timestamp(release)]), days)]
    # Easter: the forecast is on Sunday, Good Friday is closed, so entry is Thursday 28 March.
    assert window("2024-03-31", "2024-04-03") == [pd.Timestamp("2024-03-28"), pd.Timestamp("2024-04-04")]
    # A forecast on a trading day enters the day before; a release on Friday exits on Monday.
    assert window("2024-05-28", "2024-05-31") == [pd.Timestamp("2024-05-27"), pd.Timestamp("2024-06-03")]
    # No curve on 27 May: the last one before it is used.
    assert window("2024-05-28", "2024-05-31", DAYS.drop(pd.Timestamp("2024-05-27")))[0] == pd.Timestamp("2024-05-24")
    for forecast, release in (("2016-01-04", "2016-01-08"), ("2026-06-25", "2026-06-30")):
        with pytest.raises(SystemExit, match="fenêtre"):
            window(forecast, release)


HEADER = "month,forecast_date,release_date,forecast,published\n"
MAY = "2019-05-01,2019-05-24,2019-05-31,4.0,5.0\n"


def _csv(tmp_path, *rows, header=HEADER):
    path = tmp_path / "forecasts.csv"
    path.write_text(header + "".join(rows))
    return path


def test_events_are_sorted_and_the_surprise_is_published_minus_forecast(tmp_path):
    ev = E.build_events(E.read_forecasts(_csv(tmp_path, MAY, "2018-02-01,2018-02-20,2018-02-28,6.5,6.0\n")), DAYS)
    assert ev["month"].tolist() == [pd.Timestamp("2018-02-01"), pd.Timestamp("2019-05-01")]
    assert ev["surprise"].tolist() == [-0.5, 1.0] and ev["in_5y"].tolist() == [False, True]
    assert ev["entry"].tolist() == [pd.Timestamp("2018-02-19"), pd.Timestamp("2019-05-23")]


@pytest.mark.parametrize(("rows", "text"), [
    (["20190501,2019-05-24,2019-05-31,4.0,5.0\n"], "month"),
    ([MAY, ",2019-06-24,2019-06-28,4.0,5.0\n"], "month"),
    (["2019-05-01,2019-05-24 09:00,2019-05-31,4.0,5.0\n"], "forecast_date"),
    (["2019-05-01,2019-05-24,2019-05-32,4.0,5.0\n"], "release_date"),
    (["2019-05-01,2019-05-24,31/05/2019,4.0,5.0\n"], "release_date"),
    (["2019-05-02,2019-05-24,2019-05-31,4.0,5.0\n"], "premier jour"),
    ([MAY, MAY], "double"),
    (["2019-05-01,2019-05-24,2019-05-31,,5.0\n"], "valeur"),
    (["2019-05-01,2019-05-24,2019-05-31,4.0,x\n"], "valeur"),
    (["2019-05-01,2019-05-24,2019-05-31,4.0,inf\n"], "valeur"),
    (["2019-05-01,2019-05-31,2019-05-31,4.0,5.0\n"], "précède"),
])
def test_unusable_forecast_files_are_refused(tmp_path, rows, text):
    with pytest.raises(SystemExit, match=text):
        E.read_forecasts(_csv(tmp_path, *rows))


def test_a_missing_forecast_column_is_refused(tmp_path):
    with pytest.raises(SystemExit, match="published"):
        E.read_forecasts(_csv(tmp_path, header=HEADER.replace(",published", "")))


def test_event_list_must_match_the_expected_counts_and_spread():
    ev = _events()
    E.check_events(ev, EXPECTED)
    with pytest.raises(SystemExit, match="événements"):
        E.check_events(ev.iloc[1:], EXPECTED)
    with pytest.raises(SystemExit, match="écart-type"):
        E.check_events(ev.assign(surprise=ev["surprise"] * 2), EXPECTED)


# ------------------------------------------------------------------ first-release seasonality
def test_first_release_variant_changes_only_the_seasonal_factors(monkeypatch):
    days = pd.to_datetime(["2024-03-15", "2024-03-27"])
    quotes = [(d, i, "KCP", 100.0) for d in days for i, b in B.BONDS.items() if pd.Timestamp(b["dated"]) <= d]
    curve = pd.DataFrame({"date": days, "B0": 2.0, "B1": 0.0, "B2": 0.0, "B3": 0.0, "T1": 1.0, "T2": 2.0})
    fix = Z.load_fixings(strict=True)["2019-01":"2024-01"]
    revised = fix * np.where(fix.index.month == 1, 1.01, 1.0)
    raw = {"linkers": pd.DataFrame(quotes, columns=["date", "isin", "item", "value"]), "bbk_sv": curve, "ecb_sv": curve}

    def series(hicp):
        bl = B.bond_level({**raw, "hicpxt": hicp.rename_axis("month").reset_index(name="hicpxt")}, lag_control=True)
        return E.two_seasonalities(bl, pd.DatetimeIndex(days))

    same, moved = series(fix), series(revised)
    assert same["be_zc_first"].tolist() == pytest.approx(same["be_zc"].tolist(), abs=1e-10)
    assert moved["be_zc_first"].tolist() == pytest.approx(same["be_zc"].tolist(), abs=1e-10)
    assert (moved["be_zc"] - same["be_zc"]).abs().min() > 1e-4


# ------------------------------------------------------------------ guards
def test_checksums_stop_on_a_changed_or_unlisted_file(tmp_path):
    a = tmp_path / "a.csv"
    a.write_text("1")
    sums = tmp_path / "s.sha256"
    sums.write_text(f"{E.sha256(a)}  /tmp/elsewhere/a.csv\n")
    E.check_sums([a], [sums])
    a.write_text("2")
    with pytest.raises(SystemExit, match="a.csv"):
        E.check_sums([a], [sums])
    with pytest.raises(SystemExit, match="s.sha256"):
        E.check_sums([sums], [sums])


def _frozen(tmp_path, monkeypatch, beta=7.0):
    monkeypatch.setattr(E, "_commit", lambda: "reviewed")
    ev = _events()
    E.write_frozen(tmp_path, ev, _prices(ev, {"10y": beta, "5y": beta}), {"expected": EXPECTED})
    return ["measure", "--out", str(tmp_path), "--manifest-sha256", E.sha256(tmp_path / "manifest.json"), "--real-slope"]


def test_measure_needs_the_option_and_the_reviewed_files(tmp_path, monkeypatch, capsys):
    args = _frozen(tmp_path, monkeypatch)
    with pytest.raises(SystemExit, match="--real-slope"):
        E.main(args[:-1])
    with pytest.raises(SystemExit):
        E.main([*args[:-1], "--real"])  # the option must be typed in full
    with pytest.raises(SystemExit, match="manifest"):
        E.main([*args[:4], "0" * 64, "--real-slope"])
    prices = (tmp_path / "prices.csv").read_text()
    (tmp_path / "prices.csv").write_text(prices + "\n")
    with pytest.raises(SystemExit, match="prices.csv"):
        E.main(args)
    (tmp_path / "prices.csv").write_text(prices)
    for commit in ("other", "reviewed-dirty"):
        monkeypatch.setattr(E, "_commit", lambda c=commit: c)
        with pytest.raises(SystemExit, match="commit"):
            E.main(args)
    assert not (tmp_path / "result.json").exists() and "beta" not in capsys.readouterr().out


def test_a_manifest_frozen_from_uncommitted_code_is_refused(tmp_path, monkeypatch):
    args = _frozen(tmp_path, monkeypatch)
    monkeypatch.setattr(E, "_commit", lambda: "reviewed-dirty")
    E.write_frozen(tmp_path, _events(), pd.DataFrame(), {})
    args[4] = E.sha256(tmp_path / "manifest.json")
    with pytest.raises(SystemExit, match="commit"):
        E.main(args)


def test_a_second_launch_is_refused_during_and_after_the_first(tmp_path, monkeypatch):
    args, analyze, calls = _frozen(tmp_path, monkeypatch), E.analyze, []

    def analyze_and_retry(ev, prices):
        calls.append(1)
        with pytest.raises(SystemExit, match="déjà"):
            E.main(args)
        return analyze(ev, prices)
    monkeypatch.setattr(E, "analyze", analyze_and_retry)
    assert E.main(args) == 0
    result = json.loads((tmp_path / "result.json").read_text())
    assert result["status"] == "terminé" and result["results"]["10y"]["beta"] == pytest.approx(7, abs=1e-6)
    with pytest.raises(SystemExit, match="déjà"):
        E.main(args)
    assert len(calls) == 1


def test_a_crash_leaves_a_trace_and_blocks_a_new_launch(tmp_path, monkeypatch):
    args = _frozen(tmp_path, monkeypatch)
    monkeypatch.setattr(E, "analyze", lambda *a: 1 / 0)
    with pytest.raises(ZeroDivisionError):
        E.main(args)
    assert json.loads((tmp_path / "result.json").read_text())["status"] == "commencé"
    with pytest.raises(SystemExit, match="déjà"):
        E.main(args)


def test_the_bytes_that_were_checked_are_the_bytes_that_are_used(tmp_path, monkeypatch):
    args, check = _frozen(tmp_path, monkeypatch), E.check_events

    def swap(ev, expected):
        _prices(ev, {"10y": 3.0, "5y": 3.0}).to_csv(tmp_path / "prices.csv", index=False)
        check(ev, expected)
    monkeypatch.setattr(E, "check_events", swap)
    assert E.main(args) == 0
    assert json.loads((tmp_path / "result.json").read_text())["results"]["10y"]["beta"] == pytest.approx(7, abs=1e-6)


# ------------------------------------------------------------------ degenerate inputs
def test_a_main_slope_without_inference_stops():
    ev = _events()
    ev["surprise"] = np.where(ev.index % 2, 0.5, -0.5)
    px = _prices(ev, {"10y": 0.0, "5y": 0.0})
    px[["be_zc", "be_zc_first", "be_ns"]] = 2.0
    with pytest.raises(SystemExit, match="non estimable"):
        E.analyze(ev, px)


def test_a_control_without_spread_is_unavailable_and_blocks_retention():
    ev = _events()
    ev.loc[~ev["month"].dt.year.isin([2021, 2022]), "surprise"] = 0.1
    r = E.analyze(ev, _prices(ev, {"10y": 7.0, "5y": 7.0}, noise=0.1))["results"]["10y"]
    assert "contrôle sans 2021-2022 indisponible" in r["mentions"] and r["status"] == "non retenu"


def test_a_gap_of_exactly_one_bp_passes_despite_rounding():
    ev = _events()
    n, px = np.arange(len(ev)) % 3 / 256, _prices(ev, {"10y": 1.0, "5y": 1.0})
    for tenor in ("10y", "5y"):
        for col, b in (("be_zc", 1), ("be_zc_first", 2), ("be_ns", 1)):
            exit_ = (px["tenor"] == tenor) & (px.groupby("tenor").cumcount() >= len(ev))
            px.loc[exit_, col] = (2 + b * ev["surprise"] / 100 + n).to_numpy()
            px.loc[(px["tenor"] == tenor) & ~exit_, col] = 2.0
    r = E.analyze(ev, px)["results"]["10y"]
    assert abs(r["controls"]["saisonnalite"]["beta_first"] - r["controls"]["saisonnalite"]["beta"]) == pytest.approx(1)
    assert "dépend de la saisonnalité révisée" not in r["mentions"]


# ------------------------------------------------------------------ prepare
@pytest.mark.parametrize("with_first", [True, False])
def test_prepare_then_measure_from_a_csv_file(tmp_path, monkeypatch, with_first):
    ev = _events()
    px = _prices(ev, {"10y": 7.0, "5y": 7.0}).drop_duplicates(["date", "tenor"])
    if not with_first:
        px["be_zc_first"] = np.nan
    px.to_parquet(tmp_path / "ref.parquet")
    table = ev[["month", "forecast_date", "release_date"]].assign(forecast=0.0, published=ev["surprise"])
    table.sample(frac=1, random_state=0).to_csv(tmp_path / "forecasts.csv", index=False)
    fit, analyze = E.fit, E.analyze

    def forbidden(*a, **k):
        raise AssertionError("prepare must not measure")
    for name, stub in {"check_sums": lambda *a: None, "curve_days": lambda raw: DAYS, "build_prices": lambda *a: px,
                       "_commit": lambda: "reviewed", "fit": forbidden, "analyze": forbidden}.items():
        monkeypatch.setattr(E, name, stub)
    monkeypatch.setattr(B, "_load_raw", dict)
    out = tmp_path / "out"
    assert E.main(["prepare", "--forecasts", str(tmp_path / "forecasts.csv"), "--sums", "x", "--reference",
                   str(tmp_path / "ref.parquet"), "--out", str(out), "--expected-events", "120", "95",
                   "--expected-sd", "0.4", "0.6"]) == 0
    ten = json.loads((out / "manifest.json").read_text())["tenors"]["10y"]
    assert ten["events"] == 120 and ten["first_release_events"] == (60 if with_first else 0)
    assert (ten["first_release_gap"]["max_bp"] is None) is not with_first

    monkeypatch.setattr(E, "fit", fit)
    monkeypatch.setattr(E, "analyze", analyze)
    assert E.main(["measure", "--out", str(out), "--manifest-sha256", E.sha256(out / "manifest.json"),
                   "--real-slope"]) == 0
    results = json.loads((out / "result.json").read_text())["results"]
    assert [results[t]["controls"]["sans_2021_2022"]["n"] for t in ("10y", "5y")] == [96, 71]


def test_first_release_windows_only_need_what_was_published_by_then(tmp_path, monkeypatch):
    fix = Z.load_fixings(strict=True)["2019-01":"2024-01"]
    full = B._lag_windows(fix, B._dated_first_releases())[pd.Timestamp("2024-01-01")]
    f = pd.read_csv(Z.FIXINGS, dtype=str)
    path = tmp_path / "fixings.csv"
    f[(f["base"] == "2015=100") & f["ref_month"].between("2019-01", "2024-01")].to_csv(path, index=False)
    monkeypatch.setattr(Z, "FIXINGS", path)
    seasonal, last_day = B._lag_windows(fix, B._dated_first_releases())[pd.Timestamp("2024-01-01")]
    assert seasonal.tolist() == pytest.approx(full[0].tolist(), abs=1e-14) and last_day == full[1]
