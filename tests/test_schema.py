"""Contrat de colonnes des parquets partagés, vérifié à l'écriture (sans données)."""
import numpy as np
import pandas as pd
import pytest

from src import schema, surprise


def _be(**over) -> pd.DataFrame:
    df = pd.DataFrame({"date": pd.to_datetime(["2020-01-02", "2020-01-02"]), "tenor": ["5y", "10y"],
                       "be_zc": [0.8, np.nan], "n_bonds": [2, 2], "flag_interp": [True, True],
                       "issuer": ["DE", "DE"]})
    return df.assign(**over)


def test_valid_frame_passes():
    schema.check_frame(_be(), schema.BREAKEVEN)


def test_missing_column_raises():
    with pytest.raises(ValueError, match="be_zc"):
        schema.check_frame(_be().drop(columns="be_zc"), schema.BREAKEVEN)


def test_duplicate_key_raises():
    with pytest.raises(ValueError, match="doublons"):
        schema.check_frame(_be(tenor=["10y", "10y"]), schema.BREAKEVEN)


def test_out_of_range_raises():
    with pytest.raises(ValueError, match="be_zc"):
        schema.check_frame(_be(be_zc=[0.8, 7.0]), schema.BREAKEVEN)


def test_duplicate_index_raises_when_no_key():
    p = pd.DataFrame({c: [1.0, 2.0] for c in schema.PANEL.columns},
                     index=pd.to_datetime(["2020-01-02", "2020-01-02"]))
    with pytest.raises(ValueError, match="index"):
        schema.check_frame(p, schema.PANEL)


def test_releases_contract_matches_writer():
    assert set(schema.RELEASES.columns) <= set(surprise.COLUMNS)
