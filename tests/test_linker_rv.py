"""Écran valeur relative Bund€i (`src/linker_rv.py`) sur des points morts synthétiques."""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest
from conftest import need

from src import linker_rv as L

I23, I26, I30, I46 = "DE0001030542", "DE0001030567", "DE0001030559", "DE0001030575"


def frame(isins, start="2016-01-04", n=200, seed=0) -> pd.DataFrame:
    rng = np.random.default_rng(seed)
    d = pd.bdate_range(start, periods=n)
    return pd.DataFrame([{"date": t, "isin": i, "b_sa": 1.0 + 0.1 * k + rng.normal(0, 0.02)}
                         for t in d for k, i in enumerate(isins)])


def test_resid_sign_and_zero_sum():
    bl = frame([I26, I30, I46])
    bl.loc[bl["isin"] == I30, "b_sa"] -= 0.5  # point mort du 2030 sous les autres : linker bon marché
    p = L.rv(bl)
    assert np.allclose(p.groupby("date")["resid_bp"].sum(), 0)
    assert (p.loc[p["isin"] == I30, "resid_bp"] > 0).all()


def test_pure_slope_gives_zero_resid():
    bl = frame([I26, I30, I46])
    mat = bl["isin"].map(lambda i: pd.Timestamp(L.B.BONDS[i]["maturity"]))
    slope = 0.01 + 0.005 * np.sin(bl["date"].rank(method="dense") / 10)  # pente qui varie de jour en jour
    bl["b_sa"] = 1.5 + slope * (mat - bl["date"]).dt.days / 365.25
    assert np.allclose(L.rv(bl)["resid_bp"], 0, atol=1e-9)


def test_two_bonds_give_no_resid():
    assert L.rv(frame([I26, I30]))["resid_bp"].isna().all()


def test_zscore_protocol():
    p = L.rv(frame([I26, I30, I46]))
    g = p[p["isin"] == I46].reset_index(drop=True)
    assert g["z"].iloc[: L.W - 1].isna().all() and g["z"].iloc[L.W - 1:].notna().all()
    x = g["resid_bp"].iloc[100 - L.W + 1: 101]
    assert g["z"].iloc[100] == pytest.approx((x.iloc[-1] - x.mean()) / x.std())


def test_no_look_ahead():
    bl = frame([I26, I30, I46])
    cut = bl["date"].unique()[120]
    late = bl.copy()
    late.loc[late["date"] > cut, "b_sa"] += np.random.default_rng(1).normal(0, 1, (late["date"] > cut).sum())
    a, b = (q[q["date"] <= cut] for q in (L.rv(bl), L.rv(late)))
    pd.testing.assert_frame_equal(a.reset_index(drop=True), b.reset_index(drop=True))


def test_missing_alive_bond_blanks_the_day_and_is_skipped():
    bl = frame([I26, I30, I46])
    day = bl["date"].unique()[150]
    p = L.rv(bl[~((bl["date"] == day) & (bl["isin"] == I30))])
    assert p.loc[p["date"] == day, ["resid_bp", "z"]].isna().all().all()
    full = L.rv(bl[bl["date"] != day])
    nxt = bl["date"].unique()[151]
    assert p.set_index(["date", "isin"]).loc[nxt, "z"].tolist() == pytest.approx(
        full.set_index(["date", "isin"]).loc[nxt, "z"].tolist())


def test_basket_change_restarts_z():
    p = L.rv(frame([I23, I26, I30, I46], start="2021-10-01", n=250))
    cut = pd.Timestamp("2022-04-15")  # le 2023 passe sous un an
    assert p.loc[(p["isin"] == I23) & (p["date"] >= cut), "resid_bp"].isna().all()
    after = p[(p["isin"] == I26) & (p["date"] >= cut)].reset_index(drop=True)
    assert after["z"].iloc[: L.W - 1].isna().all() and after["z"].iloc[L.W - 1:].notna().all()


def test_not_yet_issued_bond_is_not_missing():
    bl = frame([I23, I26, I30, I46])
    late_start = bl["date"].unique()[50]
    p = L.rv(bl[(bl["isin"] != I46) | (bl["date"] >= late_start)])
    assert p.loc[p["date"] < late_start, "resid_bp"].notna().all()


def test_screen(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(L, "BOND_LEVEL", tmp_path / "absent.parquet")
    assert L.cmd_screen() == 1
    path = tmp_path / "bond_level.parquet"
    frame([I26, I30, I46]).to_parquet(path)
    monkeypatch.setattr(L, "BOND_LEVEL", path)
    assert L.cmd_screen() == 0
    out = capsys.readouterr().out
    assert all(i in out for i in (I26, I30, I46)) and "3 titres" in out
    assert "papillon 2026/2030/2046 : 2030 " in out


@pytest.fixture(scope="module")
def saved() -> pd.DataFrame:
    need(L.BOND_LEVEL)
    return L.rv(pd.read_parquet(L.BOND_LEVEL))


def test_real_panel(saved):
    v = saved.dropna(subset=["resid_bp"])
    assert np.allclose(v.groupby("date")["resid_bp"].sum(), 0, atol=1e-9)
    assert (v.groupby("date").size() >= 3).all()
    assert saved["z"].notna().sum() > 1000
