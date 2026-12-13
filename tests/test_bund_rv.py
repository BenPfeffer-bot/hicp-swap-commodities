"""Valeur relative Bund sur données synthétiques : titres, échéance déduite, écart à la courbe, z-score, carry/roll, backtest."""
import numpy as np
import pandas as pd
import pytest

from src import breakeven as B
from src import bund_rv as R

D = pd.Timestamp("2026-12-07")


def sv(dates, b0=2.0, b1=0.0):
    return pd.DataFrame({"date": dates, "B0": b0, "B1": b1, "B2": 0.0, "B3": 0.0, "T1": 1.5, "T2": 10.0})


def clean_at_yield(c, mat, d, y):
    t, cf, ai, frac = B.cashflows(c, mat, B._settle(d))
    return (cf / (1 + y / 100) ** (frac + np.arange(len(cf)))).sum() - ai


def raw_rows(isin, title, d, clean, ren):
    return pd.DataFrame({"date": d, "isin": isin, "title": title, "item": ["KCP", "KDP", "REN"], "value": [clean, clean, ren]})


def test_titles_give_coupon_maturity_year_and_green_and_drop_benchmarks_and_linkers():
    raw = pd.concat([raw_rows("DE0001102614", "DE0001102614 / Kurs / 1,800 / Anl.v.2022 (2053) Syndikatsverfahren", D, 70.0, 3.5),
                     raw_rows("DE000BU22106", "DE000BU22106 / Rendite /1,900 / Bundesschatzanw. v.25(27)", D, 99.0, 2.9),
                     raw_rows("DE000BU3Z005", "DE000BU3Z005 / Rendite / 2,300 / Grüne Anl.v.2023 (2033)", D, 96.0, 3.0),
                     raw_rows("DE0001030583", "DE0001030583 / Rendite / 0,000 / Inflationsindex. Anl.v.21(33)", D, 99.0, 1.1),
                     raw_rows("000000WT1010", "Rendite der jeweils jüngsten Bundesanleihe 10 Jahren", D, np.nan, 3.1)])
    got = R.titles(raw).set_index("isin")
    assert sorted(got.index) == ["DE0001102614", "DE000BU22106", "DE000BU3Z005"]
    assert got.loc["DE0001102614", ["coupon", "year", "green"]].tolist() == [1.8, 2053, False]
    assert got.loc["DE000BU22106", ["coupon", "year", "green"]].tolist() == [1.9, 2027, False]
    assert got.loc["DE000BU3Z005", "green"]


def quotes(c, mat, dates, ren, start=None):
    """Cotations arrondies comme BBSSY ; start = début des intérêts d'un 1er coupon irrégulier."""
    q = pd.DataFrame({"date": pd.to_datetime(dates), "ren": ren})
    rows = []
    for d, y in zip(q["date"], q["ren"]):
        s = B._settle(d)
        t, cf, ai, frac = B.cashflows(c, mat, s)
        if start is not None and s < pd.Timestamp(start) + pd.DateOffset(years=1, months=2) and t[0] < 1:
            first = (mat - pd.DateOffset(years=len(cf) - 1) - pd.Timestamp(start)).days / 365
            cf[0], ai = c * first, c * (s - pd.Timestamp(start)).days / 365
        dirty = (cf / (1 + y / 100) ** (frac + np.arange(len(cf)))).sum()
        rows.append((round(dirty - ai, 3), round(dirty - ai, 3) + round(ai, 4)))
    q[["clean", "dirty"]] = rows
    return q


@pytest.mark.parametrize("c, mat", [(1.8, "2053-08-15"), (0.0, "2027-04-16"), (2.2, "2028-03-10")])
def test_maturity_is_the_day_that_reconciles_accrued_or_price_and_yield(c, mat):
    mat = pd.Timestamp(mat)
    q = quotes(c, mat, ["2025-06-03", "2025-11-20", "2026-12-07"], [2.6, 2.9, 3.1])
    assert R.infer_maturity(c, mat.year, q, accrued=c > 0) == mat
    assert R.infer_maturity(c, mat.year, q.assign(dirty=np.nan), accrued=False) == mat or c > 0  # prix seul : flou si c > 0


