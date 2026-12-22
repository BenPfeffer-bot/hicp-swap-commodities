"""Valeur relative Bund€i : point mort de chaque titre contre la courbe nominale Svensson Bundesbank, écart aux autres
Bund€i du jour, z-score. Même protocole que l'ancien `bund_rv` (fenêtre, seuil, rien après t). Données publiques.

Entrée : `bond_level.parquet` de `python -m src.breakeven build` (b_sa = point mort continu %, corrigé de la saisonnalité).
Sortie `rv(bl)` : date, isin, maturity, years, b_sa, resid_bp (> 0 = point mort sous la droite en maturité ajustée le
jour même sur les Bund€i vivants = linker bon marché contre le nominal), basket (titres vivants du jour), z.
Choix et limites : `docs/assumptions.md`, section « Valeur relative Bund€i ».
Usage : python -m src.linker_rv screen   (après `python -m src.breakeven build`)
"""
from __future__ import annotations

import sys

import pandas as pd

from src import breakeven as B

BOND_LEVEL = B.REPORT_DIR / "bond_level.parquet"
W, Z_IN = 60, 2.0  # protocole bund_rv (b62b1a2:src/bund_rv.py), repris tel quel avant tout résultat


def zscore(x: pd.Series) -> pd.Series:
    """(x − moyenne) / écart-type sur les W dernières observations valides, celle du jour comprise : rien après t."""
    v = x.dropna()
    r = v.rolling(W)
    return ((v - r.mean()) / r.std()).reindex(x.index)


def rv(bl: pd.DataFrame) -> pd.DataFrame:
    """Vivant à t = déjà coté à t et à plus d'un an de l'échéance. Résidu = écart à la droite des moindres carrés de b_sa
    en maturité résiduelle du jour (retire niveau et pente). NaN pour tous un jour où un titre vivant manque (la droite ne
    change pas de panier) ou s'il en reste moins de 3 ; z repart à chaque changement de panier."""
    b = bl.pivot(index="date", columns="isin", values="b_sa").sort_index()
    mat = pd.Series({i: pd.Timestamp(B.BONDS[i]["maturity"]) for i in b.columns})
    under_1y = pd.DataFrame(b.index.to_numpy()[:, None] >= (mat - pd.DateOffset(years=1)).to_numpy(),
                            index=b.index, columns=b.columns)
    alive = b.notna().cummax() & ~under_1y
    b = b.where(alive)
    n = alive.sum(axis=1)
    y = (pd.DataFrame(mat.to_numpy()[None, :] - b.index.to_numpy()[:, None], index=b.index, columns=b.columns)
         .apply(lambda c: c.dt.days) / 365.25).where(b.notna())
    dy, db = y.sub(y.mean(axis=1), axis=0), b.sub(b.mean(axis=1), axis=0)
    slope = (dy * db).sum(axis=1) / (dy**2).sum(axis=1)
    resid = -100 * (db - dy.mul(slope, axis=0))
    resid[(b.notna().sum(axis=1) < n) | (n < 3)] = float("nan")
    basket = alive.apply(lambda r: ",".join(r.index[r]), axis=1).rename("basket")
    p = pd.concat([b.stack().rename("b_sa"), resid.stack().rename("resid_bp")], axis=1)
    p = p[alive.stack()].reset_index().join(basket, on="date").sort_values(["isin", "date"], ignore_index=True)
    p.insert(2, "maturity", p["isin"].map(mat))
    p.insert(3, "years", (p["maturity"] - p["date"]).dt.days / 365.25)
    p["z"] = p.groupby(["isin", "basket"])["resid_bp"].transform(zscore)
    return p


def signal(z: float) -> str:
    return "bon marché" if z > Z_IN else "cher" if z < -Z_IN else ""


def cmd_screen() -> int:
    if not BOND_LEVEL.exists():
        print(f"absent : {BOND_LEVEL} — lancer `python -m src.breakeven build`", file=sys.stderr)
        return 1
    p = rv(pd.read_parquet(BOND_LEVEL))
    d = p["date"].max()
    t = p[p["date"] == d].sort_values("z", ascending=False)
    t = t.assign(signal=t["z"].map(signal))
    k = t["basket"].iloc[0]
    since = p.loc[p["basket"] == k, "date"].min()  # entrées et sorties définitives : un panier ne revient pas
    print(f"Bund€i au {d.date()} : résidu = droite en maturité du jour − point mort du titre (bp) ; signal = titre cher "
          f"ou bon marché par rapport à son historique sur {W} obs. (z), pas le signe du résidu ; "
          f"|z| > {Z_IN} = classement, pas un test à 5 %. "
          f"Panier : {len(k.split(','))} titres depuis le {since.date()}.")
    print(t[["isin", "maturity", "years", "b_sa", "resid_bp", "z", "signal"]].to_string(
        index=False, float_format=lambda v: f"{v:.2f}", formatters={"maturity": lambda m: f"{m.date()}"}))
    if len(t) == 3:  # 1 degré de liberté : une seule idée, le corps du papillon contre ses deux ailes
        w = t.sort_values("years")
        body = w.iloc[1]
        z = f"{body['z']:.2f}".replace("-", "−").replace(".", ",")
        print(f"\npapillon {'/'.join(str(m.year) for m in w['maturity'])} : {body['maturity'].year} "
              f"{body['signal'] or 'ni cher ni bon marché'}, z {z}")
    return 0


if __name__ == "__main__":
    if sys.argv[1:] != ["screen"]:
        print("usage: python -m src.linker_rv screen", file=sys.stderr)
        sys.exit(2)
    sys.exit(cmd_screen())
