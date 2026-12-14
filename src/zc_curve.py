"""Courbe zéro-coupon HICPxT **synthétique** : point mort cash Bund€i + ι + saisonnalité (pas de cotation ZCIS publique).

Formules et formes de données : `docs/assumptions.md`, section « Courbe ZC HICPxT synthétique ».
Usage : python -m src.zc_curve build   (après `python -m src.breakeven build`)
        python -m src.zc_curve iota    (sensibilité du dernier jour à ι, sans rien écrire)
"""
from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pandas as pd

from src import breakeven as B

VENDOR = B.ROOT / "vendor"
FIXINGS = VENDOR / "iice" / "HICPXT_EA.csv"
# Base 2025=100 publiée à partir de 2026-01 ; avant, ses lignes « révision 0 » sont la série actuelle rebasée.
REBASE_MONTH = pd.Timestamp("2026-01-01")
BOND_LEVEL = B.REPORT_DIR / "bond_level.parquet"

PILLARS = (1, 2, 5, 10)
# Écart swap − cash (bp) par pilier. 0 par défaut : sans cotation ZCIS publique, aucune valeur à calibrer.
IOTA_BP = {1: 0.0, 2: 0.0, 5: 0.0, 10: 0.0}
FORWARDS = ((1, 2), (2, 5), (5, 10))
# ι parallèle sur les piliers, grille fixée avant tout calcul (docs/assumptions.md, « Sensibilité à ι »).
IOTA_GRID_BP = (-30, -20, -10, 0, 10, 20, 30)
IOTA_SERIES = (*(f"zc_synth_hicpxt_{p}y" for p in PILLARS), "fwd_synth_hicpxt_1y1y", "fwd_synth_hicpxt_5y5y")
INDEX_MONTHS = (*range(2, 25), 60, 120)  # B+1 = L est déjà publié : pas de valeur de modèle pour k = 1
SEASONAL_YEARS = 10
SNAPSHOTS = {"hicpxt_zc_synth_curve": "hicpxt_zc_synth_curve.csv",
             "hicpxt_zc_synth_forwards": "hicpxt_zc_synth_forwards.csv",
             "hicpxt_zc_synth_carry": "hicpxt_zc_synth_carry.csv"}
PREFIXES = {"hicpxt_zc_synth_curve": ("zc_", "index_", "extrap_"), "hicpxt_zc_synth_forwards": ("fwd_",),
            "hicpxt_zc_synth_carry": ("carry1m_",)}


def load_fixings(path: Path = FIXINGS) -> pd.Series:
    """Fixings HICPxT publiés en premier (final, révision 0), indexés par 1er du mois, exprimés en base 2025=100.

    Base 2015=100 jusqu'à 2025-12, base 2025=100 ensuite ; la partie 2015 est remise en base 2025 par un
    facteur constant (100 / moyenne 2025), qui ne change ni les variations mensuelles ni les ratios.
    """
    f = pd.read_csv(path, dtype=str)
    f = f[(f["vintage"] == "final") & (f["revision"] == "0")]
    by_base = {b: pd.Series(g["value"].astype(float).to_numpy(), index=pd.PeriodIndex(g["ref_month"], freq="M")
                            .to_timestamp()).sort_index() for b, g in f.groupby("base")}
    for b, s in by_base.items():
        if s.index.duplicated().any():
            raise ValueError(f"{path.name} : plusieurs fixings révision 0 pour un même mois en base {b}")
    old, new = by_base["2015=100"], by_base["2025=100"]
    old = old[old.index < REBASE_MONTH]
    return pd.concat([old * 100 / old["2025"].mean(), new[new.index >= REBASE_MONTH]])


def cash_pillars(bl: pd.DataFrame) -> pd.DataFrame:
    """b_sa (% continu) interpolé aux piliers par date, plat hors de [lo, hi] (durées résiduelles extrêmes cotées) ;
    rien si un titre en vie manque ce jour-là."""
    bl = bl.dropna(subset=["b_sa"])
    life = {i: (g["date"].min(), g["date"].max()) for i, g in bl.groupby("isin")}
    rows = []
    for d, g in bl.groupby("date"):
        alive = {i for i, (first, last) in life.items() if first <= d <= last}
        if len(g) < 2 or alive - set(g["isin"]):
            continue
        g = g.sort_values("resid_y")
        x, y = g["resid_y"].to_numpy(), g["b_sa"].to_numpy()
        rows.append({"date": d, **{p: float(np.interp(p, x, y)) for p in PILLARS},
                     "lo": x[0], "hi": x[-1]})
    return pd.DataFrame(rows, columns=["date", *PILLARS, "lo", "hi"])


