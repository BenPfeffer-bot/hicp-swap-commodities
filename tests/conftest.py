import os
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]

# Fixtures qui lisent data/ ou .team/reports/ : leurs tests reçoivent le marqueur `data`.
DATA_FIXTURES = {"be", "quotes", "ctrl", "panel", "full", "saved", "smoke", "hds",
                 "releases", "calendar", "histories", "sample"}
# Fixtures qui reconstruisent le panel (build_panel) : marqueur `slow`.
SLOW_FIXTURES = {"full"}


def need(*paths: Path) -> None:
    """Skip le test si une sortie du pipeline manque (clone neuf, CI) ; échec si REQUIRE_DATA=1."""
    missing = [Path(p) for p in paths if not Path(p).exists()]
    if missing:
        names = ", ".join(str(p.relative_to(ROOT)) for p in missing)
        if os.environ.get("REQUIRE_DATA") == "1":
            pytest.fail(f"absent alors que REQUIRE_DATA=1 : {names}")
        pytest.skip(f"absent : {names} — lancer scripts/reproduce.sh")


def pytest_collection_modifyitems(items):
    for item in items:
        names = set(getattr(item, "fixturenames", ()))
        if names & DATA_FIXTURES:
            item.add_marker(pytest.mark.data)
        if names & SLOW_FIXTURES:
            item.add_marker(pytest.mark.slow)
        if item.path.name.startswith("test_ml"):
            item.add_marker(pytest.mark.ml)


@pytest.fixture
def root() -> Path:
    return ROOT
