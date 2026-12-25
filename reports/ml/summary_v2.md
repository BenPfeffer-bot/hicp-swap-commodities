# Synthèse L10 — ML v2 (point mort DE 10y)

> **À recalculer (2026-12-23).** Chiffres d'avant la correction de la courbe nominale Bundesbank, un taux annuel lu comme continu : point mort trop haut de z − ln(1+z), soit, en médiane annuelle, moins de 0,3 bp de 2015 à 2021 et 2,4 à 5 bp depuis 2023. Les données de marché, macro et FRED nécessaires manquaient pour les refaire. Le Δ de cette erreur est petit (10y : σ 0,08 bp par jour, 0,18 par semaine, contre 3,2 et 7,0 pour le point mort), mais l'effet sur ces résultats n'a pas été mesuré. Détail : `docs/assumptions.md`, « Point mort (breakeven) ». Vaut aussi pour les figures et les fichiers CSV et JSON de ce dossier.

Hold-out 2024-11-28 → 2026-11-26 (inchangé v1), walk-forward mensuel à fenêtre croissante, réglage TimeSeriesSplit (5 plis, gap = h) avant le hold-out. `--market-lag 1` : toute série de marché relevée, ou supposée relevée, après la Bundesbank décalée d'un jour. 17 modèles (RW, AR, ridge, lasso, LightGBM v1, elastic net, random forest, extra trees, LightGBM réglé, SVR, MLP, MS-AR 2 régimes, ECM Brent, ECM Brent+TTF, VECM, moyenne, stacking méta-ridge sur prévisions hors échantillon). DM vs RW (HAC h−1, HLN), MCS de Hansen (α = 10 %, perte quadratique, bootstrap par blocs de max(h, 5) jours / 4 semaines). Features de marché et contrôles winsorisés 1 %/99 % aux quantiles du train de chaque pli. Contrôles du panel v2 en features (`vix_l1`, `lp_eurusd_ny_l1`, `de_nom10y`, `de_nom5y` ; les `us_*_l1` et `lp_wti_l1` doublonnent des features v1 déjà décalées). Protocole complet (grilles v2, réestimation mensuelle de tous les modèles).

