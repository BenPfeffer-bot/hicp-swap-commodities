"""need() : skip sur un clone neuf, échec quand le pipeline vient de tourner (REQUIRE_DATA=1)."""
import pytest
from conftest import ROOT, need


def test_need_skips_by_default(monkeypatch):
    monkeypatch.delenv("REQUIRE_DATA", raising=False)
    with pytest.raises(pytest.skip.Exception):
        need(ROOT / "data/absent.parquet")


def test_need_fails_when_data_required(monkeypatch):
    monkeypatch.setenv("REQUIRE_DATA", "1")
    with pytest.raises(pytest.fail.Exception, match="data/absent.parquet"):
        need(ROOT / "data/absent.parquet")


def test_need_passes_when_present(monkeypatch):
    monkeypatch.setenv("REQUIRE_DATA", "1")
    need(ROOT / "pyproject.toml")