def test_long_first_coupon_does_not_fool_the_maturity():
    """Schatz 3,1 % émis le 2023-07-18, 1er coupon le 2024-09-18, échéance 2025-09-18 (cas réel BBSSY)."""
    mat = pd.Timestamp("2025-09-18")
    dates = pd.bdate_range("2023-07-20", "2024-11-29", freq="7B")
    raw = quotes(3.1, mat, dates, np.linspace(3.0, 2.5, len(dates)), start="2023-07-18")
    raw = raw.melt(["date"], ["clean", "dirty", "ren"], "item", "value").replace({"clean": "KCP", "dirty": "KDP", "ren": "REN"})
    raw = raw.assign(isin="DE000BU22023", title="DE000BU22023 / Kurs / 3,100 / Bundesschatzanw. v.23(25)")
    assert (R.bonds(raw)["maturity"] == mat).all()


def test_fast_flows_match_breakeven_cashflows():
    for c, mat, s in [(1.8, "2053-08-15", "2026-12-09"), (0.0, "2027-04-16", "2026-04-16"), (2.5, "2031-02-15", "2027-02-14")]:
        mat, s = pd.Timestamp(mat), pd.Timestamp(s)
        t, cf, ai, frac = B.cashflows(c, mat, s)
        t2, cf2, ai2, e2 = R.flows(c, R.coupon_dates(mat), s)
        assert np.allclose(t2, t) and np.allclose(cf2, cf) and ai2 == pytest.approx(ai)
        assert np.allclose(e2, frac + np.arange(len(cf)))


def panel(d, c, mat, clean, ren, dirty=np.nan):
    return pd.DataFrame({"date": pd.to_datetime(d), "isin": "DE0000000001", "coupon": c, "maturity": pd.Timestamp(mat),
                         "green": False, "clean": clean, "dirty": dirty, "ren": ren})


def test_short_first_coupon_is_priced_from_the_published_accrued():
    d, mat, c = pd.Timestamp("2026-08-03"), pd.Timestamp("2028-09-15"), 2.7  # intérêts courus depuis le 15 juin
    s = B._settle(d)
    t, cf, _, frac = B.cashflows(c, mat, s)
    cf[0] = c * 92 / 365
    dirty = (cf * np.exp(-0.03 * t)).sum()  # sur une courbe plate à 3 % continu
    y = B.ytm(cf, frac, dirty)
    clean = dirty - c * (s - pd.Timestamp("2026-06-15")).days / 365
    got = R.rv(panel([d], c, mat, [clean], [y], [dirty]), sv([d], b0=3.0))
    assert got["yield"].iloc[0] == pytest.approx(y, abs=1e-7)
    assert got[["carry_bp", "roll_bp"]].iloc[0].tolist() == pytest.approx([0, 0], abs=0.1)  # courbe plate


