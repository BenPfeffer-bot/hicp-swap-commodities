from unittest.mock import Mock

import pandas as pd
import pytest
import requests

from src import breakeven as B
from src import daily_sheet as D

SOURCES = {
    "linkers": (B, "_fetch_linkers"),
    "bbk_sv": (B, "_fetch_bbk_sv"),
    "ecb_sv": (B, "_fetch_ecb_sv"),
    "estr": (D, "_fetch_estr"),
}


def frame(*dates):
    return pd.DataFrame({"date": pd.to_datetime(list(dates)), "value": 2.4})


@pytest.fixture(params=SOURCES)
def source(request, tmp_path, monkeypatch):
    name = request.param
    path = tmp_path / f"{name}.parquet"
    fetch = Mock(return_value=frame("2026-12-22"))
    module, attr = SOURCES[name]
    monkeypatch.setattr(module, attr, fetch)
    monkeypatch.setattr(D, "FILES", {name: path})
    return name, path, fetch


@pytest.mark.parametrize("source", ["ecb_sv", "estr"], indirect=True)
@pytest.mark.parametrize("asof, ecb, estr", [
    ("2026-12-23T07:15", "2026-12-21", "2026-12-21"),
    ("2026-12-23T09:15", "2026-12-21", "2026-12-22"),
    ("2026-12-23T13:15", "2026-12-22", "2026-12-22"),
    ("2026-12-21T07:15", "2026-12-17", "2026-12-17"),
    ("2026-12-28T13:15", "2026-12-24", "2026-12-24"),
])
def test_refresh_ecb_only_when_published_date_is_missing(source, capsys, asof, ecb, estr):
    name, path, fetch = source
    due = {"ecb_sv": ecb, "estr": estr}[name]
    asof = D.parse_asof(asof)
    current = frame(due, "2026-12-10")
    current.to_parquet(path)
    pd.testing.assert_frame_equal(D.load_raw(asof=asof, refresh=True)[name], current)
    fetch.assert_not_called()
    assert capsys.readouterr().err == ""

    frame("2026-12-10").to_parquet(path)
    fetch.return_value = current
    pd.testing.assert_frame_equal(D.load_raw(asof=asof, refresh=True)[name], current)
    fetch.assert_called_once_with()
    pd.testing.assert_frame_equal(pd.read_parquet(path), current)


@pytest.mark.parametrize("source", ["linkers", "bbk_sv"], indirect=True)
def test_refresh_always_downloads_bundesbank_sources(source):
    _, path, fetch = source
    frame("2026-12-22").to_parquet(path)
    D.load_raw(asof=D.parse_asof("2026-12-23T07:15"), refresh=True)
    fetch.assert_called_once_with()


@pytest.mark.parametrize("source", ["linkers"], indirect=True)
@pytest.mark.parametrize("missing", ["KCP", "REN"])
def test_next_refresh_repairs_partial_linker_quotes(source, missing):
    name, path, fetch = source
    full = frame("2026-12-22", "2026-12-22").assign(isin="DE0001030559", item=["REN", "KCP"], value=[1.0, 100.0])
    partial = full[full.item != missing].reset_index(drop=True)
    fetch.side_effect = [partial, full]
    first = D.load_raw(asof=D.parse_asof("2026-12-23T07:15"), refresh=True)
    pd.testing.assert_frame_equal(first[name], partial)
    second = D.load_raw(asof=D.parse_asof("2026-12-23T13:15"), refresh=True)
    assert fetch.call_count == 2
    pd.testing.assert_frame_equal(second[name], full)
    pd.testing.assert_frame_equal(pd.read_parquet(path), full)


@pytest.mark.parametrize("invalid", ["unreadable", "empty", "no-date"])
def test_refresh_replaces_unusable_cache(source, invalid):
    name, path, fetch = source
    if invalid == "unreadable":
        path.write_bytes(b"broken parquet")
    elif invalid == "empty":
        frame().to_parquet(path)
    else:
        pd.DataFrame({"value": [1]}).to_parquet(path)
    D.load_raw(asof=D.parse_asof("2026-12-23T13:15"), refresh=True)
    fetch.assert_called_once_with()
    pd.testing.assert_frame_equal(pd.read_parquet(path), fetch.return_value)


def test_failed_download_keeps_stale_cache_and_warns(source, capsys):
    name, path, fetch = source
    cached = frame("2026-12-21")
    cached.to_parquet(path)
    fetch.side_effect = requests.ReadTimeout
    result = D.load_raw(asof=D.parse_asof("2026-12-23T13:15"), refresh=True)
    fetch.assert_called_once_with()
    pd.testing.assert_frame_equal(result[name], cached)
    assert f"{name} : téléchargement échoué (ReadTimeout), cache conservé" in capsys.readouterr().err


