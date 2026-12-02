# Brief — ml-fix
Modèle: capable (opus) — Objectif unique: appliquer les 3 correctifs prioritaires de l'audit ML (`.team/reports/ml-audit/audit.md`) et republier `results_v2.csv` et `summary_v2.md` (L10-fix).
Fichiers possédés: `src/ml_v2.py`, `tests/test_ml_v2.py`, `reports/ml/`, `.team/reports/ml/` — Lecture seule: `.team/reports/ml-audit/` (dont `checks.py` à réutiliser), `tests/test_ml_audit.py`, `src/ml.py`, `data/processed/panel.parquet`, `.team/spec.md`

Contexte : projet `uv` (Python 3.12). Verdict de l'audit : « fiable avec réserves », aucune fuite. Lis `audit.md` puis `notes.md` avant de toucher au code. Le hold-out ne doit servir à aucun nouveau choix : les correctifs portent sur la validation interne, la reproductibilité et la présentation, pas sur un réglage au vu des résultats.

Correctifs :
- C1 MLP (`ml_v2.py:425-427`) : l'arrêt précoce valide sur un tirage mélangé alors que les cibles se chevauchent. Le remplacer par une validation temporelle (derniers 15 % du train du pli, avec un gap de h observations), ou `early_stopping=False` avec `max_iter` choisi en CV temporelle. Justifier le choix dans le rapport.
- C2 MS-AR (`ml_v2.py:335`) : passer une graine fixe (`SEED`) à l'ajustement pour que deux runs identiques donnent les mêmes prévisions.
- C3 `cmd_summary` : ajouter le tableau par moitié du hold-out (RMSE/RW, DM p, MCS), le test de Clark-West (modèles qui emboîtent la RW) avec Holm, une ligne « multiplicité » (nb de tests, faux gains attendus sous H0, gains observés), signaler comme non robuste le gain non linéaire à 1 j de la 2e moitié ; corriger le « /24 » codé en dur (`ml_v2.py:931`) et retirer la phrase « dérive de b » non étayée.

## Étapes
1. Correctifs + tests — Commande: `uv run pytest tests/test_ml_v2.py tests/test_ml_audit.py tests/test_ml_leakage.py -q` — Vérif: vert ; nouveaux tests : (a) la validation du MLP ne contient que des dates postérieures au train interne + gap h, (b) deux ajustements MS-AR sur les mêmes données donnent des prévisions identiques.
2. Relance — Commande: `uv run python -m src.ml_v2 run --target be_10y && uv run python -m src.ml_v2 run --target be_ns_10y` — Vérif: `results_v2.csv` mis à jour pour les 2 cibles (avec et sans contrôles pour `be_10y`, comme avant) ; deux exécutions successives donnent le même fichier (au moins pour msar, avg, stack).
3. Synthèse — Commande: `uv run python -m src.ml_v2 summary` — Vérif: `summary_v2.md` contient le tableau par moitié, Clark-West + Holm, la ligne multiplicité ; plus de « /24 » ni de « dérive de b » ; la conclusion centrale est réécrite seulement si les chiffres changent.
4. Non-régression — Commande: `uv run pytest -q` — Vérif: tout vert sauf les tests du périmètre data-flash en cours (`test_flash_vintages`, `test_releases`), à signaler s'ils échouent encore.

## Error recovery
| Symptôme | Action |
|---|---|
| Le MLP corrigé bat la RW | vérifier qu'aucune donnée du hold-out n'entre dans la validation interne ; ne rien rapporter avant ; rapporter avec la réserve de multiplicité de l'audit |
| `panel.parquet` reconstruit par data-flash pendant le run | relancer la cible ; noter la date du panel utilisé |
| Relance > 45 min par cible | appliquer la règle « walk-forward trop long » de `ml-v2.md` |

## Retour à l'orchestrator (max 10 lignes)
STATUT: done|blocked|partial
LIVRABLES: <chemins>
VÉRIF: <pytest + résultat>
MLP: <RMSE/RW avant → après par horizon, be_10y>
VERDICT: <inchangé | changé : en quoi>
BLOCAGES: <ou "aucun">
PAPERCUTS: <n déposés dans .team/papercuts.md>
