"""Méthode de couverture d'un RFQ en futures : le seul fichier que la boucle d'amélioration modifie (protocole,
`docs/rfq-hedge.md`). Point de départ : la barre (meilleure baseline sur les plis de développement).

hedge(ev, hist) -> tableau (len(ev), 4) : nominal de FGBS, FGBM, FGBL, FGBX vendu par unité de nominal du titre.
- ev : colonnes ex-ante `rfq_hedge.EXANTE` (veille de cotation de t0 au plus tard).
- hist : événements passés avec leur résultat à 1 jour (`rfq_hedge.HIST`). Une ligne n'est utilisable pour t0 que si
  end1 < t0, ou end1 < 1er janvier de l'année de t0 pour un ajustement par pli ; l'évaluateur le vérifie.
Interdits : paramètre propre à un titre ou à une date, indicatrice de calendrier, statistique sur tout le développement.

Méthode : B3 (durées partielles) × λ par classe de maturité restante (bornes BINS), λ = pente sans constante du P&L du titre sur le P&L de
la couverture B3 (en bp de DV01), réestimée chaque jour sur les 24 mois précédents (end1 < t0), poids de demi-vie 3 mois. Un titre à moins d'un an (sous la première borne) garde B3.
Puis surcouche par classe : résidu de λ·B3 régressé (ridge vers 0, α = RIDGE × moyenne de la diagonale de ZᵀKZ) sur les
mouvements des 4 futures en bp de leur CTD et sur ces mouvements × (années − borne basse de la classe) ;
w_k += (δ_k + δ'_k × écart) × DV01 titre / DV01 future k.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from src import rfq_hedge as H

K = H.K
WINDOW = pd.DateOffset(months=24)
HALF_LIFE = 91.0  # jours
RIDGE = 0.05      # α = RIDGE × moyenne de la diagonale de ZᵀKZ
MIN_N = 60        # lignes dans la fenêtre pour estimer une classe, sinon B3
BINS = [1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 12, 15, 20, 25, 30, 35, np.inf]


def _bin(df: pd.DataFrame) -> np.ndarray:
    return np.digitize(df["years"].to_numpy(), BINS)


def _off(df: pd.DataFrame) -> np.ndarray:
    """Années au-delà de la borne basse de la classe."""
    return df["years"].to_numpy() - np.asarray(BINS)[_bin(df) - 1]


def _u(df: pd.DataFrame) -> np.ndarray:
    u = np.nan_to_num(df[[f"dF1_{k}" for k in K]].to_numpy() / df[[f"fdv01_{k}" for k in K]].to_numpy())
    return np.hstack([u, u * _off(df)[:, None]])


def _daily(past: pd.DataFrame) -> tuple[np.ndarray, np.ndarray]:
    """Par (end1, classe) : n, Σx², Σxy, Σzx (8), Σzy (8), Σzzᵀ (64) ; x = P&L de la couverture B3, y = P&L du titre (bp
    de DV01), z = mouvements des futures en bp de leur CTD, puis les mêmes × années au-delà de la borne de la classe."""
    w = H.weights(past, "B3")
    dv = past["dv01"].to_numpy()
    y = (past["dprice1"] - past["fund1"]).to_numpy() / dv
    x = np.where(w == 0, 0.0, w * past[[f"dF1_{k}" for k in K]].to_numpy()).sum(axis=1) / dv
    z = _u(past)
    cols = np.column_stack([np.ones(len(x)), x * x, x * y, z * x[:, None], z * y[:, None],
                            (z[:, :, None] * z[:, None, :]).reshape(len(x), -1)])
    days, di = np.unique(past["end1"].to_numpy(), return_inverse=True)
    agg = np.zeros((len(days), len(BINS) + 1, cols.shape[1]))
    np.add.at(agg, (di, _bin(past)), cols)
    return days, agg


def hedge(ev: pd.DataFrame, hist: pd.DataFrame) -> np.ndarray:
    w = H.weights(ev, "B3").copy()
    days, agg = _daily(hist)
    eb, nk, off = _bin(ev), 2 * len(K), _off(ev)
    fd = ev[[f"fdv01_{k}" for k in K]].to_numpy()
    for d in ev["date"].unique():
        dn = np.datetime64(d, "us")
        m = (days < dn) & (days >= np.datetime64(d - WINDOW, "us"))
        kd = np.where(m, 0.5 ** ((dn - days) / np.timedelta64(1, "D") / HALF_LIFE), 0.0)
        S = np.tensordot(kd, agg, axes=1)          # classes × colonnes, pondéré
        n = np.tensordot(m.astype(float), agg[:, :, 0], axes=1)
        rows = np.flatnonzero((ev["date"] == d).to_numpy())
        for b in np.unique(eb[rows]):
            if b == 0 or n[b] < MIN_N:  # classe 0 (moins d'un an) : pas de borne basse, _off vaut -inf
                continue
            s = S[b]
            lam = s[2] / s[1]
            zkz = s[3 + 2 * nk:].reshape(nk, nk)
            delta = np.linalg.solve(zkz + RIDGE * np.trace(zkz) / nk * np.eye(nk), s[3 + nk:3 + 2 * nk] - lam * s[3:3 + nk])
            r = rows[eb[rows] == b]
            add = (delta[None, :4] + delta[None, 4:] * off[r, None]) * ev["dv01_p"].to_numpy()[r, None] / fd[r]
            w[r] = lam * w[r] + np.where(np.isfinite(fd[r]), add, 0.0)
    return w
