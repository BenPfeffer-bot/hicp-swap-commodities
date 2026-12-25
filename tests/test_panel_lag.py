import pandas as pd
import pytest

from src import panel as P


@pytest.fixture
def lag_panel(tmp_path, monkeypatch):
    dates = pd.to_datetime(["2024-03-27", "2024-03-28", "2024-04-02", "2024-04-03", "2024-04-04", "2024-04-08"])
    be = pd.DataFrame(index=dates)
    for t in P.TENORS:
        be[[f"be_{t}", f"be_ecb_{t}", f"be_gap_{t}"]] = 2.0
        be[f"be_lag_{t}"] = [2.0, 2.1, 2.3, 2.4, 2.5, 2.6]
        flags = [False, True, False, t == "5y", True, True]
        be[f"lag_first_release_{t}"] = pd.Series(flags, index=dates, dtype="boolean")
    monkeypatch.setattr(P, "load_breakeven", lambda end: be)
    monkeypatch.setattr(P, "PRICES", {})
    monkeypatch.setattr(P, "RATES", {})
    monkeypatch.setattr(P, "CTRL_PATH", tmp_path / "controls.parquet")
    monkeypatch.setattr(P, "load_releases", lambda end: pd.DataFrame(columns=["release_date", "indicator"]))
    monkeypatch.setattr(P, "REPORT_DIR", tmp_path)
    return P.build_panel()


def test_lag_change_tracks_both_endpoints_on_the_target_calendar(lag_panel):
    for t in P.TENORS:
        assert not lag_panel.loc["2024-04-02", f"lag_first_release_{t}"]
        assert lag_panel.loc["2024-04-02", f"dbe_lag_{t}"] == pytest.approx(20)
        flag = lag_panel[f"dlag_first_release_{t}"]
        assert flag.loc["2024-04-02"]  # Only March 28, the previous TARGET day, was recovered.
        assert flag.loc["2024-03-28"]
        assert flag.loc["2024-04-03"] == (t == "5y")
        assert flag.loc["2024-04-04"]
        assert flag.isna().equals(lag_panel[f"dbe_lag_{t}"].isna())


def test_panel_report_excludes_lag_levels_changes_and_flags_from_prediction(lag_panel):
    rules = P.write_report(lag_panel).read_text().split("## Règles")[1]
    exclusion = next(line for line in rules.splitlines() if "exclus des tests prédictifs" in line)
    for name in ("be_lag_*", "dbe_lag_*", "lag_first_release_*", "dlag_first_release_*"):
        assert f"`{name}`" in exclusion
    assert "premières publications" in rules
    assert "jour TARGET précédent" in rules