def test_residual_is_zero_on_the_curve_positive_when_cheap_and_net_of_the_day_level():
    def on_curve(c, mat, b0):
        t, cf, ai, frac = B.cashflows(c, pd.Timestamp(mat), B._settle(D))
        dirty = (cf * np.exp(-b0 / 100 * t)).sum()
        return dirty - ai, B.ytm(cf, frac, dirty), (cf, frac, ai)
    bonds = [("2.5", 2.5, "2036-02-15", 0.0), ("1.0", 1.0, "2030-08-15", 0.0), ("0.0", 0.0, "2045-08-15", 0.0)]
    rows = []
    for isin, c, mat, _ in bonds:
        clean, y, _ = on_curve(c, mat, 3.0)
        rows.append((D, isin, c, pd.Timestamp(mat), False, clean, np.nan, y))
    clean, y, (cf, frac, ai) = on_curve(2.5, "2036-02-15", 3.0)
    cheap = B.ytm(cf, frac, clean - 1.0 + ai)
    rows.append((D, "cheap", 2.5, pd.Timestamp("2036-02-15"), False, clean - 1.0, np.nan, cheap))
    df = pd.DataFrame(rows, columns=["date", "isin", "coupon", "maturity", "green", "clean", "dirty", "ren"])
    got = R.rv(df, sv([D], b0=3.0)).set_index("isin")
    assert got.loc[["2.5", "1.0", "0.0"], "resid_bp"].tolist() == pytest.approx([0, 0, 0], abs=1e-5)
    assert got.loc["cheap", "resid_bp"] == pytest.approx(100 * (cheap - y), abs=1e-4) and got.loc["cheap", "resid_bp"] > 10
    # courbe Bundesbank 5 bp trop haute ce jour-là : le niveau du jour (médiane des écarts) est retiré
    up = R.rv(df, sv([D], b0=3.05)).set_index("isin")
    assert up["resid_bp"].tolist() == pytest.approx(got["resid_bp"].tolist(), abs=0.2)
    assert (up["yield"] - up["model"]).mul(100).tolist() == pytest.approx(up["resid_bp"].tolist())


def test_price_far_from_published_yield_is_a_bad_print():
    mat = pd.Timestamp("2036-02-15")
    got = R.rv(panel([D], 2.5, mat, [clean_at_yield(2.5, mat, D, 3.0)], [3.05]), sv([D], b0=3.0))
    assert np.isnan(got["resid_bp"].iloc[0])


def test_carry_and_roll_vanish_on_a_flat_curve_and_are_positive_on_a_steep_one():
    mat = pd.Timestamp("2036-02-15")
    y = round(100 * np.expm1(0.03), 4)  # rendement annuel d'une courbe plate à 3 % continu
    flat = R.rv(panel([D], 2.5, mat, [clean_at_yield(2.5, mat, D, y)], [y]), sv([D], b0=3.0))
    assert flat[["carry_bp", "roll_bp"]].iloc[0].tolist() == pytest.approx([0, 0], abs=0.05)
    steep = R.rv(panel([D], 2.5, mat, [clean_at_yield(2.5, mat, D, 3.0)], [3.0]), sv([D], b0=3.5, b1=-2.0))
    assert steep["carry_bp"].iloc[0] > 1 and 0.5 < steep["roll_bp"].iloc[0] < 1.5  # pente zéro ≈ 3,3 bp/an vers 10 ans


def test_zscore_uses_past_and_present_only():
    x = pd.Series(np.random.default_rng(0).normal(size=200))
    z = R.zscore(x)
    assert z.iloc[: R.W - 1].isna().all()
    w = x.iloc[100 - R.W + 1: 101]
    assert z.iloc[100] == pytest.approx((x.iloc[100] - w.mean()) / w.std())
    x2 = x.copy()
    x2.iloc[101:] = 1e6
    assert R.zscore(x2).iloc[:101].equals(z.iloc[:101])
    gap = x.copy()
    gap.iloc[70] = np.nan  # cotation rejetée : absente, pas de trou de 60 jours dans le z
    zg = R.zscore(gap)
    w = gap.iloc[100 - R.W: 101].dropna()
    assert np.isnan(zg.iloc[70]) and zg.iloc[71:].notna().all()
    assert zg.iloc[100] == pytest.approx((gap.iloc[100] - w.mean()) / w.std())


def test_rejected_quote_neither_closes_a_trade_nor_drops_it():
    d = pd.bdate_range("2026-01-01", periods=80)
    x = pd.Series(np.r_[np.zeros(60), 10.0, 12, np.nan, 8, 3, 1, 0, 0, np.zeros(12)], index=d)
    z = pd.Series(np.r_[np.zeros(60), 2.5, 2.0, np.nan, 1.0, 0.5, -0.1, 0, 0, np.zeros(12)], index=d)
    panel = pd.DataFrame({"date": d, "isin": "DE0000000001", "resid_bp": x, "z": z})
    trades = pd.DataFrame(columns=["date", "trade", "value_bp", "z"])
    got = R.run_backtest(panel, trades)
    assert got[["entry", "exit", "pnl_bp"]].values.tolist() == [[d[61], d[66], 12.0]]


