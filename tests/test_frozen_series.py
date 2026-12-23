"""Futures figés : lus depuis leur fichier local, jamais téléchargés ni réécrits."""

import pandas as pd
import pytest

from src import data_market as M
from src import panel as P

FROZEN = ["brent_futures", "ttf", "wheat", "copper", "gold"]


@pytest.fixture
def market_dir(monkeypatch, tmp_path):
    def no_network(*args, **kwargs):
        raise AssertionError("appel réseau")

    monkeypatch.setattr(M, "RAW_DIR", tmp_path)
    monkeypatch.setattr(P, "MKT_DIR", tmp_path)
    monkeypatch.setattr(M, "SERIES", [s for s in M.SERIES if s.key in FROZEN])
    monkeypatch.setattr(M.requests, "get", no_network)
    return tmp_path


def _write(directory, key):
    df = pd.DataFrame({"date": pd.to_datetime(["2026-11-26", "2026-11-27"]), "series": key,
                       "value": [1.0, 2.0], "source": "local"})
    df.to_parquet(directory / f"{key}.parquet", index=False)


def _state(directory):
    return {p.name: (p.read_bytes(), p.stat().st_mtime_ns) for p in directory.iterdir()}


def test_present_series_are_read(market_dir):
    for key in FROZEN:
        _write(market_dir, key)
    assert set(M.load_all()["series"]) == set(FROZEN)
    for key in FROZEN:
        assert P._load_price(key, pd.Timestamp("2026-11-27")).tolist() == [1.0, 2.0]


def test_refresh_keeps_the_files_and_says_so(market_dir, capsys):
    for key in FROZEN:
        _write(market_dir, key)
    before = _state(market_dir)
    M.fetch_all()
    assert _state(market_dir) == before
    lines = capsys.readouterr().out.splitlines()
    for key in FROZEN:
        assert any(line.startswith(f"{key}:") and "figée" in line for line in lines)


@pytest.mark.parametrize("key", FROZEN)
def test_missing_series_is_named(market_dir, key):
    for other in FROZEN:
        if other != key:
            _write(market_dir, other)
    message = rf"{key}\b.*n'est plus téléchargée"
    with pytest.raises(FileNotFoundError, match=message):
        P._load_price(key, pd.Timestamp("2026-11-27"))
    with pytest.raises(FileNotFoundError, match=message):
        M.load_all()
    with pytest.raises(SystemExit, match=message):
        M.fetch_all()
    assert not (market_dir / f"{key}.parquet").exists()
