"""Couverture RFQ en futures : baselines sur données synthétiques à réponse connue (un titre égal au CTD se couvre à
un résidu quasi nul), garde-fous du protocole (dates de test, regard vers le futur, règle de conservation)."""
import numpy as np
import pandas as pd
import pytest

from src import breakeven as B
from src import bund_rv as R
from src import rfq_hedge as H

CTD, MAT = "DE0000000001", pd.Timestamp("2029-08-15")


def _panel(isin, coupon, mat, dates, y):
    cd = R.coupon_dates(mat)
    rows = []
    for d, yy in zip(dates, y):
        _, cf, ai, e = R.flows(coupon, cd, B._settle(d))
        rows.append((d, isin, coupon, mat, False, (cf * (1 + yy / 100) ** -e).sum() - ai, np.nan, yy,
                     (mat - d).days / 365.25, 0.0))
    return pd.DataFrame(rows, columns=["date", "isin", "coupon", "maturity", "green", "clean", "dirty", "yield",
                                       "years", "resid_bp"])


@pytest.fixture(scope="module")
def synth():
    """Un seul titre, livrable Bund (8,5-10,5 ans à la livraison), rendement en marche aléatoire de 3 bp/jour,
    courbe Svensson plate à 2 %."""
    dates = pd.bdate_range("2020-01-02", periods=150)
    y = 1.0 + np.cumsum(np.random.default_rng(0).normal(0, 0.03, len(dates)))
    panel = _panel(CTD, 6.0, MAT, dates, y)
    sv = pd.DataFrame({"date": dates, "B0": 2.0, "B1": 0.0, "B2": 0.0, "B3": 0.0, "T1": 1.0, "T2": 5.0})
    b = H.day_bonds(panel, pd.DataFrame({"isin": [CTD], "issue": [2019]}))
    fut = H.futures(b, sv)
    return H.events(b, fut, sv), fut


def test_ctd_dv01_and_key_rate_hedge_equal_cf(synth):
    ev, _ = synth
    assert len(ev) > 50 and set(ev["bucket"]) == {"FGBL"}
    cf = ev["cf_FGBL"].to_numpy()
    for name in ("B1", "B3"):
        w = H.weights(ev, name)
        assert np.allclose(w[:, 2], cf, rtol=1e-9) and not w[:, [0, 1, 3]].any()


def test_bond_equal_to_ctd_hedges_to_near_zero(synth):
    ev, _ = synth
    naked = H.residual(ev, np.zeros((len(ev), 4)), 1)
    for name in ("B1", "B2", "B3"):
        res = H.residual(ev, H.weights(ev, name), 1)
        assert np.sqrt(np.mean(res ** 2)) < 0.02 * np.sqrt(np.mean(naked ** 2))
        assert np.abs(res).max() < 0.2  # bp


def test_regression_beta_is_cf_less_carry(synth):
    ev, _ = synth
    # ΔF ≈ Δ(sale) × e^{rh} / CF : beta = CF × e^{−rh}, rh ≤ 2 % × 0,25
    assert np.allclose(ev["w_B2_FGBL"] / ev["cf_FGBL"], 1, atol=0.01)


def test_futures_price_is_ctd_forward_over_cf(synth):
    _, fut = synth
    assert (fut["contract"] == "FGBL").all() and (fut["isin"] == CTD).all() and fut["ctd"].all()
    assert fut["cf"].between(0.99, 1.01).all()  # coupon 6 % = coupon notionnel


def test_isolated_spike_rejected_level_shift_kept():
    b = pd.DataFrame({"isin": "x", "date": pd.bdate_range("2020-01-01", periods=6),
                      "resid_bp": [0.0, 1.0, -52.0, 0.5, 30.0, 31.0]})
    assert H.spikes(b).tolist() == [False, False, True, False, True, False]


def test_roll_and_deliveries():
    assert H.deliveries(pd.Timestamp("2020-02-20"), 2) == [pd.Timestamp("2020-03-10"), pd.Timestamp("2020-06-10")]
    assert H.active(pd.Timestamp("2020-02-20")) == pd.Timestamp("2020-03-10")
    assert H.active(pd.Timestamp("2020-03-01")) == pd.Timestamp("2020-06-10")  # 9 jours avant : contrat suivant
    assert H.deliveries(pd.Timestamp("2026-11-12"), 1) == [pd.Timestamp("2026-12-10")]


