"""Instantané d'observations du point mort (forme partagée avec inflation-trading-model)."""
import hashlib
import os
import tomllib

import numpy as np
import pandas as pd

from src import breakeven

COLUMNS = ["series_id", "ref_period", "value", "available_at", "source_key", "vintage", "sha256"]


def test_snapshot_columns_utc_and_sha(tmp_path):
    raw = tmp_path / "raw.parquet"
    raw.write_bytes(b"raw input")
    os.utime(raw, (1700000000,) * 2)
    be = pd.DataFrame({"date": pd.to_datetime(["2026-11-26", "2026-11-27", "2026-11-27"]),
                       "tenor": ["10y", "10y", "5y"], "be_zc": [2.01, 2.03, np.nan]})

    path = breakeven.write_snapshot(be, tmp_path / "snap", [raw])

    df = pd.read_csv(path)
    assert list(df.columns) == COLUMNS
    assert len(df) == 2 and set(df["series_id"]) == {"be_zc_de_10y"}
    at = pd.to_datetime(df["available_at"])
    assert str(at.dt.tz) == "UTC"
    assert (at > pd.to_datetime(df["ref_period"]).dt.tz_localize("UTC")).all()
    assert set(df["vintage"]) == {"2023-11-14"}
    assert set(df["sha256"]) == {hashlib.sha256(b"raw input").hexdigest()}
    sources = tomllib.loads((tmp_path / "snap" / "SOURCES.toml").read_text())
    entry = sources[df["source_key"].iloc[0]]
    assert entry["path"] == path.name
    assert entry["sha256"] == hashlib.sha256(path.read_bytes()).hexdigest()