def test_curve_trades_on_zero_rates_with_hand_carry_and_roll():
    curve = sv([D], b0=3.5, b1=-2.0)
    got = R.trades(curve).set_index("trade")
    z = lambda t: B.svensson(curve[B.SV_COLS].iloc[0].to_numpy(), np.array([t]))[0]  # noqa: E731
    cr = lambda T: (z(T) - z(T - R.H)) + (z(T) - z(R.H)) * R.H / (T - R.H)  # noqa: E731
    assert got.loc["2s10s", "value_bp"] == pytest.approx(100 * (z(10) - z(2)))
    assert got.loc["2s5s10s", "value_bp"] == pytest.approx(100 * (2 * z(5) - z(2) - z(10)))
    assert got.loc["5s30s", "carry_bp"] + got.loc["5s30s", "roll_bp"] == pytest.approx(100 * (cr(5) - cr(30)))
    flat = R.trades(sv([D])).set_index("trade")
    assert flat[["value_bp", "carry_bp", "roll_bp"]].abs().max().max() == pytest.approx(0, abs=1e-9)


def test_backtest_enters_next_day_exits_on_zero_cross_or_time_cap():
    d = pd.bdate_range("2026-01-01", periods=8)
    x = pd.Series([0, 10, 12, 8, 3, 1, 0, 0], index=d, dtype=float)
    z = pd.Series([0, 2.5, 2.0, 1.0, 0.5, -0.1, 0, 0], index=d)
    got = R.backtest(x, z)
    assert got == [(d[1], d[2], d[6], -1.0, 12.0)]  # vend à 12 le lendemain, croise 0 le 6e, sort à 0 le 7e
    z_stuck = pd.Series([0, 2.5] + [2.4] * 30, index=pd.bdate_range("2026-01-01", periods=32))
    x_stuck = pd.Series(np.arange(32.0), index=z_stuck.index)
    (_, a, e, side, pnl), = R.backtest(x_stuck, z_stuck)
    assert (x_stuck[e] - x_stuck[a], side, pnl) == (R.N_MAX, -1.0, -R.N_MAX)  # sortie au plafond, encore ouvert après : rien


def test_backtest_finds_reversion_in_a_mean_reverting_series_and_not_in_a_random_walk():
    rng = np.random.default_rng(1)
    e = rng.normal(size=3000)
    ar = pd.Series(e).ewm(alpha=0.3, adjust=False).mean()  # AR(1) phi = 0.7
    rw = pd.Series(e).cumsum()
    pnl = lambda s: np.array([p for *_, p in R.backtest(s, R.zscore(s))])  # noqa: E731
    assert pnl(ar).mean() > 0.2 and (pnl(ar) > 0).mean() > 0.6
    assert abs(pnl(rw).mean()) < 0.5 * pnl(rw).std()


