"""Valeur relative Bund€i : point mort de chaque titre contre la courbe nominale Svensson Bundesbank, écart aux autres
Bund€i du jour, z-score. Même protocole que l'ancien `bund_rv` (fenêtre, seuil, rien après t). Données publiques.

Entrée : `bond_level.parquet` de `python -m src.breakeven build` (b_sa = point mort continu %, corrigé de la saisonnalité).
Sortie `rv(bl)` : date, isin, maturity, years, b_sa, resid_bp (> 0 = point mort sous la moyenne du jour = linker bon
marché contre le nominal), basket (titres vivants du jour), z.
Choix et limites : `docs/assumptions.md`, section « Valeur relative Bund€i ».
Usage : python -m src.linker_rv screen   (après `python -m src.breakeven build`)
"""
from __future__ import annotations

import sys

import pandas as pd

from src import breakeven as B

BOND_LEVEL = B.REPORT_DIR / "bond_level.parquet"
W, Z_IN = 60, 2.0  # protocole bund_rv (c578dde:src/bund_rv.py), repris tel quel avant tout résultat


def zscore(x: pd.Series) -> pd.Series:
    """(x − moyenne) / écart-type sur les W dernières observations valides, celle du jour comprise : rien après t."""
    v = x.dropna()
    r = v.rolling(W)
    return ((v - r.mean()) / r.std()).reindex(x.index)


def rv(bl: pd.DataFrame) -> pd.DataFrame:
    """Vivant à t = déjà coté à t et à plus d'un an de l'échéance. Résidu NaN pour tous un jour où un titre vivant manque
    (la moyenne ne change pas de panier) ou s'il en reste moins de 2 ; z repart à chaque changement de panier."""
    b = bl.pivot(index="date", columns="isin", values="b_sa").sort_index()
    mat = pd.Series({i: pd.Timestamp(B.BONDS[i]["maturity"]) for i in b.columns})
    under_1y = pd.DataFrame(b.index.to_numpy()[:, None] >= (mat - pd.DateOffset(years=1)).to_numpy(),
                            index=b.index, columns=b.columns)
    alive = b.notna().cummax() & ~under_1y
    b = b.where(alive)
    n = alive.sum(axis=1)
    resid = -100 * b.sub(b.mean(axis=1), axis=0)
    resid[(b.notna().sum(axis=1) < n) | (n < 2)] = float("nan")
    basket = alive.apply(lambda r: ",".join(r.index[r]), axis=1).rename("basket")
    p = pd.concat([b.stack().rename("b_sa"), resid.stack().rename("resid_bp")], axis=1)
    p = p[alive.stack()].reset_index().join(basket, on="date").sort_values(["isin", "date"], ignore_index=True)
    p.insert(2, "maturity", p["isin"].map(mat))
    p.insert(3, "years", (p["maturity"] - p["date"]).dt.days / 365.25)
    p["z"] = p.groupby(["isin", "basket"])["resid_bp"].transform(zscore)
    return p


def cmd_screen() -> int:
    if not BOND_LEVEL.exists():
        print(f"absent : {BOND_LEVEL} — lancer `python -m src.breakeven build`", file=sys.stderr)
        return 1
    p = rv(pd.read_parquet(BOND_LEVEL))
    d = p["date"].max()
    t = p[p["date"] == d].sort_values("z", ascending=False)
    t = t.assign(signal=t["z"].map(lambda z: "bon marché" if z > Z_IN else "cher" if z < -Z_IN else ""))
    print(f"Bund€i au {d.date()} : résidu = moyenne du jour des points morts − point mort du titre (bp, > 0 = linker "
          f"bon marché contre le nominal), z sur {W} obs., signal |z| > {Z_IN}. Panier : {t['basket'].iloc[0]}.")
    print(t[["isin", "maturity", "years", "b_sa", "resid_bp", "z", "signal"]].to_string(
        index=False, float_format=lambda v: f"{v:.2f}", formatters={"maturity": lambda m: f"{m.date()}"}))
    return 0


if __name__ == "__main__":
    if sys.argv[1:] != ["screen"]:
        print("usage: python -m src.linker_rv screen", file=sys.stderr)
        sys.exit(2)
    sys.exit(cmd_screen())
