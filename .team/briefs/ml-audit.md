# Brief — ml-audit
Modèle: capable (opus) — Objectif unique: auditer en lecture seule le pipeline de prévision (`src/ml.py`, `src/ml_v2.py`) et dire si les résultats de `reports/ml/results_v2.csv` sont fiables, sans fuite ni biais d'évaluation (L10-audit).
Fichiers possédés: `.team/reports/ml-audit/`, `tests/test_ml_audit.py` — Lecture seule: tout le reste, en particulier `src/ml.py`, `src/ml_v2.py`, `src/panel.py`, `tests/test_ml*.py`, `data/processed/panel.parquet`, `reports/ml/`, `.team/spec.md`, `docs/assumptions.md`

Contexte : projet `uv` (Python 3.12). Prévision de Δ point mort DE 10y à 1/5/21 jours ouvrés + cible hebdo, walk-forward fenêtre croissante, hold-out 2024-11 → 2026-11, `--market-lag 1` par défaut, DM vs RW (HAC), Model Confidence Set (`arch.bootstrap.MCS`). Tu n'as pas écrit ce code : lis-le sans présupposer qu'il est correct, et ne lis pas les résumés du worker ml avant d'avoir fait ta propre lecture du code.

Points à vérifier (chacun : verdict OK / PROBLÈME / À CONFIRMER + preuve = ligne de code ou sortie d'un calcul) :
- P1 — Alignement : y(t,h) = be(t+h) − be(t) ; aucune feature datée > t ; les séries de marché clôturant après la Bundesbank sont bien décalées quand `market_lag=1`.
- P2 — Prétraitement : scalers, imputations, winsorisation, sélection de features ajustés DANS chaque fold d'entraînement uniquement.
- P3 — Validation : `TimeSeriesSplit` avec gap ≥ h ; aucun échantillon d'entraînement dont la cible chevauche la période de test (purge des cibles chevauchantes) ; hold-out jamais utilisé pour choisir un hyperparamètre, une feature ou un modèle.
- P4 — ECM / VECM : relation de long terme estimée uniquement sur le passé du fold ; pas de paramètre estimé sur tout l'échantillon.
- P5 — Stacking / moyenne : méta-modèle entraîné uniquement sur des prévisions hors échantillon de la partie train.
- P6 — Évaluation : DM avec variance HAC lag h−1 et correction de petit échantillon (Harvey-Leybourne-Newbold) ; MCS sur des pertes alignées (mêmes dates pour tous les modèles) ; nombre de modèles × horizons × cibles testés, et ce que ça implique pour lire une p-value isolée.
- P7 — Valeurs extrêmes : traitement du 2020-04-21 (Dated Brent −64 %) et des sauts de roll ; influence sur les résultats (recalcul avec et sans).
- P8 — Robustesse du verdict : le classement des modèles tient-il sur des sous-périodes du hold-out (deux moitiés) ?
- P9 — Smoke test : écrire `tests/test_ml_audit.py` qui exécute le pipeline v2 de bout en bout sur un panel tronqué (≤ 2 ans, 2 modèles, h ∈ {1,5}) en < 60 s et vérifie le schéma de `results_v2.csv`. Il doit passer.

## Étapes
1. Lecture du code — Commande: `uv run python -c "import src.ml_v2"` — Vérif: notes ligne par ligne dans `.team/reports/ml-audit/notes.md` pour les points P1 à P6.
2. Calculs de contrôle — Commande: `uv run python .team/reports/ml-audit/checks.py` — Vérif: script autonome (dans ton dossier) qui recalcule les points P7 et P8 et un test de fuite par permutation (features à t remplacées par celles de t+h → la performance doit s'effondrer sinon le pipeline ne voit pas la différence) ; sortie dans `checks.md`.
3. Smoke test — Commande: `uv run pytest tests/test_ml_audit.py -q` — Vérif: vert, < 60 s.
4. Rapport — Commande: `test -f .team/reports/ml-audit/audit.md` — Vérif: `audit.md` ≤ 2 pages : tableau des 9 points P1-P9 (verdict, preuve, correctif proposé), liste priorisée des correctifs, avis global sur la fiabilité de `summary_v2.md`.

## Error recovery
| Symptôme | Action |
|---|---|
| Fuite avérée | ne rien corriger toi-même (fichiers non possédés) : décrire le correctif exact (fichier, ligne, changement) dans `audit.md` et passer le statut à `partial` |
| `results_v2.csv` absent ou incomplet | auditer le code quand même, marquer les points P7 et P8 « À CONFIRMER » |
| Recalcul trop long (> 20 min) | restreindre à h ∈ {5, 21} et aux 3 meilleurs modèles + RW, le noter |

## Retour à l'orchestrator (max 10 lignes)
STATUT: done|blocked|partial
LIVRABLES: <chemins>
VÉRIF: <pytest smoke + résultat>
VERDICT: <fiable | fiable avec réserves | non fiable> — <une phrase>
PROBLÈMES: <n, par gravité, avec le point concerné>
CORRECTIFS PRIORITAIRES: <≤3>
PAPERCUTS: <n déposés dans .team/papercuts.md>
