# Synthèse L6 — prévision de Δbe_10y (point mort DE 10y)

> **À recalculer (2026-12-23).** Chiffres d'avant la correction de la courbe nominale Bundesbank, un taux annuel lu comme continu : point mort trop haut de z − ln(1+z), soit, en médiane annuelle, moins de 0,3 bp de 2015 à 2021 et 2,4 à 5 bp depuis 2023. Les données de marché, macro et FRED nécessaires manquaient pour les refaire. Le Δ de cette erreur est petit (10y : σ 0,08 bp par jour, 0,18 par semaine, contre 3,2 et 7,0 pour le point mort), mais l'effet sur ces résultats n'a pas été mesuré. Détail : `docs/assumptions.md`, « Point mort (breakeven) ». Vaut aussi pour les figures et les fichiers CSV et JSON de ce dossier.

Hold-out 2024-11-28 → 2026-11-26 (2 dernières années, jamais vu pendant le tuning), walk-forward à fenêtre croissante, réestimation mensuelle, train ≤ 1re date du bloc − h − 1. Hyperparamètres choisis par TimeSeriesSplit (5 plis, gap = h) avant le hold-out. GBM : lightgbm. DM : perte quadratique vs RW, variance HAC Bartlett h−1 retards, correction HLN.

| model | horizon | rmse | mae | hit_rate | dm_stat | dm_pvalue | r2_oos_vs_rw | n_test |
|---|---|---|---|---|---|---|---|---|
| rw | 1 | 3.025 | 1.916 |  |  |  | 0.000 | 501 |
| ar | 1 | 3.040 | 1.923 | 0.507 | 1.136 | 0.257 | -0.010 | 501 |
| ridge | 1 | 2.772 | 1.754 | 0.659 | -3.173 | 0.002 | 0.160 | 501 |
| lasso | 1 | 2.810 | 1.759 | 0.631 | -3.197 | 0.001 | 0.137 | 501 |
| lgbm | 1 | 2.827 | 1.775 | 0.621 | -3.382 | 0.001 | 0.127 | 501 |
| rw | 5 | 5.857 | 4.234 |  |  |  | 0.000 | 497 |
| ar | 5 | 5.860 | 4.245 | 0.483 | 0.158 | 0.874 | -0.001 | 497 |
| ridge | 5 | 5.875 | 4.314 | 0.541 | 0.146 | 0.884 | -0.006 | 497 |
| lasso | 5 | 5.777 | 4.205 | 0.509 | -1.986 | 0.048 | 0.027 | 497 |
| lgbm | 5 | 5.798 | 4.251 | 0.521 | -0.615 | 0.539 | 0.020 | 497 |
| rw | 21 | 11.622 | 8.630 |  |  |  | 0.000 | 482 |
| ar | 21 | 11.577 | 8.559 | 0.554 | -0.385 | 0.700 | 0.008 | 482 |
| ridge | 21 | 12.018 | 9.052 | 0.483 | 1.276 | 0.203 | -0.069 | 482 |
| lasso | 21 | 11.634 | 8.646 | 0.519 | 0.087 | 0.930 | -0.002 | 482 |
| lgbm | 21 | 12.050 | 9.537 | 0.465 | 0.829 | 0.408 | -0.075 | 482 |

## Verdict
Battent la RW (DM < 0, p < 0,05) : ridge h=1 (RMSE 2.77 vs 3.03 bp, p=0.002), lasso h=1 (RMSE 2.81 vs 3.03 bp, p=0.001), lgbm h=1 (RMSE 2.83 vs 3.03 bp, p=0.001), lasso h=5 (RMSE 5.78 vs 5.86 bp, p=0.048).
Meilleur ratio RMSE/RW : ridge h=1 (2.77 vs 3.03 bp, DM p=0.002, hit rate 0.66).
**Lecture** : ce gain est compatible avec un décalage des heures de relevé (`docs/assumptions.md`). Les features dominantes sont `us_be10y_d1`, `us_be5y_d1` et `mkt_brent_fut_r1` (voir `importance.md`). Les points morts US (FRED) sont relevés après la Bundesbank, les futures Yahoo sont supposés l'être : leur mouvement de t peut contenir une information postérieure à be(t). Le constat n'établit pas la cause, car retarder d'un jour enlève aussi une éventuelle information réelle. Avec ces features décalées d'un jour, le gain disparaît : ridge h=1 (p=0.73, R² +0.002), lasso h=1 (p=0.86, R² -0.000), lgbm h=1 (p=0.33, R² +0.011), lasso h=5 (p=0.89, R² -0.001).

## Robustesse — features de marché décalées d'un jour de plus (relevées, ou supposées relevées, après la Bundesbank)
**Aucun modèle ne bat la marche aléatoire** (aucun DM < 0 avec p < 0,05).
RMSE/RW par horizon (meilleur modèle) : h=1 lgbm 0.995, h=5 lasso 1.000, h=21 ar 0.996.

## Exploratoire — point mort DE 5y
Battent la RW (DM < 0, p < 0,05) : ridge h=1 (RMSE 3.94 vs 3.99 bp, p=0.001), lasso h=1 (RMSE 3.68 vs 3.99 bp, p=0.000), lgbm h=1 (RMSE 3.71 vs 3.99 bp, p=0.007).
RMSE/RW par horizon (meilleur modèle) : h=1 lasso 0.921, h=5 ridge 0.994, h=21 lasso 1.000.

## Limites
- Δ journaliers du 10y bruités (interpolation 2033-2046 depuis 2023-04). Pourtant, le retour à la moyenne (AR, écarts aux moyennes mobiles) n'apporte rien hors échantillon : l'AR ne bat la RW à aucun horizon.
- Un seul hold-out de 2 ans (2024-11 → 2026-11), 15 tests DM sans correction multiple : le lasso à h=5 (p≈0,05) est fragile.
- Surprises = écart à un AR (pas de consensus) ; flashs exclus (valeurs finales, look-ahead).
- Détails : `reports/ml/importance.md`, `reports/ml/forecast_vs_actual_h5.png`, `data/work/ml/`.
