"""Méthode de couverture d'un RFQ en futures : le seul fichier que la boucle d'amélioration modifie (protocole,
`docs/rfq-hedge.md`). Point de départ : la barre (meilleure baseline sur les plis de développement).

hedge(ev, hist) -> tableau (len(ev), 4) : nominal de FGBS, FGBM, FGBL, FGBX vendu par unité de nominal du titre.
- ev : colonnes ex-ante `rfq_hedge.EXANTE` (veille de cotation de t0 au plus tard).
- hist : événements passés avec leur résultat à 1 jour (`rfq_hedge.HIST`). Une ligne n'est utilisable pour t0 que si
  end1 < t0, ou end1 < 1er janvier de l'année de t0 pour un ajustement par pli ; l'évaluateur le vérifie.
Interdits : paramètre propre à un titre ou à une date, indicatrice de calendrier, statistique sur tout le développement.

Méthode : B3 (durées partielles) × λ par tranche de maturité, λ = pente sans constante du P&L du titre sur le P&L de
la couverture B3 (en bp de DV01), réestimée au 1er de chaque mois sur les 12 mois précédents (end1 < 1er du mois),
sur les seules lignes qui avaient le même jeu de contrats disponibles que l'événement.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from src import rfq_hedge as H

K = H.K
WINDOW = pd.DateOffset(months=12)


def _avail(df: pd.DataFrame) -> np.ndarray:
    return np.isfinite(df[[f"fdv01_{k}" for k in K]].to_numpy()) @ (1 << np.arange(len(K)))


def _fit(past: pd.DataFrame) -> dict:
    w = H.weights(past, "B3")
    y = (past["dprice1"] - past["fund1"]).to_numpy() / past["dv01"].to_numpy()
    x = np.where(w == 0, 0.0, w * past[[f"dF1_{k}" for k in K]].to_numpy()).sum(axis=1) / past["dv01"].to_numpy()
    out, av = {}, _avail(past)
    for b in K:
        for a in np.unique(av):
            m = (past["bucket"] == b).to_numpy() & (av == a)
            if m.sum() >= 250:
                out[b, a] = float(x[m] @ y[m] / (x[m] @ x[m]))
    return out


def hedge(ev: pd.DataFrame, hist: pd.DataFrame) -> np.ndarray:
    w = H.weights(ev, "B3").copy()
    month = ev["date"].dt.to_period("M").dt.start_time
    for m0 in month.unique():
        lam = _fit(hist[(hist["end1"] < m0) & (hist["end1"] >= m0 - WINDOW)])
        for (b, a), g in lam.items():
            m = ((month == m0) & (ev["bucket"] == b)).to_numpy() & (_avail(ev) == a)
            w[m] *= g
    return w
