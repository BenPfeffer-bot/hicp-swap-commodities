"""Courbe zéro-coupon HICPxT **synthétique** : point mort cash Bund€i + ι + saisonnalité (pas de cotation ZCIS publique).

Formules et formes de données : `docs/assumptions.md`, section « Courbe ZC HICPxT synthétique ».
Usage : python -m src.zc_curve build   (après `python -m src.breakeven build`)
        python -m src.zc_curve iota    (sensibilité du dernier jour à ι, sans rien écrire)
        python -m src.zc_curve strict  (écart avec les seuls fixings à date de publication connue, sans rien écrire)
"""
from __future__ import annotations

import sys
from collections.abc import Callable
from pathlib import Path

import numpy as np
import pandas as pd

from src import breakeven as B

VENDOR = Path(__file__).resolve().parents[1] / "vendor"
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
UNDATED = "date de publication inconnue"
SNAPSHOTS = {"hicpxt_zc_synth_curve": "hicpxt_zc_synth_curve.csv",
             "hicpxt_zc_synth_forwards": "hicpxt_zc_synth_forwards.csv",
             "hicpxt_zc_synth_carry": "hicpxt_zc_synth_carry.csv"}
PREFIXES = {"hicpxt_zc_synth_curve": ("zc_", "index_", "extrap_"), "hicpxt_zc_synth_forwards": ("fwd_",),
            "hicpxt_zc_synth_carry": ("carry1m_",)}


class _MissingFixings(ValueError):
    """The source lacks the series needed to splice the two index bases."""


def load_fixings(path: Path = FIXINGS, strict: bool = False) -> pd.Series:
    """Fixings HICPxT publiés en premier (final, révision 0), indexés par 1er du mois, exprimés en base 2025=100.

    Base 2015=100 jusqu'à 2025-12, base 2025=100 ensuite ; la partie 2015 est remise en base 2025 par un
    facteur constant (100 / moyenne 2025), sans effet sur les variations ni les ratios à l'intérieur d'une base. Au
    raccord, il les change : décembre 2025 vaut 100,5964 au lieu des 100,61 publiés, soit environ 1,34 bp en
    variation mensuelle simple sur janvier 2026.
    `strict` : seulement les mois dont la date de publication (`published_on`) est connue.
    """
    if not path.stat().st_size:
        raise _MissingFixings(f"fichier vide {path.name}")
    f = pd.read_csv(path, dtype=str)
    f = f[(f["vintage"] == "final") & (f["revision"] == "0")]
    by_base = {b: pd.Series(g["value"].astype(float).to_numpy(), index=pd.PeriodIndex(g["ref_month"], freq="M")
                            .to_timestamp()).sort_index() for b, g in f.groupby("base")}
    for b, s in by_base.items():
        if s.index.duplicated().any():
            raise ValueError(f"{path.name} : plusieurs fixings révision 0 pour un même mois en base {b}")
    if not {"2015=100", "2025=100"} <= by_base.keys():
        raise _MissingFixings(f"base de fixings manquante dans {path.name}")
    old, new = by_base["2015=100"], by_base["2025=100"]
    old = old[old.index < REBASE_MONTH]
    if 2025 not in old.index.year:
        raise _MissingFixings(f"année de raccord manquante dans {path.name}")
    out = pd.concat([old * 100 / old["2025"].mean(), new[new.index >= REBASE_MONTH]])
    if strict:
        dated = set(f.dropna(subset=["published_on"])[["base", "ref_month"]].itertuples(index=False, name=None))
        out = out[[("2015=100" if m < REBASE_MONTH else "2025=100", f"{m:%Y-%m}") in dated for m in out.index]]
    return out


def cash_pillars(bl: pd.DataFrame) -> pd.DataFrame:
    """b_sa (% continu) interpolé aux piliers par date, plat hors de [lo, hi] (durées résiduelles extrêmes cotées) ;
    rien si un titre en vie manque ce jour-là."""
    bl = bl.dropna(subset=["b_sa"])
    life = B._bond_lives(bl)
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


def build(cp: pd.DataFrame, fix: pd.Series, iota_bp: dict[int, float] = IOTA_BP,
          known: Callable[[pd.Timestamp], pd.Timestamp] = B.last_known_month) -> pd.DataFrame:
    """Table longue (date, series_id, value) depuis les piliers cash et les fixings ; saute les dates sans I_B, sans I_L
    ou sans les douze mois calendaires de la saisonnalité."""
    iota = np.array([iota_bp[p] for p in PILLARS]) / 1e4
    lns_cache: dict[pd.Timestamp, pd.Series] = {}
    rows = []
    for d, cash, lo, hi in zip(cp["date"], cp[list(PILLARS)].to_numpy(dtype=float), cp["lo"], cp["hi"]):
        L = known(d)
        base, after = ((d.to_period("M") - k).to_timestamp() for k in (3, 2))
        if after > L or not {base, after, L} <= set(fix.index):
            continue
        if L not in lns_cache:
            try:
                lns_cache[L] = B.seasonal_logs(fix, L, years=SEASONAL_YEARS)
            except ValueError:
                continue
        z = np.log1p(np.expm1(cash / 100) + iota)
        for sid, v in curve_day(z, lns_cache[L], base.month, fix[base], fix[after]).items():
            rows.append((d, sid, v))
        rows += [(d, f"extrap_synth_hicpxt_{p}y", float(not lo <= p <= hi)) for p in PILLARS]
    return pd.DataFrame(rows, columns=["date", "series_id", "value"])


