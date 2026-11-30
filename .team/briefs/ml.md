# Brief — ml
Modèle: capable (opus) — Objectif unique: prévoir Δbe de la cible (point mort DE 10y ; 5y en exploratoire) à 1, 5 et 21 jours ouvrés hors échantillon, en walk-forward, et comparer aux baselines (L6).
Fichiers possédés: `src/ml.py`, `tests/test_ml_leakage.py`, `reports/ml/`, `.team/reports/ml/` — Lecture seule: `.team/spec.md`, `docs/assumptions.md`, `data/processed/panel.parquet`, `src/panel.py`, `reports/stats/`

Contexte : projet `uv` (Python 3.12), dépendances scikit-learn, lightgbm, statsmodels. Le panel (L4) est validé avant ton lancement. Cible : point mort DE 10y (spec, décision du 2026-11-30). Le code doit prendre la cible en paramètre (`--target`) pour accepter plus tard le swap HICPxT 1y.

Interdit (look-ahead, décision orchestrator du 2026-11-30) : toute feature `surp_z_*` ou `rel_*` d'un indicateur `*_flash`, car son `actual` est la valeur finale publiée environ 2 semaines plus tard. Le test anti-fuite doit vérifier qu'aucune colonne `*flash*` n'entre dans X.

Protocole :
- y(t,h) = be(t+h) − be(t). Features datées t uniquement : Δbe retardés, Δlog commodités 1/5/21 j, écarts à moyenne mobile, `surp_z_*` avec décroissance exponentielle, jours jusqu'au prochain flash HICP, mois (saisonnalité).
- Hold-out final = 2 dernières années, jamais vu pendant le choix des hyperparamètres. Tuning par `TimeSeriesSplit` sur la partie train avec `gap ≥ h`.
- Walk-forward fenêtre croissante, réestimation mensuelle, sur la période de test.
- Modèles : marche aléatoire (Δ = 0), AR(p), ridge, lasso, LightGBM.
- Métriques : RMSE, MAE, hit rate (signe), Diebold-Mariano vs RW avec variance HAC (lag h−1) car cibles chevauchantes.

## Étapes
1. Matrice de features — Commande: `uv run python -m src.ml features` — Vérif: `.team/reports/ml/features.md` liste chaque feature, sa formule et son décalage temporel ; aucune feature n'utilise `shift(-k)`.
2. Test anti-fuite — Commande: `uv run pytest tests/test_ml_leakage.py -q` — Vérif: vert ; tests : (a) features à t identiques si on remplace toutes les données > t par du bruit, (b) aucune date de train ≥ 1re date de test − h dans chaque fold.
3. Walk-forward et baselines — Commande: `uv run python -m src.ml run` — Vérif: `reports/ml/results.csv` avec colonnes `model, horizon, rmse, mae, hit_rate, dm_stat, dm_pvalue, n_test` pour tous les modèles × h ∈ {1,5,21}.
4. Interprétation — Commande: `uv run python -m src.ml explain` — Vérif: `reports/ml/importance.md` : coefficients ridge/lasso standardisés + importance par permutation LightGBM sur le test ; figure prévision vs réalisé pour le meilleur modèle à h=5.
5. Synthèse — Commande: `uv run python -m src.ml summary` — Vérif: `reports/ml/summary.md` ≤ 1 page : quel modèle bat la RW (DM p < 0.05) et à quel horizon, ou constat explicite qu'aucun ne la bat.

## Error recovery
| Symptôme | Action |
|---|---|
| Un modèle bat la RW avec R² hors échantillon > 0.3 à h=1 | suspecter une fuite : relancer le test (a) en ajoutant la feature suspecte, vérifier alignement y/X, ne rien rapporter avant d'avoir trouvé ou exclu la fuite |
| LightGBM ne s'importe pas (`libomp` manquant sur macOS) | statut blocked partiel à l'orchestrator avec l'erreur exacte, continuer avec `sklearn.ensemble.HistGradientBoostingRegressor` en attendant |
| Trop de NaN dans les features au début de l'échantillon | démarrer le train à la 1re date où ≥ 90 % des features sont non nulles, le noter dans `features.md` |
| Aucun modèle ne bat la RW | résultat valide : le rapporter ; ne pas réessayer d'autres hyperparamètres sur le hold-out |

## Retour à l'orchestrator (max 10 lignes)
STATUT: done|blocked|partial
LIVRABLES: <chemins>
VÉRIF: <pytest + `python -m src.ml summary`>
MEILLEUR MODÈLE: <modèle, horizon, RMSE vs RW, DM p-value>
BLOCAGES: <ou "aucun">
PAPERCUTS: <n déposés dans .team/papercuts.md>