def test_cost_table_by_bucket_and_period_converts_cents_with_each_bond_dv01():
    """Trade 1 : 1,5 an, avant 2022 ; trade 2 : 20 ans, 2022 ; coût = centimes / (100 × DV01 du titre à l'entrée)."""
    rows = [("DE0000000001", "2020-03-02", 0.0, "2021-09-10", 1.5, 0.4, 2.0),
            ("DE0000000002", "2022-05-02", 2.5, "2042-07-04", 20.2, 1.2, -0.5)]
    p = pd.DataFrame(rows, columns=["isin", "date", "coupon", "maturity", "years", "yield", "pnl_bp"])
    p[["date", "maturity"]] = p[["date", "maturity"]].apply(pd.to_datetime)
    bt = p.assign(kind="bond", series=p["isin"], entry=p["date"])[["kind", "series", "entry", "pnl_bp"]]
    bt = pd.concat([bt, pd.DataFrame({"kind": ["trade"], "series": ["2s10s"], "entry": [p["date"][0]], "pnl_bp": [9.0]})])
    got = R.cost_table(bt, p.drop(columns="pnl_bp"))
    dv01 = [(clean_at_yield(c, m, d, y - 0.005) - clean_at_yield(c, m, d, y + 0.005)) for _, d, c, m, _, y, _ in
            p.itertuples(index=False)]
    for (bucket, period, pnl), dv in zip([("1-2y", "<2022", 2.0), ("15y+", "2022+", -0.5)], dv01):
        for key in (period, "all"):
            r = got.loc[(bucket, key)]
            assert r["n"] == 1 and r["mean_bp"] == pnl
            for case in ("low", "high"):
                cost = R.COST_CENTS.loc[bucket, case] / (100 * dv)
                assert r[f"cost_{case}_bp"] == pytest.approx(cost, rel=1e-4)
                assert r[f"net_{case}_bp"] == pytest.approx(pnl - cost, rel=1e-4)
            assert r["be_cents"] == pytest.approx(100 * dv * pnl, rel=1e-4)  # spread en centimes qui annule le gain
    assert ("2-5y", "all") not in got.index


def test_delayed_entry_waits_k_more_quotes_and_keeps_the_exit_rule():
    d = pd.bdate_range("2026-01-01", periods=10)
    x = pd.Series([0, 10, 12, 8, 3, 1, 0, 0, 0, 0], index=d, dtype=float)
    z = pd.Series([0, 2.5, 2.0, 1.0, 0.5, -0.1, 0, 0, 0, 0], index=d)
    assert R.backtest(x, z, delay=1) == [(d[1], d[3], d[6], -1.0, 8.0)]
    assert R.backtest(x, z, delay=2) == [(d[1], d[4], d[6], -1.0, 3.0)]


def hedge_panel():
    """Cible 4,6 ans entre S 3,1 ans et L 8,7 ans. Écartés : jumeau vert de même échéance, 4 ans non coté en a,
    titre de 1,5 an jamais recoté après l'entrée (jambe impossible à sortir)."""
    a, m, e, e2 = pd.to_datetime(["2026-03-02", "2026-03-03", "2026-03-04", "2026-03-05"])
    bonds = {  # isin: (coupon, années, rendements % en a, m, e, e2, carry 3 mois en a)
        "I": (2.0, 4.6, [2.50, 2.45, 2.40, 2.41], 3.0),
        "G": (2.0, 4.6, [2.60, 2.60, 2.60, 2.60], 0.0),
        "F": (1.0, 4.0, [np.nan, 2.30, 2.30, 2.30], 0.0),
        "S": (0.5, 3.1, [2.20, 2.20, 2.21, 2.22], 1.0),
        "L": (2.5, 8.7, [2.80, 2.83, np.nan, 2.86], 2.0),
        "X": (0.0, 1.5, [2.00, np.nan, np.nan, np.nan], 0.0),
    }
    rows = [(d, k, c, d + pd.DateOffset(days=round(365.25 * yrs)), yrs, y, carry)
            for k, (c, yrs, ys, carry) in bonds.items() for d, y in zip((a, m, e, e2), ys)]
    p = pd.DataFrame(rows, columns=["date", "isin", "coupon", "maturity", "years", "yield", "carry_bp"])
    p["maturity"] = p.groupby("isin")["maturity"].transform("first")
    return p, (a, m, e, e2)


