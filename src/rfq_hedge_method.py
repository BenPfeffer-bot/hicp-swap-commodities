"""Méthode de couverture d'un RFQ en futures : le seul fichier que la boucle d'amélioration modifie (protocole,
`docs/rfq-hedge.md`). Point de départ : la barre (meilleure baseline sur les plis de développement).

hedge(ev, hist) -> tableau (len(ev), 4) : nominal de FGBS, FGBM, FGBL, FGBX vendu par unité de nominal du titre.
- ev : colonnes ex-ante `rfq_hedge.EXANTE` (veille de cotation de t0 au plus tard).
- hist : événements passés avec leur résultat à 1 jour (`rfq_hedge.HIST`). Une ligne n'est utilisable pour t0 que si
  end1 < t0, ou end1 < 1er janvier de l'année de t0 pour un ajustement par pli ; l'évaluateur le vérifie.
Interdits : paramètre propre à un titre ou à une date, indicatrice de calendrier, statistique sur tout le développement.

Méthode : B3 (durées partielles) + surcouche par tranche de maturité : résidu B3 (bp) régressé sans constante sur les
mouvements des futures en bp (ΔF / DV01 du future), sur le passé du pli ; w_k += γ_k × DV01 titre / DV01 future k.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from src import rfq_hedge as H

K = H.K


def _u(df: pd.DataFrame) -> np.ndarray:
    """Mouvement de chaque future en bp de son CTD, 0 si le contrat est indisponible."""
    return np.nan_to_num(df[[f"dF1_{k}" for k in K]].to_numpy() / df[[f"fdv01_{k}" for k in K]].to_numpy())


def _fit(past: pd.DataFrame) -> dict:
    res = H.residual(past, H.weights(past, "B3"), 1)
    u = _u(past)
    out = {}
    for b in K:
        m = (past["bucket"] == b).to_numpy()
        if m.sum() < 250:
            continue
        out[b] = np.linalg.lstsq(u[m], res[m], rcond=None)[0]
    return out


def hedge(ev: pd.DataFrame, hist: pd.DataFrame) -> np.ndarray:
    w = H.weights(ev, "B3").copy()
    fd = ev[[f"fdv01_{k}" for k in K]].to_numpy()
    avail = np.isfinite(fd)
    for y in ev["date"].dt.year.unique():
        gam = _fit(hist[hist["end1"] < pd.Timestamp(y, 1, 1)])
        for b, g in gam.items():
            m = ((ev["date"].dt.year == y) & (ev["bucket"] == b)).to_numpy()
            add = g[None, :] * ev.loc[m, "dv01_p"].to_numpy()[:, None] / fd[m]
            w[m] += np.where(avail[m], add, 0.0)
    return w
