# Brief — breakeven
Modèle: capable (opus) — Objectif unique: produire une courbe journalière de points morts d'inflation euro zéro-coupon (1y/2y/5y/10y) à partir de sources publiques, proxy du swap HICPxT ZC.
Fichiers possédés: `src/breakeven.py`, `tests/test_breakeven.py`, `data/raw/linkers/`, `data/raw/nominal/`, `data/processed/breakeven.parquet`, `.team/reports/breakeven/` — Lecture seule: `.team/spec.md`, `pyproject.toml`, `docs/assumptions.md`, `.env`

Contexte : spec dans `.team/spec.md` (livrables L0 et L1). Projet `uv` (Python 3.12) ; lancer tout via `uv run`. Pas de licence LSEG/Bloomberg. Besoin d'une dépendance → demander à l'orchestrator, ne pas toucher `pyproject.toml`.

Pistes de sources (à vérifier, ne pas supposer qu'elles existent) :
- Courbe nominale ZC : ECB Data Portal, dataset `YC` (courbes € AAA et toutes notations, journalier, API SDMX `https://data-api.ecb.europa.eu/service/data/YC/...`) ; Bundesbank (courbe ZC des Bunds, base de séries temporelles) ; Banque de France.
- Indexés € : Bundesbank (rendements réels / points morts des Bund€i/OBL€i) ; Agence France Trésor (OAT€i/OATi : prix, coefficients d'indexation) ; Banque de France ; Tesoro italien (BTP€i).
- Fixings HICPxT (pour le lag d'indexation et le carry) : Eurostat `prc_hicp_midx`, coicop `TOT_X_TBC`, geo `EA`.

## Étapes
1. Inventaire des sources — Commande: `uv run python -m src.breakeven probe` (sous-commande à écrire : interroge chaque source candidate, écrit `.team/reports/breakeven/probe.json`) — Vérif: chaque source a statut ok/ko, URL, 1re et dernière date, fréquence, titres couverts.
2. Rapport de faisabilité L0 — Commande: `test -s .team/reports/breakeven/feasibility.md` — Vérif: le fichier conclut explicitement **GO** ou **NO-GO** selon le critère de la spec (≥ 2 indexés € encadrant le 2y la plupart des jours depuis ≤ 2012 + courbe nominale ZC journalière publique). Envoyer ce verdict à l'orchestrator **et attendre sa réponse avant l'étape 3**.
3. Téléchargement avec cache — Commande: `uv run python -m src.breakeven fetch` — Vérif: fichiers dans `data/raw/linkers/` et `data/raw/nominal/` ; une 2e exécution ne retélécharge rien (log « cache hit »).
4. Construction de la courbe réelle ZC et du point mort — Commande: `uv run python -m src.breakeven build` — Vérif: `data/processed/breakeven.parquet` avec colonnes `date, tenor, be_zc, n_bonds, flag_interp, issuer` ; méthode (Nelson-Siegel / interpolation, Fisher exact, ajustement lag d'indexation 3 mois avec fixings HICPxT réalisés, saisonnalité) décrite dans `.team/reports/breakeven/method.md`.
5. Tests — Commande: `uv run pytest tests/test_breakeven.py -q` — Vérif: vert ; tests : pas de doublon (date, tenor, issuer), be_zc ∈ [−3 %, 12 %], corrélation be 1y vs HICP a/a réalisé > 0, couverture par tenor écrite dans le rapport.
6. Diagnostic qualité du 1y — Commande: `uv run python -m src.breakeven diagnose` — Vérif: `.team/reports/breakeven/diagnose.md` donne, par tenor, % de jours interpolés, écart-type de Δbe journalier, nb de sauts > 25 bp, et recommande 1y ou 2y comme cible principale.

## Error recovery
| Symptôme | Action |
|---|---|
| API SDMX ECB renvoie 404 sur une clé de série | lister les clés du dataset via `https://data-api.ecb.europa.eu/service/dataflow/ECB/YC` puis `.../data/YC?lastNObservations=1&detail=serieskeyonly`, corriger la clé |
| Source indexés seulement en PDF/Excel manuel ou bloquée (403, CGU interdisant l'automatisation) | ne pas scraper ; noter dans `probe.json` statut ko + raison, passer à la source suivante, papercut |
| Moins de 2 titres indexés pour un émetteur sur une partie de la période | ne pas extrapoler : `flag_interp=True` seulement entre 2 titres, sinon NaN ; combiner émetteurs uniquement si documenté (spread FR/DE/IT) |
| Points morts courts aberrants (> 25 bp/jour récurrents) autour des fixings | vérifier l'ajustement du lag d'indexation et la saisonnalité HICP avant tout lissage ; documenter dans `method.md` |
| Tous les critères L0 échouent | NO-GO : stop, ne pas construire de courbe dégradée, envoyer les alternatives trouvées à l'orchestrator |

## Retour à l'orchestrator (max 10 lignes)
Deux retours : après l'étape 2 (verdict L0) puis en fin de brief.
STATUT: done|blocked|partial
LIVRABLES: <chemins>
VÉRIF: <commande lancée + résultat>
CIBLE RECOMMANDÉE: 1y|2y + raison en une ligne
HYPOTHÈSES À AJOUTER dans docs/assumptions.md: <≤3 puces>
BLOCAGES: <ou "aucun">
PAPERCUTS: <n déposés dans .team/papercuts.md>
