from unittest.mock import Mock, call

import pandas as pd
import pytest
import requests

from src import breakeven as B
from src import daily_sheet as D

pytestmark = pytest.mark.parametrize("caller", ["daily_sheet", "breakeven"])
PARAMS = ["BETA0", "BETA1", "BETA2", "BETA3", "TAU1", "TAU2"]
KEY = "B.U2.EUR.4F.G_N_A.SV_C_YM." + "+".join(PARAMS)
DAYS = ["2026-10-01", "2026-10-02", "2026-12-21"]


def observations(*days):
    return pd.DataFrame(
        [(day, name, float(i)) for day in days for i, name in reversed(list(enumerate(PARAMS)))],
        columns=["TIME_PERIOD", "DATA_TYPE_FM", "OBS_VALUE"],
    )


@pytest.fixture
def cache(tmp_path, monkeypatch):
    path = tmp_path / "curve.parquet"
    monkeypatch.setattr(B, "ROOT", tmp_path)
    monkeypatch.setitem(B.RAW_FILES, "ecb_sv", path)
    monkeypatch.setattr(D, "FILES", {"ecb_sv": path})
    return path


@pytest.fixture
def refresh(caller, cache):
    if caller == "daily_sheet":
        return lambda: D.load_raw(asof=D.parse_asof("2026-12-23T13:15"), refresh=True)["ecb_sv"]
    return lambda: B._cache("ecb_sv", True, B._fetch_ecb_sv)


def test_refresh_replaces_unreadable_cache(refresh, cache, monkeypatch):
    cache.write_bytes(b"broken parquet")
    monkeypatch.setattr(B, "_ecb_csv", lambda *a, **kw: observations(*DAYS))
    result = refresh()
    pd.testing.assert_frame_equal(pd.read_parquet(cache), result)
    assert list(result.columns) == ["date", *B.SV_COLS]
    assert result.iloc[0, 1:].tolist() == list(range(6))


def test_refresh_skips_only_incomplete_days(refresh, monkeypatch, capsys):
    partial = observations(*DAYS).drop(index=6)
    monkeypatch.setattr(B, "_ecb_csv", Mock(side_effect=[observations(*DAYS[:2]), partial]))
    refresh()
    assert refresh().date.tolist() == pd.to_datetime([DAYS[0], DAYS[2]]).tolist()
    assert "journées incomplètes retirées : 1" in capsys.readouterr().out


def test_each_refresh_fetches_full_history_and_recovers_omitted_date(refresh, monkeypatch):
    fetch = Mock(side_effect=[observations(DAYS[0], DAYS[2]), observations(*DAYS)])
    monkeypatch.setattr(B, "_ecb_csv", fetch)
    assert refresh().date.tolist() == pd.to_datetime([DAYS[0], DAYS[2]]).tolist()
    assert refresh().date.tolist() == pd.to_datetime(DAYS).tolist()
    assert fetch.call_args_list == [call(B.ECB_YC.format(key=KEY), detail="dataonly")] * 2


@pytest.mark.parametrize("bad", [
    observations(),
    observations(DAYS[0]).iloc[1:],
    observations(DAYS[0], DAYS[1]).drop(index=[0, 7]),
], ids=["empty", "missing-series", "no-complete-day"])
def test_invalid_refresh_preserves_cache(caller, refresh, cache, monkeypatch, capsys, bad):
    monkeypatch.setattr(B, "_ecb_csv", Mock(side_effect=[observations(*DAYS), bad]))
    original = refresh()
    before = cache.read_bytes()
    if caller == "daily_sheet":
        pd.testing.assert_frame_equal(refresh(), original)
        assert "cache conservé" in capsys.readouterr().err
    else:
        with pytest.raises(RuntimeError):
            refresh()
    assert cache.read_bytes() == before


def test_empty_http_body(refresh, cache, monkeypatch):
    response = requests.Response()
    response.status_code = 204
    monkeypatch.setattr(B, "_get", lambda *a, **kw: response)
    with pytest.raises(RuntimeError):
        refresh()
    assert not cache.exists()


def test_refresh_accepts_five_incomplete_days(refresh, monkeypatch, capsys):
    days = pd.bdate_range("2026-10-01", periods=7)
    data = observations(*days)
    partial = data[data.TIME_PERIOD.isin(days[:2]) | (data.DATA_TYPE_FM == "BETA0")]
    monkeypatch.setattr(B, "_ecb_csv", Mock(return_value=partial))
    assert refresh().date.tolist() == days[:2].tolist()
    assert "journées incomplètes retirées : 5" in capsys.readouterr().out


@pytest.mark.parametrize("size", [7, 5700])
def test_truncated_tau2_preserves_cache_then_recovers(caller, refresh, cache, monkeypatch, capsys, size):
    days = pd.bdate_range("2004-09-06", periods=size + 1)
    original = observations(*days[:-1]).sort_values(["DATA_TYPE_FM", "TIME_PERIOD"])
    truncated = original.iloc[:5 * size + 1]
    monkeypatch.setattr(B, "_ecb_csv", Mock(side_effect=[original, truncated, observations(*days)]))
    saved = refresh()
    before = cache.read_bytes()
    if caller == "daily_sheet":
        pd.testing.assert_frame_equal(refresh(), saved)
        assert "cache conservé" in capsys.readouterr().err
    else:
        with pytest.raises(RuntimeError, match=f"{size - 1} journées incomplètes sur {size} dates reçues"):
            refresh()
    assert cache.read_bytes() == before
    assert refresh().date.tolist() == days.tolist()
    assert pd.read_parquet(cache).date.tolist() == days.tolist()