def test_hedge_is_the_dv01_and_maturity_neutral_barbell_of_the_two_quoted_neighbours():
    p, (a, m, e, e2) = hedge_panel()
    bt = pd.DataFrame({"kind": "bond", "series": ["I"], "signal": [a], "entry": [a], "exit": [e], "side": [-1.0],
                       "pnl_bp": [10.0]})
    h = R.hedge(bt, p).iloc[0]
    wL = (4.6 - 3.1) / (8.7 - 3.1)
    wS = 1 - wL
    assert (h["S"], h["L"], h["one_leg"]) == ("S", "L", False)
    assert (h["w_S"], h["w_L"]) == pytest.approx((wS, wL))
    s_a = 100 * (2.50 - wS * 2.20 - wL * 2.80)
    s_e = 100 * (2.40 - wS * 2.21 - wL * 2.86)  # L sans cotation en e : sa cotation valide suivante (e2)
    assert h["gross_bp"] == pytest.approx(-1 * (s_e - s_a))
    assert h["unhedged_bp"] == 10.0
    assert h["carry_bp"] == pytest.approx(1 * (3.0 - wS * 1.0 - wL * 2.0) * 2 / 63)  # 2 cotations tenues (m, e)
    q = p[p["date"] == a].set_index("isin")
    bpc = {k: 0.01 / (clean_at_yield(q.loc[k, "coupon"], q.loc[k, "maturity"], a, q.loc[k, "yield"] - 0.005)
                   - clean_at_yield(q.loc[k, "coupon"], q.loc[k, "maturity"], a, q.loc[k, "yield"] + 0.005))
           for k in "ISL"}  # bp de rendement par centime de prix
    w = {"I": 1.0, "S": wS, "L": wL}
    bucket = {"I": "2-5y", "S": "2-5y", "L": "5-10y"}
    assert h["bucket"] == "2-5y"
    assert h["cpc_bp"] == pytest.approx(sum(w[k] * bpc[k] for k in w), rel=1e-4)
    for case in ("low", "high"):
        cost = sum(w[k] * R.COST_CENTS.loc[bucket[k], case] * bpc[k] for k in w)
        assert h[f"cost_{case}_bp"] == pytest.approx(cost, rel=1e-4)


def test_hedge_with_one_neighbour_uses_it_alone_and_a_leg_never_requoted_drops_the_trade():
    p, (a, m, e, e2) = hedge_panel()
    p = p[p["isin"].isin(["X", "S", "L"])]
    bt = pd.DataFrame({"kind": "bond", "series": ["S", "X", "L"], "signal": a, "entry": a, "exit": [e, e2, e],
                       "side": [1.0, 1.0, -1.0], "pnl_bp": 0.0})
    h = R.hedge(bt, p).set_index("series")
    # S : X (1,5 an) sous lui, L au-dessus ; X : rien sous lui, S seul au-dessus ; L : rien au-dessus, S seul
    assert h.loc["X", ["L", "w_L", "w_S", "one_leg"]].tolist() == ["S", 1.0, 0.0, True]
    assert h.loc["X", "gross_bp"] == pytest.approx(np.nan, nan_ok=True)  # X jamais recoté après a : écarté
    assert h.loc["L", ["S", "w_S", "one_leg"]].tolist() == ["S", 1.0, True]
    assert h.loc["L", "gross_bp"] == pytest.approx(-1 * 100 * ((2.86 - 2.21) - (2.80 - 2.20)))
    assert not h.loc["S", "one_leg"] and np.isnan(h.loc["S", "gross_bp"])  # jambe X jamais recotée


def test_nw_test_is_the_one_sided_t_with_bartlett_two_lags():
    x = np.array([1.0, -0.5, 2.0, 0.3, 1.1, -0.2, 0.8, 1.5])
    u, n = x - x.mean(), len(x)
    g = lambda k: (u[k:] * u[:n - k]).sum() / n  # noqa: E731
    lrv = g(0) + 2 * (2 / 3 * g(1) + 1 / 3 * g(2))
    mean, se, t, p = R.nw_test(x)
    assert (mean, se, t) == pytest.approx((x.mean(), np.sqrt(lrv / n), x.mean() / np.sqrt(lrv / n)))
    from scipy import stats
    assert p == pytest.approx(stats.t.sf(t, n - 1))


