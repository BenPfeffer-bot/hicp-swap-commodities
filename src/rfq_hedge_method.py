"""Méthode de couverture d'un RFQ en futures : le seul fichier que la boucle d'amélioration modifie (protocole,
`docs/rfq-hedge.md`). Point de départ : la barre (meilleure baseline sur les plis de développement).

hedge(ev, hist) -> tableau (len(ev), 4) : nominal de FGBS, FGBM, FGBL, FGBX vendu par unité de nominal du titre.
- ev : colonnes ex-ante `rfq_hedge.EXANTE` (veille de cotation de t0 au plus tard).
- hist : événements passés avec leur résultat à 1 jour (`rfq_hedge.HIST`). Une ligne n'est utilisable pour t0 que si
  end1 < t0, ou end1 < 1er janvier de l'année de t0 pour un ajustement par pli ; l'évaluateur le vérifie.
Interdits : paramètre propre à un titre ou à une date, indicatrice de calendrier, statistique sur tout le développement.

Méthode : B3 (durées partielles) × λ par classe de maturité restante (bornes BINS), λ = pente sans constante du P&L du titre sur le P&L de
la couverture B3 (en bp de DV01), réestimée chaque jour sur les 24 mois précédents (end1 < t0), poids de demi-vie 3 mois.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from src import rfq_hedge as H

K = H.K
WINDOW = pd.DateOffset(months=24)
HALF_LIFE = 91.0  # jours
BINS = [1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 12, 15, 20, 25, 30, 35, np.inf]


def _bin(df: pd.DataFrame) -> np.ndarray:
    return np.digitize(df["years"].to_numpy(), BINS)


def _daily(past: pd.DataFrame) -> pd.DataFrame:
    """Sommes par (end1, classe) : Σ x·y, Σ x², n ; x = P&L de la couverture B3, y = P&L du titre, en bp de DV01."""
    w = H.weights(past, "B3")
    y = (past["dprice1"] - past["fund1"]).to_numpy() / past["dv01"].to_numpy()
    x = np.where(w == 0, 0.0, w * past[[f"dF1_{k}" for k in K]].to_numpy()).sum(axis=1) / past["dv01"].to_numpy()
    d = pd.DataFrame({"end1": past["end1"].to_numpy(), "bin": _bin(past), "xy": x * y, "xx": x * x, "n": 1})
    return d.groupby(["end1", "bin"], as_index=False).sum()


def hedge(ev: pd.DataFrame, hist: pd.DataFrame) -> np.ndarray:
    w = H.weights(ev, "B3").copy()
    agg = _daily(hist)
    end, b = agg["end1"].to_numpy(), agg["bin"].to_numpy()
    xy, xx, n = (agg[c].to_numpy() for c in ("xy", "xx", "n"))
    eb = _bin(ev)
    for d in ev["date"].unique():
        dn = np.datetime64(d, "us")
        m = (end < dn) & (end >= np.datetime64(d - WINDOW, "us"))
        k = 0.5 ** ((dn - end[m]) / np.timedelta64(1, "D") / HALF_LIFE)
        nb = np.bincount(b[m], n[m], minlength=len(BINS) + 1)
        lam = np.bincount(b[m], k * xy[m], minlength=len(BINS) + 1) / np.bincount(b[m], k * xx[m], minlength=len(BINS) + 1)
        rows = (ev["date"] == d).to_numpy()
        g = np.where(nb >= 250, lam, 1.0)[eb[rows]]
        w[rows] *= g[:, None]
    return w