def test_issue_year_from_bbssy_titles():
    raw = pd.DataFrame({"isin": list("abcd"), "title": [
        "a / Kurs / 1,800 / Anl.v.2022 (2053) Syndikatsverfahren", "b / Kurs / 2,400 / Bundesobl.v.2023(28)",
        "c / Kurs / 0,000 / Bundesobl.Ser.181 v.2020(25)", "d / Kurs / 3,000 / Bundesschatzanw. v.26(28)"]})
    assert H.static(raw)["issue"].tolist() == [2022, 2023, 2020, 2026]


def test_lookahead_method_is_refused(synth):
    ev, _ = synth
    cheat = lambda e, hist: np.column_stack([np.zeros(len(e)), np.zeros(len(e)),  # noqa: E731
                                             np.full(len(e), len(hist) / 100.0), np.zeros(len(e))])
    with pytest.raises(PermissionError):
        H.run_method(cheat, ev, ev)
    w = H.run_method(H.baseline("B1"), ev, ev)
    assert np.allclose(w, H.weights(ev, "B1"))


def test_test_dates_refused_before_loop_closes(monkeypatch):
    monkeypatch.setattr(H, "loop_closed", lambda: False)
    H.guard_dates(pd.DataFrame({"date": [pd.Timestamp("2022-12-30")]}))
    with pytest.raises(PermissionError):
        H.guard_dates(pd.DataFrame({"date": [pd.Timestamp("2023-01-02")]}))
    assert H.cutoff() == pd.Timestamp("2022-12-31")


def test_freeze_blocks_while_loop_open_and_only_warns_after_closure(monkeypatch, capsys):
    monkeypatch.setattr(H, "frozen_ok", lambda: ["src/bund_rv.py"])
    monkeypatch.setattr(H, "loop_closed", lambda: False)
    assert not H.freeze_gate() and "REJET" in capsys.readouterr().err
    monkeypatch.setattr(H, "loop_closed", lambda: True)
    monkeypatch.setattr(H, "_git", lambda *a: "53ceb39")
    assert H.freeze_gate() and "53ceb39" in capsys.readouterr().err
    monkeypatch.setattr(H, "frozen_ok", lambda: [])
    assert H.freeze_gate()


def test_keep_rule_needs_one_percent_and_five_folds():
    inc = {y: {"h1": 1.0} for y in range(7)}
    assert H.decide(inc, {y: {"h1": 0.98} for y in range(7)})[0] == "keep"
    assert H.decide(inc, {y: {"h1": 0.995} for y in range(7)})[0] == "discard"           # < 1 %
    assert H.decide(inc, {y: {"h1": 0.9 if y < 4 else 1.01} for y in range(7)})[0] == "discard"  # 4 plis sur 7


def test_score_is_mean_of_bucket_rms():
    ev = pd.DataFrame({"bucket": ["FGBS", "FGBS", "FGBL"]})
    s, b = H.score(ev, np.array([3.0, 4.0, 1.0]))
    assert b["FGBS"] == pytest.approx(np.sqrt(12.5)) and s == pytest.approx((np.sqrt(12.5) + 1) / 2)
    assert H.score(ev, np.array([3.0, 4.0, 1.0]), no_schatz=True)[0] == 1.0


def test_dm_one_sided_detects_better_method():
    rng = np.random.default_rng(1)
    ev = pd.DataFrame({"date": np.repeat(pd.bdate_range("2023-01-02", periods=200), 5), "bucket": "FGBL"})
    e = rng.normal(size=len(ev))
    assert H.dm_hln(0.5 * e, e, ev)[1] < 0.01
    assert H.dm_hln(2 * e, e, ev)[1] > 0.99


def test_pricer_model_price_at_quoted_yield(tmp_path, monkeypatch, capsys):
    dates = pd.bdate_range("2020-01-02", periods=3)
    p = _panel(CTD, 6.0, MAT, dates, [1.0, 1.1, 1.2]).assign(model=[1.0, 1.1, 1.2], z=np.nan, carry_bp=0.0, roll_bp=0.0)
    monkeypatch.setattr(R, "PANEL", tmp_path / "p.parquet")
    p.to_parquet(R.PANEL)
    assert H.cmd_price(CTD, "2020-01-03") == 0
    out = capsys.readouterr().out
    assert f"clean {p['clean'][1]:.3f}  rendement 1.100" in out.split("modèle : ")[1]