Correctifs de l'audit (ml-fix, 2026-12-01). **MLP** : l'arrêt précoce de sklearn validait sur un tirage mélangé, inopérant avec des cibles qui se chevauchent (audit P2). Il valide désormais sur les derniers 15 % du train de chaque pli, après un trou de h observations (la cible du dernier point d'apprentissage est réalisée avant la première date de validation). Règle d'arrêt inchangée : 20 époques sans gain de R² de validation > 1e−4, poids de la meilleure époque. Cette option a été préférée à `early_stopping=False` avec `max_iter` réglé en CV : elle n'ajoute aucune dimension de réglage, garde la grille v2 telle quelle et ne coûte qu'un ajustement par pli. Le hold-out n'entre dans aucun choix. **MS-AR** : graine fixe pour la recherche des valeurs initiales (`rng = SEED`), deux runs donnent les mêmes prévisions (et donc les mêmes `avg` et `stack`).

## Cible `be_10y`

panel.parquet modifié 2026-11-30 21:38, 2015-01-02 → 2026-11-27, 90 col..

| horizon | RMSE RW (bp) | meilleur modèle | RMSE/RW | DM p | ECM RMSE/RW | modèles dans le MCS |
|---|---|---|---|---|---|---|
| 1 | 3.03 | lgbm_tuned | 0.995 | 0.193 | 1.005 (p 0.082) | 16/17 : lgbm_tuned, rf, lgbm, ridge, et, avg, rw, lasso, enet, stack, msar, ar, ecm, ecm_ttf, vecm, mlp |
| 5 | 5.86 | lasso | 1.000 | 0.887 | 1.012 (p 0.016) | tous (17) |
| 21 | 11.62 | ar | 0.996 | 0.690 | 1.038 (p 0.020) | 16/17 : ar, msar, rw, lasso, enet, ridge, avg, stack, lgbm_tuned, vecm, et, ecm, lgbm, rf, ecm_ttf, svr |
| 1w | 5.88 | msar | 1.000 | 0.984 | 1.029 (p 0.048) | tous (17) |

**Aucun modèle ne bat la marche aléatoire** (aucun DM < 0 avec p < 0,05).
Significativement pires que la RW : svr 1, svr 5, mlp 5, ecm 5, ecm_ttf 5, vecm 5, svr 21, mlp 21, ecm 21, ecm_ttf 21, mlp 1w, ecm 1w, ecm_ttf 1w, vecm 1w.
La RW est dans le MCS à tous les horizons.

### Par moitié du hold-out (`be_10y`, coupure 2025-11-28)

| horizon | n 1/2 | meilleur, moitié 1 (RMSE/RW, DM p) | meilleur, moitié 2 | battent la RW 1 / 2 (DM < 0, p < 0,05) | RW ∈ MCS 1/2 | taille MCS 1/2 | ρ Spearman 1↔2 |
|---|---|---|---|---|---|---|---|
| 1 | 251 / 250 | lasso 1.000 (p 0.729) | lgbm_tuned 0.989 (p 0.013) | — / rf, et, lgbm_tuned | oui/non | 17/7 (sur 17) | -0.46 |
| 5 | 251 / 246 | msar 1.001 (p 0.934) | lgbm 0.982 (p 0.299) | — / — | oui/oui | 16/17 (sur 17) | -0.08 |
| 21 | 251 / 231 | ar 1.000 (p 0.987) | ar 0.994 (p 0.673) | — / — | oui/oui | 17/13 (sur 17) | +0.49 |
| 1w | 52 / 50 | ar 1.000 (p 0.971) | lasso 1.000 (p 0.950) | — / — | oui/oui | 16/17 (sur 17) | +0.67 |

Gains par moitié (DM < 0, p < 0,05) : rf 1 moitié 2 (0.991, p=0.039, Holm 1.000), et 1 moitié 2 (0.995, p=0.014, Holm 1.000), lgbm_tuned 1 moitié 2 (0.989, p=0.013, Holm 1.000) — Holm sur les 128 tests DM par moitié de la cible.
**Non robuste** : le gain non linéaire à 1 jour de la 2e moitié (rf, et, lgbm_tuned) repose sur une seule année, ne survit pas à la correction de Holm (p ajusté min 1.000), disparaît sur l'ensemble du hold-out et le classement à 1 jour n'est pas stable entre moitiés (ρ = -0.46). Le hold-out a de plus déjà servi à la v1 : ce n'est pas une validation.
La RW sort du MCS à : 1 moitié 2.

## Cible `be_ns_10y`

panel.parquet modifié 2026-11-30 21:38, 2015-01-02 → 2026-11-27, 90 col..

| horizon | RMSE RW (bp) | meilleur modèle | RMSE/RW | DM p | ECM RMSE/RW | modèles dans le MCS |
|---|---|---|---|---|---|---|
| 1 | 2.83 | lgbm_tuned | 0.997 | 0.583 | 1.005 (p 0.087) | tous (17) |
| 5 | 5.44 | ar | 1.000 | 0.888 | 1.011 (p 0.037) | 15/17 : rw, ar, lasso, msar, lgbm_tuned, lgbm, rf, et, avg, enet, ridge, stack, ecm, vecm, ecm_ttf |
| 21 | 10.75 | msar | 0.996 | 0.739 | 1.036 (p 0.027) | 15/17 : msar, ar, rw, lasso, enet, stack, avg, ridge, vecm, ecm, lgbm_tuned, rf, ecm_ttf, et, lgbm |
| 1w | 5.41 | msar | 0.998 | 0.821 | 1.025 (p 0.078) | tous (17) |

**Aucun modèle ne bat la marche aléatoire** (aucun DM < 0 avec p < 0,05).
Significativement pires que la RW : svr 1, vecm 1, svr 5, mlp 5, ecm 5, ecm_ttf 5, vecm 5, svr 21, mlp 21, ecm 21, ecm_ttf 21.
La RW est dans le MCS à tous les horizons.

### Par moitié du hold-out (`be_ns_10y`, coupure 2025-11-28)

| horizon | n 1/2 | meilleur, moitié 1 (RMSE/RW, DM p) | meilleur, moitié 2 | battent la RW 1 / 2 (DM < 0, p < 0,05) | RW ∈ MCS 1/2 | taille MCS 1/2 | ρ Spearman 1↔2 |
|---|---|---|---|---|---|---|---|
| 1 | 251 / 250 | ecm_ttf 0.998 (p 0.657) | lgbm_tuned 0.989 (p 0.042) | — / rf, et, lgbm_tuned | oui/oui | 16/10 (sur 17) | -0.41 |
| 5 | 251 / 246 | msar 0.999 (p 0.834) | lgbm_tuned 0.982 (p 0.344) | — / — | oui/oui | 13/16 (sur 17) | -0.19 |
| 21 | 251 / 231 | msar 0.995 (p 0.790) | ar 0.995 (p 0.678) | — / — | oui/oui | 16/11 (sur 17) | +0.49 |
| 1w | 52 / 50 | msar 0.997 (p 0.816) | msar 0.999 (p 0.917) | — / — | oui/oui | 17/17 (sur 17) | +0.51 |

Gains par moitié (DM < 0, p < 0,05) : rf 1 moitié 2 (0.993, p=0.048, Holm 1.000), et 1 moitié 2 (0.995, p=0.038, Holm 1.000), lgbm_tuned 1 moitié 2 (0.989, p=0.042, Holm 1.000) — Holm sur les 128 tests DM par moitié de la cible.
**Non robuste** : le gain non linéaire à 1 jour de la 2e moitié (rf, et, lgbm_tuned) repose sur une seule année, ne survit pas à la correction de Holm (p ajusté min 1.000), disparaît sur l'ensemble du hold-out et le classement à 1 jour n'est pas stable entre moitiés (ρ = -0.41). Le hold-out a de plus déjà servi à la v1 : ce n'est pas une validation.
La RW est dans le MCS dans les deux moitiés à tous les horizons.

## Tests multiples et Clark-West

**Multiplicité** : 192 tests DM vs RW dans `results_v2.csv` (16 modèles × 4 horizons × 3 configurations cible/contrôles). Sous H0, on attend ≈ 4.8 faux « gains » à p < 0,05 (bilatéral) ; observés : 0 gain(s), 38 perte(s) significative(s). Après Holm : 2 rejet(s), dont 0 gain(s) (pertes : mlp 5 be_ns_10y, mlp 21 be_ns_10y).

**Clark-West** (test adapté aux modèles qui emboîtent la RW, unilatéral, HAC Bartlett h−1) : 192 tests, 6 à p < 0,05 non corrigé, **0 après Holm**.

| configuration | horizon | CW p < 0,05 (non corrigé) | p min (modèle) | p Holm min |
|---|---|---|---|---|
| be_10y | 1 | lgbm_tuned, rf, lgbm | 0.012 (lgbm_tuned) | 1.000 |
| be_10y | 5 | — | 0.216 (lgbm) | 1.000 |
| be_10y | 21 | — | 0.268 (ar) | 1.000 |
| be_10y | 1w | — | 0.363 (msar) | 1.000 |
| be_10y sans contrôles | 1 | lgbm_tuned, lgbm | 0.026 (lgbm_tuned) | 1.000 |
| be_10y sans contrôles | 5 | — | 0.463 (lgbm_tuned) | 1.000 |
| be_10y sans contrôles | 21 | — | 0.265 (lgbm_tuned) | 1.000 |
| be_10y sans contrôles | 1w | — | 0.363 (msar) | 1.000 |
| be_ns_10y | 1 | mlp | 0.018 (mlp) | 1.000 |
| be_ns_10y | 5 | — | 0.254 (lgbm_tuned) | 1.000 |
| be_ns_10y | 21 | — | 0.272 (msar) | 1.000 |
| be_ns_10y | 1w | — | 0.118 (mlp) | 1.000 |

Une p-value isolée < 0,05 parmi ces tests ne prouve rien ; aucune ne survit à la correction.

## MLP avant / après le correctif d'arrêt précoce

| cible | contrôles | horizon | RMSE/RW avant | DM p avant | RMSE/RW après | DM p après | MCS après |
|---|---|---|---|---|---|---|---|
| be_10y | oui | 1 | 1.053 | 0.010 | 1.033 | 0.071 | oui |
| be_10y | oui | 5 | 1.319 | <0,001 | 1.092 | 0.011 | oui |
| be_10y | oui | 21 | 1.347 | <0,001 | 1.097 | 0.034 | non |
| be_10y | oui | 1w | 1.138 | 0.006 | 1.268 | 0.003 | oui |
| be_10y | non | 1 | 1.023 | 0.345 | 1.027 | 0.254 | oui |
| be_10y | non | 5 | 1.428 | <0,001 | 1.118 | 0.001 | non |
| be_10y | non | 21 | 1.351 | <0,001 | 1.133 | 0.002 | non |
| be_10y | non | 1w | 1.173 | <0,001 | 1.151 | 0.003 | non |
| be_ns_10y | oui | 1 | 1.025 | 0.151 | 1.032 | 0.074 | oui |
| be_ns_10y | oui | 5 | 1.415 | <0,001 | 1.140 | <0,001 | non |
| be_ns_10y | oui | 21 | 1.620 | <0,001 | 1.243 | <0,001 | non |
| be_ns_10y | oui | 1w | 1.047 | 0.228 | 1.020 | 0.572 | oui |

## v1 / v2 sans contrôles / v2 avec contrôles (`be_10y`, market_lag = 1, meilleur modèle hors RW : RMSE/RW, DM p)

| horizon | v1 (5 modèles) | v2 sans contrôles | v2 avec contrôles | v2 avec contrôles, panel 82 col., protocole complet |
|---|---|---|---|---|
| 1 | lgbm 0.995 (p 0.325) | lgbm_tuned 0.994 (p 0.261) | lgbm_tuned 0.995 (p 0.193) | lgbm_tuned 0.995 (p 0.233) |
| 5 | lasso 1.000 (p 0.887) | lasso 1.000 (p 0.887) | lasso 1.000 (p 0.887) | lasso 1.000 (p 0.887) |
| 21 | ar 0.996 (p 0.690) | ar 0.996 (p 0.690) | ar 0.996 (p 0.690) | ar 0.996 (p 0.690) |
| 1w | — | msar 1.000 (p 0.984) | msar 1.000 (p 0.984) | msar 1.000 (p 0.985) |

## ECM

- `be_10y` : α (h=1) -0.0050/jour, demi-vie ≈ 139 jours ouvrés ; RMSE/RW à 5 j 1.012, à 21 j 1.038, hebdo 1.029.
- `be_ns_10y` : α (h=1) -0.0042/jour, demi-vie ≈ 163 jours ouvrés ; RMSE/RW à 5 j 1.011, à 21 j 1.036, hebdo 1.025.
Lecture : la relation de long terme existe (b ≈ 1,5 bp de point mort par +1 % de Brent, sur le pool) mais elle se corrige trop lentement (demi-vie de plusieurs mois) pour peser à ≤ 21 jours. Hors échantillon, b reste stable (b Brent de l'ECM : `be_10y` 1.46–1.49 sur les 99 réestimations des 4 horizons; `be_ns_10y` 1.46–1.51 sur les 99 réestimations des 4 horizons) : la perte de l'ECM face à la RW ne vient pas d'une instabilité de la relation de long terme, le terme de correction n'apporte simplement pas d'information exploitable à ces horizons.

## Limites
- Un seul hold-out de 2 ans, ~480-500 points journaliers chevauchants à h=21 (~23 blocs indépendants) et ~100 semaines : faible puissance, MCS large.
- Échecs de convergence MS-AR (prévision RW ces mois-là) : be_ns_10y 1 : 0 sur 25 blocs, 5 : 0 sur 25 blocs, 21 : 0 sur 24 blocs, 1w : 0 sur 25 blocs; be_10y 1 : 0 sur 25 blocs, 5 : 0 sur 25 blocs, 21 : 0 sur 24 blocs, 1w : 0 sur 25 blocs.
- Stacking : méta-ridge à poids positifs, entraîné sur les prévisions hors échantillon des plis de réglage puis des blocs du hold-out déjà réalisés.
- Détails : `reports/ml/importance_v2.md`, `reports/ml/results_v2.csv`, `data/work/ml/tuning_v2_*.csv`.