def test_later_observation_does_not_cover_a_missing_publication(source):
    name, path, fetch = source
    frame("2026-12-21", "2026-12-23").to_parquet(path)
    result = D.load_raw(asof=D.parse_asof("2026-12-23T13:15"), refresh=True)
    fetch.assert_called_once_with()
    pd.testing.assert_frame_equal(result[name], fetch.return_value)


def test_main_refreshes_ecb_only_after_publication(tmp_path, monkeypatch):
    path = tmp_path / "ecb.parquet"
    frame("2026-12-21").to_parquet(path)
    monkeypatch.setattr(D, "FILES", {"ecb_sv": path})
    fetch = Mock(return_value=frame("2026-12-22"))
    monkeypatch.setattr(B, "_fetch_ecb_sv", fetch)
    monkeypatch.setattr(D, "sheet", lambda asof, raw: pd.DataFrame(columns=D.COLUMNS))
    assert D.main(["--asof", "2026-12-23T07:15", "--refresh"]) == 0
    fetch.assert_not_called()
    assert D.main(["--asof", "2026-12-23T13:15", "--refresh"]) == 0
    fetch.assert_called_once_with()


@pytest.fixture
def estr_cache(tmp_path, monkeypatch):
    path = tmp_path / "estr.parquet"
    monkeypatch.setattr(D, "FILES", {"estr": path})
    return path


@pytest.mark.parametrize("bad", ["INF", "-INF", "2.3\n2026-12-22,2.4", "2.4\n2026-12-22,2.4"])
def test_invalid_estr_download_preserves_cache_then_recovers(estr_cache, monkeypatch, capsys, bad):
    old = frame("2026-12-21")
    old.to_parquet(estr_cache)
    before = estr_cache.read_bytes()
    header = "TIME_PERIOD,OBS_VALUE\n"
    get = Mock(side_effect=[
        Mock(text=header + f"2026-12-22,{bad}\n"),
        Mock(text=header + "2026-12-21,2.4\n2026-12-22,2.4\n2026-12-23,\n"),
    ])
    monkeypatch.setattr(B, "_get", get)
    first = D.load_raw(asof=D.parse_asof("2026-12-23T13:15"), refresh=True)
    pd.testing.assert_frame_equal(first["estr"], old)
    assert estr_cache.read_bytes() == before
    assert "estr : téléchargement échoué (RuntimeError), cache conservé" in capsys.readouterr().err
    expected = frame("2026-12-21", "2026-12-22")
    second = D.load_raw(asof=D.parse_asof("2026-12-23T18:15"), refresh=True)
    pd.testing.assert_frame_equal(second["estr"], expected)
    pd.testing.assert_frame_equal(pd.read_parquet(estr_cache), expected)
    D.load_raw(asof=D.parse_asof("2026-12-23T21:15"), refresh=True)
    assert get.call_count == 2


@pytest.mark.parametrize("values", [[float("inf")], [2.3, 2.4]])
def test_refresh_replaces_invalid_estr_cache_even_when_current(estr_cache, monkeypatch, values):
    pd.DataFrame({"date": pd.Timestamp("2026-12-22"), "value": values}).to_parquet(estr_cache)
    get = Mock(return_value=Mock(text="TIME_PERIOD,OBS_VALUE\n2026-12-22,2.4\n"))
    monkeypatch.setattr(B, "_get", get)
    result = D.load_raw(asof=D.parse_asof("2026-12-23T13:15"), refresh=True)
    get.assert_called_once()
    pd.testing.assert_frame_equal(result["estr"], frame("2026-12-22"))
    pd.testing.assert_frame_equal(pd.read_parquet(estr_cache), frame("2026-12-22"))


def test_invalid_estr_cache_is_not_a_fallback(estr_cache, monkeypatch):
    frame("2026-12-22").assign(value=float("inf")).to_parquet(estr_cache)
    monkeypatch.setattr(B, "_get", Mock(side_effect=requests.ReadTimeout))
    with pytest.raises(RuntimeError, match="ni cache"):
        D.load_raw(asof=D.parse_asof("2026-12-23T13:15"), refresh=True)


@pytest.mark.parametrize("hour, calls", [("07:15", 0), ("13:15", 1)])
def test_load_raw_without_asof_uses_current_paris_time(tmp_path, monkeypatch, hour, calls):
    now = D.parse_asof(f"2026-12-23T{hour}")
    monkeypatch.setattr(D, "parse_asof", Mock(return_value=now))
    path = tmp_path / "ecb.parquet"
    cached = frame("2026-12-21")
    cached.to_parquet(path)
    monkeypatch.setattr(D, "FILES", {"ecb_sv": path})
    fetch = Mock(return_value=frame("2026-12-22"))
    monkeypatch.setattr(B, "_fetch_ecb_sv", fetch)
    pd.testing.assert_frame_equal(D.load_raw()["ecb_sv"], cached)
    fetch.assert_not_called()
    refreshed = D.load_raw(refresh=True)["ecb_sv"]
    assert fetch.call_count == calls
    pd.testing.assert_frame_equal(refreshed, fetch.return_value if calls else cached)
