"""La clé FRED (paramètre de requête) ne doit jamais apparaître dans les erreurs affichées."""
import pytest
import requests

from src import data_macro, data_market

KEY = "abcdef0123456789abcdef0123456789"


def _refused(url, params=None, **kw):
    q = "&".join(f"{k}={v}" for k, v in (params or {}).items())
    raise requests.ConnectionError(f"HTTPSConnectionPool(host='api.stlouisfed.org'): Max retries exceeded "
                                   f"with url: /fred/series/observations?{q}")


def _assert_no_key(exc, capsys):
    out, err = capsys.readouterr()
    assert KEY not in str(exc.value) + out + err
    assert "ConnectionError" in str(exc.value)


def test_market_fetch_hides_fred_key(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(data_market, "RAW_DIR", tmp_path)
    monkeypatch.setattr(data_market, "SERIES", [data_market.Series("x", "fred", "T10YIE", "us_be", "d")])
    monkeypatch.setattr(data_market, "_fred_key", lambda: KEY)
    monkeypatch.setattr(data_market.requests, "get", _refused)
    with pytest.raises(SystemExit) as exc:
        data_market.fetch_all()
    _assert_no_key(exc, capsys)


def test_macro_fetch_hides_fred_key(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(data_macro, "RAW_DIR", tmp_path)
    monkeypatch.setattr(data_macro, "RAW", [data_macro.RawSeries("x", "alfred", "CPIAUCSL")])
    monkeypatch.setattr(data_macro, "_fred_key", lambda: KEY)
    monkeypatch.setattr(data_macro.requests, "get", _refused)
    with pytest.raises(SystemExit) as exc:
        data_macro.fetch_all()
    _assert_no_key(exc, capsys)
