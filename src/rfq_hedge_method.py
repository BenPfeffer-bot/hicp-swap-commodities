"""Méthode de couverture d'un RFQ en futures : le seul fichier que la boucle d'amélioration modifie (protocole,
`docs/rfq-hedge.md`). Point de départ : la barre (meilleure baseline sur les plis de développement).

hedge(ev, hist) -> tableau (len(ev), 4) : nominal de FGBS, FGBM, FGBL, FGBX vendu par unité de nominal du titre.
- ev : colonnes ex-ante `rfq_hedge.EXANTE` (veille de cotation de t0 au plus tard).
- hist : événements passés avec leur résultat à 1 jour (`rfq_hedge.HIST`). Une ligne n'est utilisable pour t0 que si
  end1 < t0, ou end1 < 1er janvier de l'année de t0 pour un ajustement par pli ; l'évaluateur le vérifie.
Interdits : paramètre propre à un titre ou à une date, indicatrice de calendrier, statistique sur tout le développement.

Méthode : B3 (durées partielles) × λ par classe de maturité restante (bornes BINS), λ = pente sans constante du P&L du titre sur le P&L de
la couverture B3 (en bp de DV01), réestimée au 1er de chaque mois sur les 24 mois précédents (end1 < 1er du mois), poids de demi-vie 3 mois.
Puis surcouche par classe : résidu de λ·B3 régressé (ridge vers 0, α = RIDGE × moyenne de la diagonale de ZᵀKZ) sur les
mouvements des 4 futures en bp de leur CTD ; w_k += δ_k × DV01 titre / DV01 future k.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from src import rfq_hedge as H

K = H.K
WINDOW = pd.DateOffset(months=24)
HALF_LIFE = 91.0  # jours
RIDGE = 0.25      # α = RIDGE × moyenne de la diagonale de ZᵀKZ
BINS = [1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 12, 15, 20, 25, 30, 35, np.inf]


def _bin(df: pd.DataFrame) -> np.ndarray:
    return np.digitize(df["years"].to_numpy(), BINS)


def _u(df: pd.DataFrame) -> np.ndarray:
    return np.nan_to_num(df[[f"dF1_{k}" for k in K]].to_numpy() / df[[f"fdv01_{k}" for k in K]].to_numpy())


def _fit(past: pd.DataFrame, m0: pd.Timestamp) -> dict:
    k = 0.5 ** ((m0 - past["end1"]).dt.days.to_numpy() / HALF_LIFE)
    w = H.weights(past, "B3")
    y = (past["dprice1"] - past["fund1"]).to_numpy() / past["dv01"].to_numpy()
    x = np.where(w == 0, 0.0, w * past[[f"dF1_{k}" for k in K]].to_numpy()).sum(axis=1) / past["dv01"].to_numpy()
    out, bins, u = {}, _bin(past), _u(past)
    for b in np.unique(bins):
        m = bins == b
        if m.sum() >= 250:
            lam = float((k[m] * x[m]) @ y[m] / ((k[m] * x[m]) @ x[m]))
            z, r = u[m], y[m] - lam * x[m]
            zkz = (z * k[m][:, None]).T @ z
            delta = np.linalg.solve(zkz + RIDGE * np.trace(zkz) / len(K) * np.eye(len(K)), (z * k[m][:, None]).T @ r)
            out[b] = (lam, delta)
    return out


def hedge(ev: pd.DataFrame, hist: pd.DataFrame) -> np.ndarray:
    w = H.weights(ev, "B3").copy()
    month = ev["date"].dt.to_period("M").dt.start_time
    for m0 in month.unique():
        lam = _fit(hist[(hist["end1"] < m0) & (hist["end1"] >= m0 - WINDOW)], m0)
        for b, (g, delta) in lam.items():
            m = (month == m0).to_numpy() & (_bin(ev) == b)
            fd = ev.loc[m, [f"fdv01_{k}" for k in K]].to_numpy()
            add = delta[None, :] * ev.loc[m, "dv01_p"].to_numpy()[:, None] / fd
            w[m] = g * w[m] + np.where(np.isfinite(fd), add, 0.0)
    return w