def label_undated(long: pd.DataFrame, undated: pd.DatetimeIndex) -> pd.DataFrame:
    """Ajoute `fixings_publication` : UNDATED si un fixing d'un mois de `undated` entre dans la valeur, vide sinon.

    Le carry et les indices attendus lisent la fenêtre de saisonnalité, de L − 10 ans (base de la première variation)
    à L. À un nombre entier d'années la saisonnalité s'annule : l'indice ne lit que I_B, les taux et forwards rien."""
    last = {d: B.last_known_month(d) for d in long["date"].unique()}
    window = {d: ((undated >= L - pd.DateOffset(years=SEASONAL_YEARS)) & (undated <= L)).any() for d, L in last.items()}
    base = {d: L - pd.DateOffset(months=1) in undated for d, L in last.items()}
    sid = long["series_id"]
    hit = np.select([sid.isin([f"index_synth_hicpxt_{k}m" for k in INDEX_MONTHS if k % 12 == 0]),
                     sid.str.startswith(("index_", "carry1m_"))],
                    [long["date"].map(base), long["date"].map(window)], False)
    return long.assign(fixings_publication=np.where(hit, UNDATED, ""))


def index_ratios(long: pd.DataFrame, fix: pd.Series) -> pd.DataFrame:
    """Indices attendus en rapport à I_B : sans niveau, donc sans la moyenne 2025 du rebasage, connue en 2026 seulement."""
    i_base = long["date"].map({d: fix[B.last_known_month(d) - pd.DateOffset(months=1)] for d in long["date"].unique()})
    return long.assign(value=long["value"].where(~long["series_id"].str.startswith("index_"), long["value"] / i_base))


def _curve_from_raw(raw: dict[str, pd.DataFrame], fix: pd.Series) -> pd.DataFrame:
    bl = B.bond_level(raw)
    if not bl.empty:
        curve = build(cash_pillars(bl), fix)
        if not curve.empty:
            return curve
    return pd.DataFrame({"date": raw["linkers"]["date"].iloc[:0], "series_id": "", "value": np.nan})


def strict_curve(raw: dict[str, pd.DataFrame]) -> pd.DataFrame:
    """Contrôle : la même courbe avec les seuls fixings datés, dans la saisonnalité de b_sa (à la place de la série
    Eurostat courante, sans dates) comme dans celle de la courbe. Commence quand douze variations sont connues ; indices en rapport à I_B."""
    fix = load_fixings(strict=True)
    L = raw["linkers"]["date"].map(B.last_known_month)
    base = L - pd.DateOffset(months=1)
    eligible = L.isin(fix.index) & base.isin(fix.index)
    for last in L[eligible].unique():
        try:
            B.seasonal_logs(fix, last)
        except ValueError:
            eligible &= L != last
    linkers = raw["linkers"][eligible]
    hicpxt = pd.DataFrame({"month": fix.index, "hicpxt": fix.to_numpy()})
    curve = _curve_from_raw({**raw, "linkers": linkers, "hicpxt": hicpxt}, fix)
    return index_ratios(curve, fix)


def strict_gap(normal: pd.DataFrame, strict: pd.DataFrame) -> pd.DataFrame:
    """Écart strict − normal par série sur les dates communes, en bp (indices : écart relatif)."""
    j = strict.merge(normal, on=["date", "series_id"], suffixes=("", "_normal"))
    j = j[~j["series_id"].str.startswith("extrap_")]
    diff, sid = j["value"] - j["value_normal"], j["series_id"]
    bp = pd.Series(np.select([sid.str.startswith("carry1m_"), sid.str.startswith("index_")],
                             [diff, 1e4 * diff / j["value_normal"]], 100 * diff), index=j.index)
    a = bp.abs().groupby(sid, sort=False)
    return pd.DataFrame({"jours": a.size(), "moyen": bp.groupby(sid, sort=False).mean(), "médiane |·|": a.median(),
                         "p95 |·|": a.quantile(0.95), "max |·|": a.max()})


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
    fix = load_fixings()
    long = label_undated(build(cp, fix), fix.index.difference(load_fixings(strict=True).index))
    print(f"dates sans I_B, sans I_L ou sans saisonnalité dans {FIXINGS.relative_to(B.ROOT)} : {len(cp) - long['date'].nunique()}")
    print(f"dates avec « {UNDATED} » : {long.loc[long['fixings_publication'] == UNDATED, 'date'].nunique()}")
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


def cmd_strict() -> int:
    # Both curves use only Bundesbank rates. Skip the optional ECB pricing in bond_level.
    raw = {**B._load_raw(), "ecb_sv": pd.DataFrame(columns=["date", *B.SV_COLS])}
    issues = B._missing_pricing_inputs(raw)
    if issues:
        print("Comparaison indisponible, " + ", ".join(issues) + ". Lancer `python -m src.breakeven fetch --refresh`.",
              file=sys.stderr)
        return 1
    strict = strict_curve(raw)
    if strict.empty:
        print("Aucune date stricte disponible.")
        return 0
    fix = load_fixings()
    t = strict_gap(index_ratios(_curve_from_raw(raw, fix), fix), strict)
    print(f"strict − normal (bp), {strict['date'].min().date()} → {strict['date'].max().date()}\n")
    print(t.round(2).to_string())
    return 0


if __name__ == "__main__":
    cmds = {"build": cmd_build, "iota": cmd_iota, "strict": cmd_strict}
    if len(sys.argv) != 2 or sys.argv[1] not in cmds:
        print("usage: python -m src.zc_curve build|iota|strict", file=sys.stderr)
        sys.exit(2)
    sys.exit(cmds[sys.argv[1]]())
