# Brief — data-flash
Modèle: petit (sonnet) — Objectif unique: récupérer les vraies valeurs flash du HICP zone euro (headline, core, énergie) depuis les communiqués Eurostat, avec leur date exacte de publication, et les substituer aux valeurs finales dans `releases.parquet` (L3-bis).
Fichiers possédés: `src/flash_vintages.py`, `src/surprise.py`, `tests/test_flash_vintages.py`, `tests/test_releases.py`, `data/raw/eurostat_flash/`, `data/processed/hicp_flash_vintages.parquet`, `data/processed/releases.parquet`, `.team/reports/data-flash/` — Lecture seule: `.team/spec.md`, `docs/assumptions.md`, `src/data_macro.py`, `pyproject.toml`

Contexte : projet `uv` (Python 3.12), lancer via `uv run`. Aujourd'hui, `actual` des indicateurs `hicp_ea_flash_*` vaut la valeur finale (look-ahead d'environ 2 semaines), d'où l'interdiction des features flash en ML. Besoin d'une dépendance (ex. parseur HTML) → l'écrire dans le rapport, utiliser la stdlib (`html.parser`, `re`) en attendant.

Source (faisabilité vérifiée par l'orchestrator le 2026-11-30) :
- Pages « Euro indicators » d'Eurostat : `https://ec.europa.eu/eurostat/web/products-euro-indicators/w/2-DDMMYYYY-ap` où DDMMYYYY = date de publication du flash. Exemples valides : `2-30112012-ap` (titre « Euro area inflation estimated at 2.2% »), `2-01022019-ap` (« Euro area annual inflation expected to be 1.4% »), `2-01102025-ap`.
- Une date fausse renvoie HTTP 200 avec un titre « EU Login » ou un autre communiqué (ex. PIB) : valider sur le titre (doit contenir « inflation ») et sur le mois de référence cité dans le texte.
- Dates candidates : `release_date` des `hicp_ea_flash_headline` de `data/processed/releases.parquet` (dates reconstruites par règle, ±1-2 jours ouvrés) → essayer la date puis ±1, ±2, ±3 jours calendaires.
- Réutilisation autorisée (décision Commission 2011/833/UE, citer Eurostat). `robots.txt` n'interdit pas ce chemin.

Règles de collecte :
- 1 requête par seconde maximum, User-Agent générique (`hicp-research/0.1`), aucun identifiant personnel.
- Cache brut obligatoire dans `data/raw/eurostat_flash/` (un fichier par URL testée, y compris les échecs, pour ne jamais refaire une requête).
- Aucune donnée dans git (`data/` est ignoré).

Sorties :
- `data/processed/hicp_flash_vintages.parquet` : `ref_period, release_date, headline_yoy, core_yoy, energy_yoy, source_url, parse_status` (`core` = « excluant énergie, alimentation, alcool et tabac » tel que libellé par Eurostat ; NaN si absent du communiqué).
- `releases.parquet` reconstruit : pour `hicp_ea_flash_{headline,core,energy}`, `actual` = valeur flash, `vintage='flash'`, `release_date` = date du communiqué, `date_source='exact'` quand le communiqué est trouvé ; sinon ligne inchangée (`vintage='latest'`). Surprises et `surprise_z` recalculées avec la même méthode AR/BIC qu'avant.

## Étapes
1. Collecte avec cache — Commande: `uv run python -m src.flash_vintages fetch` — Vérif: fichiers dans `data/raw/eurostat_flash/` ; 2e exécution = 0 requête réseau (« cache hit »).
2. Parsing — Commande: `uv run python -m src.flash_vintages build` — Vérif: `hicp_flash_vintages.parquet` existe ; `.team/reports/data-flash/coverage.md` donne par année le nb de mois trouvés / attendus et le 1er mois couvert.
3. Contrôle de cohérence — Commande: `uv run python -m src.flash_vintages check` — Vérif: écart flash − final (Eurostat `prc_hicp_manr`/`prc_hicp_minr`) : part des mois où l'écart = 0, max |écart| ≤ 0.3 pp, sinon lister les mois suspects (erreur de parsing probable).
4. Intégration — Commande: `uv run python -m src.surprise build` — Vérif: `releases.parquet` reconstruit ; nb de lignes inchangé par rapport à avant (5 140) ; part `vintage='flash'` par indicateur dans le rapport.
5. Tests — Commande: `uv run pytest -q` — Vérif: tout vert (119 tests existants + nouveaux) ; nouveaux tests : (a) parsing sur 3 pages en cache de formats différents (2012, 2019, 2025), (b) une page « EU Login » ou PIB est rejetée, (c) pour chaque ligne `vintage='flash'`, `release_date` ≤ date de publication du final du même mois, (d) le test anti look-ahead de `proxy_forecast` existant passe toujours.

## Error recovery
| Symptôme | Action |
|---|---|
| HTTP 403/429 ou page Cloudflare | arrêter la collecte, ne pas contourner, statut partial avec le nb de mois obtenus |
| Communiqués avant ~2012 introuvables par ce motif d'URL | s'arrêter à la 1re année couverte, la noter dans `coverage.md`, ne pas chercher d'autre site |
| Titre sans chiffre ou format inconnu | chercher le chiffre dans le 1er paragraphe ; sinon `parse_status='fail'`, garder la ligne finale |
| Écart flash − final > 0.3 pp | vérifier le mois de référence parsé (confusion mois précédent cité dans le texte) avant d'accepter |

## Retour à l'orchestrator (max 10 lignes)
STATUT: done|blocked|partial
LIVRABLES: <chemins>
VÉRIF: <pytest + résultat>
COUVERTURE: <headline n/N mois, 1er mois ; core n/N ; energy n/N>
ÉCART FLASH-FINAL: <% mois identiques, max |écart|>
HYPOTHÈSES À AJOUTER dans docs/assumptions.md: <≤3 puces>
BLOCAGES: <ou "aucun">
PAPERCUTS: <n déposés dans .team/papercuts.md>
