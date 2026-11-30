# Brief — data-macro
Modèle: petit (sonnet) — Objectif unique: produire `data/processed/releases.parquet`, le calendrier des publications macro avec valeur publiée, prévision proxy et surprise sans look-ahead (L3).
Fichiers possédés: `src/data_macro.py`, `src/surprise.py`, `tests/test_releases.py`, `data/raw/macro/`, `data/processed/releases.parquet`, `.team/reports/data-macro/` — Lecture seule: `.team/spec.md`, `pyproject.toml`, `.env`

Contexte : projet `uv` (Python 3.12), lancer via `uv run`. `FRED_API_KEY` dans `.env` (charger avec `python-dotenv`, ne jamais l'afficher). Besoin d'une dépendance → demander à l'orchestrator.

Indicateurs (minimum) et sources à vérifier :
- HICP EA flash & final, headline / core / énergie : Eurostat API (`prc_hicp_manr`, `prc_hicp_minr` ; ⚠ `prc_hicp_midx` est gelé à 2025-12 depuis le passage à l'ECOICOP v2, vérifier que la série choisie va jusqu'en 2026 ; datasets flash à identifier).
- Flashs nationaux DE/FR/ES/IT : Eurostat (HICP national) ; dates de publication des instituts nationaux.
- PPI EA : Eurostat `sts_inppd_m`.
- EC ESI + anticipations de prix (industrie, consommateurs) : Eurostat `ei_bssi_m_r2` / enquêtes BCS de la Commission.
- US CPI : ALFRED (`CPIAUCSL`, `CPILFESL`, endpoint `series/observations` avec `realtime_start`/`realtime_end`) → donne la date exacte et la 1re publication.
- Décisions de taux BCE : ECB Data Portal `FM.D.U2.EUR.4F.KR.DFR.LEV` (taux de dépôt) + dates des réunions de politique monétaire.

Définitions :
- `release_date` = date de publication (pas la période de référence). Colonne `date_source` ∈ {exact, rule} : `rule` si reconstruite par règle de calendrier (règle documentée dans le rapport).
- `actual` = 1re publication si disponible (ALFRED), sinon dernière valeur + `vintage=latest`.
- `proxy_forecast` = prévision d'un AR(p) (p choisi par BIC) estimé en fenêtre croissante **uniquement sur les valeurs publiées strictement avant `release_date`** ; décisions BCE : proxy = taux précédent.
- `surprise = actual − proxy_forecast` ; `surprise_z` = surprise / écart-type des surprises passées (fenêtre croissante, ≥ 24 obs, NaN avant).

## Étapes
1. Fetch des séries avec cache — Commande: `uv run python -m src.data_macro fetch` — Vérif: un fichier par indicateur dans `data/raw/macro/` ; 2e exécution = « cache hit ».
2. Calendrier des publications — Commande: `uv run python -m src.data_macro calendar` — Vérif: chaque (indicator, ref_period) a une `release_date` et un `date_source` ; % `exact` par indicateur écrit dans `.team/reports/data-macro/calendar.md`.
3. Surprises — Commande: `uv run python -m src.surprise build` — Vérif: `data/processed/releases.parquet` existe avec les colonnes de la spec + `date_source, vintage`.
4. Tests anti look-ahead — Commande: `uv run pytest tests/test_releases.py -q` — Vérif: vert ; tests : (a) recalculer `proxy_forecast` d'une publication en tronquant les données à `release_date − 1 jour` donne la même valeur, (b) pas de doublon (indicator, ref_period), (c) `surprise_z` NaN tant que < 24 surprises passées.
5. Résumé — Commande: `uv run python -m src.surprise summary` — Vérif: `.team/reports/data-macro/summary.md` : par indicateur, nb de publications, 1re date, écart-type de la surprise, part `exact`/`rule`, biais de révision connu.

## Error recovery
| Symptôme | Action |
|---|---|
| Eurostat API renvoie 404 ou un dataset renommé | chercher le code via `https://ec.europa.eu/eurostat/api/dissemination/catalogue/toc/txt?lang=en` (filtrer « HICP »), mettre à jour la config, noter le code dans le rapport |
| Pas de dates de publication historiques pour un indicateur | construire une règle (ex. flash HICP = dernier jour ouvré du mois ou 1er ouvré du mois suivant), `date_source=rule`, documenter la règle et l'écart vs les dates exactes connues |
| ALFRED renvoie trop de vintages (réponse lourde ou timeout) | demander `output_type=4` (initial release only) plutôt que tous les vintages |
| AR(p) ne converge pas ou historique < 36 obs | utiliser la marche aléatoire (proxy = valeur précédente) pour cet indicateur et le signaler dans `summary.md` |

## Retour à l'orchestrator (max 10 lignes)
STATUT: done|blocked|partial
LIVRABLES: <chemins>
VÉRIF: <commande pytest + résultat>
INDICATEURS: <n couverts / n demandés ; manquants>
HYPOTHÈSES À AJOUTER dans docs/assumptions.md: <≤3 puces>
BLOCAGES: <ou "aucun">
PAPERCUTS: <n déposés dans .team/papercuts.md>
