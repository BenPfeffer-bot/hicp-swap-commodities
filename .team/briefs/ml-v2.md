# Brief — ml (v2)
Modèle: capable (opus) — Objectif unique: tester si un modèle à correction d'erreur fondé sur la cointégration point mort–Brent, ou d'autres algorithmes, bat la marche aléatoire hors échantillon une fois l'asynchronie des clôtures corrigée (L10).
Fichiers possédés: `src/ml.py`, `src/ml_v2.py`, `tests/test_ml*.py`, `reports/ml/`, `.team/reports/ml/` — Lecture seule: `.team/spec.md` (section Phase 4), `docs/assumptions.md`, `data/processed/panel.parquet`, `src/panel.py`, `reports/stats/`

Contexte : projet `uv` (Python 3.12) ; scikit-learn, lightgbm, statsmodels, `arch` (pour `arch.bootstrap.MCS`) installés. Nouvelle dépendance → la demander dans le rapport, ne pas l'installer. Résultats v1 (`reports/ml/summary.md`) : RMSE/RW 0,916 à h=1 qui disparaît avec `--market-lag 1` ; aucun modèle ne bat la RW. Ne modifie pas les sorties v1 : écris en `*_v2` dans `src/ml_v2.py` (réutilise les fonctions de `src/ml.py`, features flash toujours interdites).

Protocole (inchangé sauf mention) : features datées t, `--market-lag 1` par défaut (toute série de marché clôturant après la Bundesbank décalée d'un jour), hold-out 2024-11 → 2026-11 jamais vu au tuning, `TimeSeriesSplit` avec gap ≥ h, walk-forward fenêtre croissante réestimé mensuellement. Cibles : `be_10y` puis `be_ns_10y` dès que `.team/reports/stats/PANEL_V2_GREEN.md` mentionne `be_ns_10y` (`--target`). Horizons 1, 5, 21 jours ouvrés + cible hebdomadaire (Δ vendredi→vendredi, échantillon hebdo).

Modèles :
- Baselines : RW, AR(p), modèles v1 (ridge, lasso, LightGBM) relancés en v2.
- ECM : relation de long terme be ~ log Brent (+ log TTF en variante) estimée sur la fenêtre d'entraînement uniquement (jamais sur le futur), terme de correction d'erreur retardé + Δ retardés ; VECM (statsmodels) en variante.
- Nouveaux algos : elastic net, random forest, extra trees, LightGBM réglé (grille bornée), SVR (RBF, features standardisées), MLP (scikit-learn, early stopping), Markov-switching AR (statsmodels, 2 régimes), moyenne simple des prévisions et stacking (méta-ridge entraîné uniquement sur des prévisions hors échantillon de la partie train).
- Contrôles du panel v2 (`*_l1`, EURUSD, VIX, taux nominal) comme features quand ils sont présents.

Évaluation : RMSE, MAE, hit rate, ratio RMSE/RW, DM vs RW (HAC lag h−1), Model Confidence Set (Hansen, α = 10 %, perte quadratique) sur l'ensemble des modèles, par horizon et par cible. Pas de nouveau réglage sur le hold-out après avoir vu les résultats.

## Étapes
1. Anti-fuite v2 — Commande: `uv run pytest tests/test_ml_leakage.py tests/test_ml_v2.py -q` — Vérif: vert ; nouveaux tests : (a) la relation de long terme de l'ECM d'un fold n'utilise aucune date ≥ début du test − h, (b) le stacking n'est entraîné que sur des prévisions hors échantillon, (c) aucune colonne `*flash*` dans X, (d) `--market-lag 1` décale bien les séries de marché.
2. Walk-forward — Commande: `uv run python -m src.ml_v2 run --target be_10y` — Vérif: `reports/ml/results_v2.csv` avec colonnes `target, model, horizon, rmse, mae, hit_rate, rmse_ratio_rw, dm_stat, dm_pvalue, in_mcs, n_test` pour tous les modèles × horizons.
3. Seconde cible — Commande: `uv run python -m src.ml_v2 run --target be_ns_10y` — Vérif: lignes `target=be_ns_10y` ajoutées (si `be_ns_10y` n'est pas dans le panel après 60 min d'attente max, vérification toutes les 5 min, livrer sans et le signaler).
4. Interprétation — Commande: `uv run python -m src.ml_v2 explain` — Vérif: `reports/ml/importance_v2.md` : vitesse de correction de l'ECM (α et demi-vie), importance par permutation du meilleur modèle non linéaire, figure prévision vs réalisé à h=21.
5. Synthèse — Commande: `uv run python -m src.ml_v2 summary` — Vérif: `reports/ml/summary_v2.md` ≤ 1 page : modèles dans le MCS par horizon et cible, qui bat la RW (DM p < 0,05), ou constat explicite qu'aucun ne la bat ; comparaison v1/v2.

## Error recovery
| Symptôme | Action |
|---|---|
| Un modèle bat la RW avec R² hors échantillon > 0,3 à h=1 | suspecter une fuite : test (a) du brief v1 sur la feature suspecte, vérifier l'alignement y/X, ne rien rapporter avant d'avoir trouvé ou exclu la fuite |
| Markov-switching ne converge pas sur certains folds | prévision RW pour ces folds, compter les échecs dans le rapport |
| Walk-forward trop long (> 45 min pour une cible) | réduire la grille LightGBM/MLP et passer à une réestimation trimestrielle pour les modèles lents, le documenter |
| Le panel change pendant le run (reconstruction par stats ou data-flash) | relancer la cible concernée après la reconstruction ; noter la date du panel utilisé |
| Aucun modèle ne bat la RW | résultat valide : le rapporter, ne pas réessayer sur le hold-out |

## Retour à l'orchestrator (max 10 lignes)
STATUT: done|blocked|partial
LIVRABLES: <chemins>
VÉRIF: <pytest + résultat>
MEILLEUR MODÈLE: <par cible : modèle, horizon, RMSE/RW, DM p, dans le MCS ?>
ECM: <α, demi-vie, RMSE/RW à 5 et 21 j>
BLOCAGES: <ou "aucun">
PAPERCUTS: <n déposés dans .team/papercuts.md>