def synthetic_hedged(seed=0):
    """Une tranche qui paie, une qui perd même au coût bas, trois de bruit ; 2 trades par mois sur 48 mois."""
    rng = np.random.default_rng(seed)
    months = pd.date_range("2022-01-03", periods=48, freq="MS") + pd.Timedelta(days=2)
    level = {"1-2y": 20.0, "2-5y": -20.0, "5-10y": 1.0, "10-15y": 1.0, "15y+": 1.0}  # bruit : entre coût bas et haut
    rows = []
    for b, mu in level.items():
        for d in months:
            for _ in range(2):
                g = mu + rng.normal()
                rows.append((b, d, g, 0.5, 0.5, 5.0, 0.3, False))
    h = pd.DataFrame(rows, columns=["bucket", "entry", "gross_bp", "cost_low_bp", "cpc_bp", "cost_high_bp", "carry_bp",
                                    "one_leg"])
    h.loc[h.index[:6], "one_leg"] = True
    return h


def test_hedged_table_gives_verdicts_under_holm_and_the_break_even_in_cents_per_leg():
    h = synthetic_hedged()
    t = R.hedged_table(h)
    assert t.loc["1-2y", "verdict"] == "paie" and t.loc["2-5y", "verdict"] == "ne paie pas"
    assert set(t.loc[["5-10y", "10-15y", "15y+"], "verdict"]) == {"non démontré"}
    g = h[h["bucket"] == "1-2y"].groupby(h["entry"].dt.to_period("M"))
    assert t.loc["1-2y", "months"] == 48 and t.loc["1-2y", "trades"] == 96
    assert t.loc["1-2y", "gross_bp"] == pytest.approx(g["gross_bp"].mean().mean())
    assert t.loc["1-2y", "net_high_bp"] == pytest.approx(g["gross_bp"].mean().mean() - 5.0)
    be = g["gross_bp"].mean().mean() / 0.5  # brut / (bp par centime, Σ sur les jambes) : centimes par jambe
    assert t.loc["1-2y", "be_cents"] == pytest.approx(be)
    assert t.loc["1-2y", "be_lo"] < be < t.loc["1-2y", "be_hi"]
    assert t.loc["1-2y", "one_leg"] == pytest.approx(6 / 96)
    assert (t["p_pays_holm"] >= t["p_pays"]).all() and t["p_pays_holm"].max() <= 1


def test_forward_tracking_length_is_the_80_percent_power_rule():
    x = pd.Series([1.0, 3.0, 2.0, 0.0])
    assert R.n_months(x) == pytest.approx((2.49 * x.std() / x.mean()) ** 2)
    assert np.isnan(R.n_months(-x))


def test_cmd_hedged_prints_the_screen_verdict_and_track_never_decides_without_a_duration(monkeypatch, capsys):
    h = synthetic_hedged()
    h = pd.concat([h, h.assign(entry=h["entry"] - pd.DateOffset(years=6))], ignore_index=True)  # + exploratoire
    h = h.assign(unhedged_bp=h["gross_bp"] + 1.0)
    p = pd.DataFrame({"date": [D], "isin": "DE0000000001", "resid_bp": 0.0, "z": 0.0})
    tr = pd.DataFrame({"date": [D], "trade": "2s10s", "value_bp": 0.0, "z": 0.0})
    monkeypatch.setattr(R, "_load", lambda: (p, tr))
    monkeypatch.setattr(R, "hedge", lambda bt, panel: h)
    assert R.cmd_hedged() == 0
    out = capsys.readouterr().out
    assert "Screen : paie" in out and "Exploratoire" in out and "retardée de 2" in out and "Corrélation" in out
    monkeypatch.setattr(R, "hedge", lambda bt, panel: h[h["bucket"] != "1-2y"])
    R.cmd_hedged()
    assert "Screen : ne paie pas" in capsys.readouterr().out
    assert R.cmd_hedged(track=True) == 0
    assert "Décision : aucune, le suivi n'a pas de durée" in capsys.readouterr().out


@pytest.mark.parametrize("args", [["backtest", "--foo"], ["backtest", "--track"], ["backtest", "--costs", "x"], []])
def test_cli_rejects_unknown_arguments(args):
    import subprocess
    import sys
    r = subprocess.run([sys.executable, "-m", "src.bund_rv", *args], capture_output=True, text=True)
    assert r.returncode == 2 and "usage" in r.stderr
