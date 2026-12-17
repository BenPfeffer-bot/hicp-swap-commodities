"""Contrat de colonnes des parquets partagés, vérifié juste avant chaque écriture.

Une colonne renommée ou une clé dupliquée échoue chez le producteur, pas dans un test aval.
"""
from __future__ import annotations

from dataclasses import dataclass, field

import pandas as pd


@dataclass(frozen=True)
class Schema:
    name: str
    columns: tuple[str, ...]                    # colonnes obligatoires (d'autres sont admises)
    key: tuple[str, ...] = ()                   # clé unique ; vide = index unique
    ranges: dict[str, tuple[float, float]] = field(default_factory=dict)  # bornes, NaN admis


def check_frame(df: pd.DataFrame, s: Schema) -> None:
    missing = [c for c in s.columns if c not in df.columns]
    if missing:
        raise ValueError(f"{s.name} : colonnes manquantes {missing}")
    dup = df.duplicated(list(s.key)) if s.key else df.index.duplicated()
    if dup.any():
        raise ValueError(f"{s.name} : {int(dup.sum())} doublons sur {list(s.key) or 'index'}")
    for col, (lo, hi) in s.ranges.items():
        bad = ~df[col].dropna().between(lo, hi)
        if bad.any():
            raise ValueError(f"{s.name} : {col} hors [{lo}, {hi}] ({int(bad.sum())} valeurs)")


BREAKEVEN = Schema("breakeven.parquet", ("date", "tenor", "be_zc", "n_bonds", "flag_interp", "issuer"),
                   key=("date", "tenor", "issuer"), ranges={"be_zc": (-1.0, 5.0)})
RELEASES = Schema("releases.parquet", ("release_date", "indicator", "ref_period", "actual", "proxy_forecast",
                                       "surprise", "surprise_z", "date_source", "vintage"),
                  key=("indicator", "ref_period"))
CONTROLS = Schema("controls.parquet", ("date", "series", "value", "unit", "source", "after_bbk"),
                  key=("series", "date"))
PANEL = Schema("panel.parquet", ("be_10y", "dbe_10y", "be_5y", "dbe_5y", "lp_brent", "r_brent"))
OFFICIAL_RELEASES = Schema("official_releases.csv", ("country", "ref_period", "stage", "value", "unit", "source",
                                                     "published_at_utc", "note"),
                           key=("country", "ref_period", "source"))