def curve_day(z: np.ndarray, lns: pd.Series, base_month: int, i_base: float, i_next: float) -> dict[str, float]:
    """Un jour : z = taux continus aux PILLARS (années depuis la base B), lns = ln S par mois calendaire 1..12,
    i_base = I_B, i_next = I_{B+1} publié. Retourne {series_id: valeur}."""
    T = np.array(PILLARS, dtype=float)

    def ln_ratio(k: int) -> float:  # ln Î(B+k) − ln I_B
        return float(np.interp(k / 12, T, z)) * k / 12 + lns[(base_month - 1 + k) % 12 + 1] - lns[base_month]

    out = {}
    for p in PILLARS:
        today = np.expm1(ln_ratio(12 * p) / p)
        nxt = np.expm1((ln_ratio(12 * p + 1) + np.log(i_base / i_next)) / p)
        out[f"zc_synth_hicpxt_{p}y"] = 100 * today
        out[f"carry1m_synth_hicpxt_{p}y"] = 1e4 * (nxt - today)
    for a, b in FORWARDS:
        out[f"fwd_synth_hicpxt_{a}y{b - a}y"] = 100 * np.expm1((ln_ratio(12 * b) - ln_ratio(12 * a)) / (b - a))
    for k in INDEX_MONTHS:
        out[f"index_synth_hicpxt_{k}m"] = i_base * np.exp(ln_ratio(k))
    return out


def build(cp: pd.DataFrame, fix: pd.Series, iota_bp: dict[int, float] = IOTA_BP) -> pd.DataFrame:
    """Table longue (date, series_id, value) depuis les piliers cash et les fixings ; saute les dates sans I_B ou I_L."""
    iota = np.array([iota_bp[p] for p in PILLARS]) / 1e4
    lns_cache: dict[pd.Timestamp, pd.Series] = {}
    rows = []
    for d, cash, lo, hi in zip(cp["date"], cp[list(PILLARS)].to_numpy(dtype=float), cp["lo"], cp["hi"]):
        L = B.last_known_month(d)
        base = (d.to_period("M") - 3).to_timestamp()
        if base not in fix.index or L not in fix.index:
            continue
        if L not in lns_cache:
            lns_cache[L] = B.seasonal_logs(fix, L, years=SEASONAL_YEARS)
        z = np.log1p(np.expm1(cash / 100) + iota)
        for sid, v in curve_day(z, lns_cache[L], base.month, fix[base], fix[L]).items():
            rows.append((d, sid, v))
        rows += [(d, f"extrap_synth_hicpxt_{p}y", float(not lo <= p <= hi)) for p in PILLARS]
    return pd.DataFrame(rows, columns=["date", "series_id", "value"])


def iota_sensitivity(cp: pd.DataFrame, fix: pd.Series) -> pd.DataFrame:
    """Dernier jour de cp : IOTA_SERIES (%) par ι de IOTA_GRID_BP (bp, même valeur à chaque pilier)."""
    day = cp.tail(1)
    return pd.DataFrame({i: build(day, fix, dict.fromkeys(PILLARS, float(i))).set_index("series_id")["value"]
                         for i in IOTA_GRID_BP}).T.loc[:, list(IOTA_SERIES)].rename_axis("iota_bp")


def write_snapshots(long: pd.DataFrame, out_dir: Path = B.SNAPSHOT_DIR, inputs: list[Path] | None = None,
                    vintage_from: list[Path] | None = None) -> list[Path]:
    raw = sorted(B.RAW_FILES.values())
    inputs = [*raw, FIXINGS] if inputs is None else inputs
    obs = long.dropna(subset=["value"]).rename(columns={"date": "ref_period"})
    return [B.write_observations(obs[obs["series_id"].str.startswith(PREFIXES[key])], out_dir / name, key,
                                 inputs, raw if vintage_from is None else vintage_from)
            for key, name in SNAPSHOTS.items()]


def cmd_build() -> int:
    if not BOND_LEVEL.exists():
        print(f"absent : {BOND_LEVEL.relative_to(B.ROOT)} — lancer `python -m src.breakeven build`", file=sys.stderr)
        return 1
    cp = cash_pillars(pd.read_parquet(BOND_LEVEL))
    long = build(cp, load_fixings())
    print(f"dates sans fixing de base ou sans I_L dans {FIXINGS.relative_to(B.ROOT)} : {len(cp) - long['date'].nunique()}")
    for p in write_snapshots(long):
        print(f"écrit {p.relative_to(B.ROOT)}")
    last = long["date"].max()
    print(f"{last.date()} :", long[long["date"] == last].set_index("series_id")["value"]
          .filter(regex="^(zc|fwd|carry|extrap)").round(3).to_dict())
    return 0


def cmd_iota() -> int:
    if not BOND_LEVEL.exists():
        print(f"absent : {BOND_LEVEL.relative_to(B.ROOT)} — lancer `python -m src.breakeven build`", file=sys.stderr)
        return 1
    cp = cash_pillars(pd.read_parquet(BOND_LEVEL))
    t = iota_sensitivity(cp, load_fixings())
    names = [c.split("_")[-1] for c in IOTA_SERIES]
    print(f"{cp['date'].iloc[-1].date()}, niveau à ι = 0 (%) et écart à ι = 0 (bp)\n")
    print("| ι (bp) | " + " | ".join(names) + " |\n|---|" + "---|" * len(names))
    for i, row in t.iterrows():
        cells = row if i == 0 else (row - t.loc[0]) * 100
        print(f"| {i:+d} | " + " | ".join(f"{v:.3f}" if i == 0 else f"{v:+.2f}" for v in cells) + " |")
    return 0


if __name__ == "__main__":
    cmds = {"build": cmd_build, "iota": cmd_iota}
    if len(sys.argv) != 2 or sys.argv[1] not in cmds:
        print("usage: python -m src.zc_curve build|iota", file=sys.stderr)
        sys.exit(2)
    sys.exit(cmds[sys.argv[1]]())
