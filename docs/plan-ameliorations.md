# Plan d'améliorations — hicp-swap-commodities

Date : 2026-12-09. Document de travail, rien n'est codé. Méthode : cadrage, vérification de chaque piste, ordre « le plus risqué et le plus fondateur d'abord » ; pour le partage entre repos, deux formes comparées, une recommandée.

Lu : `README.md`, `docs/assumptions.md`, `reports/ml/JOURNAL.md`, `reports/ml/summary_v2.md`, `reports/stats/summary_v2.md`, `git log`, le code cité, et les deux repos voisins `inflation-index-conventions-engine` (iice) et `inflation-trading-model`.

## 0. État de départ (mesuré)

- **Tests sans données, hors réseau** (`uv run --offline pytest -q`, proxy HTTP mort pour bloquer tout appel) : 216 tests, **39 passent, 56 skip, 8 échouent, 113 en erreur**. Aucun dossier `data/` n'existe, ni dans ce worktree ni dans le checkout principal ni dans les autres worktrees : les chiffres du README ne sont pas rejouables sans refetch (clé FRED, Eurostat à ~15 s par requête).
- Les erreurs viennent de fixtures qui font `assert parquet.exists()` au lieu de `pytest.skip` (ex. `tests/test_breakeven.py:14`), alors que d'autres fichiers sautent proprement (`tests/test_market.py:24`, `tests/test_panel.py:17`). Les tests ne font eux-mêmes aucun appel réseau : les fetchers sont simulés (`tests/test_flash_vintages.py:199`).
- Pas de CI (`.github/` absent), pas de `ruff` (incident du 2026-12-01), pas de marqueur pytest, et un pipeline de 11 commandes à taper à la main (README).

## 1. Vérification des pistes de l'audit

| Piste de l'audit | Verdict | Preuve |
|---|---|---|
| Fetcher FRED dupliqué (`data_market.py:76/92`, `data_macro.py:97/122`, `data_controls.py:60/68`) | **Confirmé, à nuancer** | `_fred_key` est copié 3 fois (`data_market.py:76`, `data_macro.py:97`, `data_controls.py:60`) et `fetch_fred` 2 fois (`data_market.py:92`, `data_controls.py:68`). `data_macro.py:122` est `fetch_alfred` : endpoint de vintages, autres paramètres, donc pas un doublon, mais il peut partager la clé et la reprise. En plus : `T5YIE`, `T10YIE` et `DEXUSEU` sont téléchargées deux fois (`data_market.py:62-66` et `data_controls.py:51-53`, incident « séries FRED en double »). Autres doublons : `target_holidays` (`data_macro.py:201`, jusqu'en 2030, et `panel.py:59`, jusqu'en 2035) et `md_table` (`data_macro.py:430`, `stats.py:62`). |
| Pas de reprise (retries) | **Confirmé** | Seuls `data_controls.fetch_fred` (3 essais, `data_controls.py:70`) et le `Fetcher` Eurostat de `flash_vintages.py` (429, `Retry-After`) reprennent. `data_market`, `data_macro` et `breakeven` échouent au premier incident réseau. |
| Pas de contrôle de schéma | **Confirmé** | Les parquets partagés (`breakeven`, `releases`, `controls`, `panel`) ne sont contrôlés qu'après coup, par des tests qui exigent les données. Rien à l'écriture. L'incident « panel v2 reconstruit avant le signal » demandait déjà un contrat de colonnes. |
| Règle m+2 (`breakeven.py:515-522`) = risque de look-ahead | **Faux sur le risque, vrai sur la précision** | La règle est prudente : le mois m n'est réputé connu qu'au 1er de m+2, alors que l'HICP final sort vers le 17 de m+1. Elle ne crée aucun look-ahead, seulement un mois de retard la moitié des jours. Effet limité à `be_zc_lag` (pas la cible) et à la fenêtre saisonnière de 5 ans (effet négligeable). Les dates finales exactes existent déjà dans ce repo depuis 2015 (`data_macro.ea_final_exact_dates_checked`, `data_macro.py:323`) : pas besoin d'iice pour ça. |
| Dates de flash par règle à ±1-2 j | **En partie dépassé** | Le flash EA headline porte déjà sa date exacte depuis 2018-03 (`flash_vintages` → `date_source='exact'`, `surprise.py:172`). Restent par règle : flash EA 2015 → 2018-02, flashs nationaux DE/FR/ES/IT, PPI, enquêtes de la Commission. |
| Calendriers vérifiés d'iice et d'inflation-trading-model | **Utile, mais pas là où l'audit le dit** | iice : `data/calendars/publication/HICPXT_EA.csv` = **final seulement, 2024-12 → 2027-11** (36 mois, `in_flash = false` dans `HICPXT_EA.toml`) : rien pour l'historique, rien sur les flashs, mais utile pour un test prospectif. inflation-trading-model : `data/release_calendar.csv`, 2017-08 → 2025-12, chaque date vérifiée par URL : flash EA 100/101, final EA 100/101, IT 100/101, FR 90/101, ES 89/101, **DE 0/101**. C'est la seule source historique utile, surtout pour les flashs nationaux. |
| Modules v1 `ml.py` / `stats.py` = dette | **Faux s'il s'agit de les supprimer** | `ml_v2` importe 15 symboles de `ml` (`walk_forward_splits`, `build_features`, `diebold_mariano`, `Prep`…) et `stats_v2` en importe 14 de `stats` (`load_panel`, `hac_slope`, `event_table`…). Ce sont les bibliothèques de base. Seules les commandes CLI v1 (`ml run/summary/explain`, `stats …`) produisent des sorties figées. |
| Artefacts versionnés | **Confirmé** | Le commit `f80eb98` ignore `reports/ml/*.parquet`, mais `predictions.parquet`, `predictions_be_5y.parquet` et `predictions_mlag1.parquet` restent suivis : `.gitignore` n'agit pas sur un fichier déjà suivi. `reports/` = 50 fichiers suivis, 2,0 Mo. |
| Package nommé `src` | **Confirmé, à ne pas corriger** | `from src import …` et `python -m src.x` partout (tests, README). Renommer touche tout et n'apporte rien tant qu'aucun autre repo n'importe ce code. |
| Le ML quotidien ne bat pas la marche aléatoire | **Confirmé** | `JOURNAL.md` : 7 essais, ~200 tests de Diebold-Mariano, aucun gain après correction ; le hold-out a été vu à chaque essai. |
| Event study intrajournalière | **Infaisable sur données publiques** | La Bundesbank publie un relevé par jour, pris vers midi (heure exacte non documentée). Il n'existe aucune cotation Bund€i intrajournalière publique : il faudrait des données sous licence (décision de Ben). |
| Passer en hebdo | **Déjà fait** | Cible hebdo en ML (JOURNAL #4), recoupement hebdo dans toute la stats v2. Pas un nouvel axe. |
| Point mort FR/IT | **Bloqué** | AFT derrière Cloudflare, pas de série BTP€i journalière publique (`docs/assumptions.md`, NO-GO L0). Seule voie : un export manuel par Ben dans `data/raw/linkers/manual/` (incident AFT). |
| iice comme source de fixings | **Confirmé** | L'audit du 2026-12-09 relevait un champ `published_on` vide sur les 697 lignes de `data/fixings/HICPXT_EA.csv` depuis 1999-12, chacune avec sa source et son `vintage` (646 `final`, 51 `revised`). Dans la [copie du 2026-12-23](../vendor/iice/HICPXT_EA.csv), `published_on` indique la date de première publication pour 131 mois, de janvier 2016 à novembre 2026. Avant 2016, cette date reste inconnue (voir [ADR 0003](adr/0003-fixings-publication-label.md)). Les 5 Bund€i de `breakeven.py` (`DE0001030542/559/567/575/583`) sont décrits dans `iice/data/instruments/`, avec des golden tests Finanzagentur. |

## 2. Axes classés valeur / effort

Taille : S ≤ ½ jour, M ≤ 2 jours, L > 2 jours.

| # | Axe | Valeur | Taille | Dépend de | Vague |
|---|---|---|---|---|---|
| A1 | Tests sans données : skip propre + marqueurs `data` et `slow` | haute | S | — | 1 |
| A2 | `ruff` en dev + config minimale | moyenne | S | — | 1 |
| A3 | Pipeline lancé par une commande | haute | S | — | 1 |
| A4 | CI (lint + tests sans données) | haute | S | A1, A2, décision D1 | 1 |
| A5 | Sortir les 3 parquets suivis de l'index git | basse | S | décision D6 | 1 |
| A6 | Contrat de colonnes vérifié à l'écriture | haute | S-M | A1 | 1 |
| A7 | Un seul client HTTP/FRED avec reprise, une série = un propriétaire | moyenne | M | A1, A6 | 2 |
| A8 | Partage avec iice et trading-model : instantanés versionnés | haute | M | décision D2 | 2 |
| A9 | Dates de publication vérifiées (flashs nationaux, EA 2017-2018) | moyenne | M | A8 | 2 |
| A10 | Recouper l'indexation Bund€i avec iice | moyenne | S-M | A8 | 2 |
| A11 | Heure du relevé Bundesbank vs heure des publications | moyenne | S | — | 2 |
| R1 | Test prospectif gelé (forward test) | haute | S à monter, valeur qui croît avec le temps | A3, A8 | 3 |
| R2 | Event study empilée (flash EA + nationaux) | moyenne | S-M | A9, A11 | 3 |
| R3 | Surprise mesurée contre le nowcast d'inflation-trading-model | moyenne-haute | L | A8, D3 | 3 |
| A12 | Petits doublons (`target_holidays`, `md_table`) | basse | S | A1 | 3 |
| A13 | Dates de première publication pour `be_zc_lag` quand le règlement requiert L+1 | basse | S | — | Fait le 2026-12-25 |
| — | Event study intrajournalière, point mort FR/IT | ? | L | décisions D4, D5 | hors plan tant que Ben n'a pas tranché |

### A1 — Tests exécutables sans données (S)
- **Quoi** : chaque fixture qui lit un parquet fait `pytest.skip` quand il manque, comme `tests/test_market.py:24`, au lieu d'un `assert`. Marqueur `data` sur les tests qui lisent `data/`, marqueur `slow` sur ceux qui reconstruisent le panel (`build_panel` ×6 dans `test_panel` et `test_controls`). Déclarer les deux dans `pyproject.toml`.
- **Pourquoi** : 113 erreurs et 8 échecs aujourd'hui sans `data/` ; incident « pytest complet ×20 plus lent avec les workers en parallèle ». Sans ça, pas de CI possible.
- **Fin** : sans `data/`, `pytest -m "not data"` → 0 échec, 0 erreur. Les 39 tests verts d'aujourd'hui restent verts.

### A2 — ruff (S)
- **Quoi** : `ruff` dans le groupe `dev`, règles par défaut plus `I` (imports), sans reformater tout le code en une fois.
- **Pourquoi** : incident du 2026-12-01 (« `ruff` absent de l'environnement uv ») ; des `# noqa: E731/E402` sont déjà posés à la main (`breakeven.py:502`, `stats_v2.py:24-32`).

### A3 — Pipeline lancé par une commande (S)
- **Quoi** : `scripts/reproduce.sh` (bash, `set -euo pipefail`) qui reprend dans l'ordre les 11 lignes du README, avec `--from <étape>` pour reprendre. Pas de Make, pas d'outil d'orchestration.
- **Pourquoi** : l'ordre est fragile. `surprise build` doit tourner deux fois (avant et après `flash_vintages`), et `panel build` doit suivre tout rebuild de `releases` (incident « test_saved_matches_build rouge après rebuild de releases »).
- **Fin** : sur un clone propre avec `.env`, une commande reproduit `reports/` (vérifié par `git diff --stat reports/`).

### A4 — CI (S)
- **Quoi** : un workflow : `uv sync`, `ruff check`, `pytest -m "not data and not slow"`. Pas de fetch en CI (clé FRED, quotas Eurostat).
- **Dépend de** la décision D1 (runner).

### A5 — Parquets suivis malgré `.gitignore` (S)
- **Quoi** : `git rm --cached reports/ml/predictions*.parquet`. Les fichiers restent sur disque.
- **Pourquoi** : voir §1. Commit à faire par Ben.

### A6 — Contrat de colonnes à l'écriture (S-M)
- **Quoi** : une fonction `check_frame(df, schema)` (colonnes, types, clé unique, bornes) appelée juste avant chaque `to_parquet` des 4 parquets partagés. Les schémas reprennent la spec (`breakeven.parquet` : `date, tenor, be_zc, …` ; `releases.parquet` : `release_date, indicator, ref_period, …`). Pas de pandera : une vingtaine de lignes suffisent.
- **Pourquoi** : aujourd'hui une colonne renommée ne se voit que dans un test aval qui exige les données (incident « panel v2 reconstruit avant le signal »). La vérification à l'écriture se teste sans données, sur un DataFrame jouet.

### A7 — Client HTTP/FRED unique avec reprise (M)
- **Quoi** : un module avec `fred_key()` et `get(url, params, what)` (3 essais, attente croissante, jamais l'URL dans l'erreur puisqu'elle contient la clé, comportement actuel de `data_controls.py:73`). `data_market`, `data_macro` (FRED, ALFRED, Eurostat, BCE) et `data_controls` l'utilisent. `data_controls` relit `data/raw/market/` pour `T5YIE`, `T10YIE` et `DEXUSEU` au lieu de les retélécharger. Le `Fetcher` d'Eurostat de `flash_vintages` garde sa propre logique (429 et quota), qui est plus fine.
- **Pourquoi** : voir §1 (3 copies de la clé, 2 fetchers FRED, 3 séries en double, pas de reprise dans 3 modules sur 4).
- **Test d'abord** : un faux `requests.get` (même motif que `tests/test_flash_vintages.py:199`) qui renvoie 500 puis 200 → succès ; 3 × 500 → erreur sans la clé dans le message.

### A8 — Partage avec iice et inflation-trading-model (M) — `architect`
Deux formes comparées :

| | Forme 1 : dépendance Python `iice @ git+…@v0.1.0` | Forme 2 : instantanés versionnés |
|---|---|---|
| Ce qui entre | le moteur (C++/pybind11) + `iice fetch` | `vendor/iice/HICPXT_EA.csv`, `vendor/iice/HICPXT_EA_calendar.csv`, `vendor/itm/release_calendar.csv` + `vendor/SOURCES.toml` (repo, commit, sha256) |
| CI | compilation C++ et réseau | hors ligne |
| Mise à jour | `uv lock --upgrade-package iice` | recopier + nouveau hash, un test vérifie les sha256 |
| Gain propre | `index_ratio` exact et sa trace | aucun calcul, seulement les données |

**Recommandation : forme 2** pour les fixings et les calendriers : chaque donnée garde un seul propriétaire (iice pour les fixings et le calendrier à venir, trading-model pour le calendrier historique), ce repo ne fait que lire, et la CI reste hors ligne. La forme 1 seulement dans un test optionnel (`pytest.importorskip("iice")`) pour A10. `vendor/` et non `data/`, parce que `data/` est ignoré par git. Licences : données Eurostat, INE, Istat et INSEE déjà vérifiées dans les deux repos sources.

### A9 — Dates de publication vérifiées (M)
- **Quoi** : dans `data_macro`, une date du calendrier vérifié remplace la date de règle quand elle existe (`date_source='verified'`). Cela concerne le flash EA 2017-08 → 2018-02, les flashs FR, IT et ES 2017-08 → 2025-12, et le final EA comme contrôle croisé d'ALFRED. Rapporter l'écart à la règle par indicateur, puis relancer `surprise build`, `panel build` et l'event study.
- **Pourquoi** : la règle se trompe d'un jour pour ~37 % des mois (mesuré sur le flash EA, `docs/assumptions.md`). La fenêtre [−1,+1] l'absorbe, mais pas la feature « jours jusqu'au prochain flash », ni une fenêtre [0] (voir A11).
- **Limite** : flash DE introuvable (Destatis, robots.txt) ; 2015 → 2017-07 reste par règle ; PPI et enquêtes : aucune source.
- **Test d'abord** : `test_releases.py` vérifie déjà que la surprise n'utilise que le passé ; ajouter qu'une date `verified` n'est jamais antérieure à la fin du mois de référence − 4 jours (même règle que trading-model).

### A10 — Recouper l'indexation Bund€i avec iice (S-M)
- **Quoi** : un test qui compare `breakeven._ref_index` (`breakeven.py:507`) à l'indice de référence d'iice pour les 5 ISIN, sur les dates des golden files Finanzagentur.
- **Pourquoi** : le calcul du ratio d'indexation n'est vérifié aujourd'hui contre aucune source officielle ; iice l'est (golden tests).

### A11 — Heure du relevé Bundesbank (S, sonde)
- **Fait** : relevé « vers midi », avant le CPI américain (8 h 30 à New York) et, sauf surprise sur l'heure exacte, après l'IPCH d'Eurostat (11 h à Luxembourg) ; sources dans `docs/assumptions.md`, « Panel et look-ahead ».
- **Reste ouvert** : l'heure exacte. Tester, par indicateur, si la réaction se lit en t ou en t+1.
- **Pourquoi** : la corrélation mesurée dans les statistiques v2 passe de 0,50 en journalier à 0,69 sur deux jours. Un décalage des heures de relevé est une hypothèse. La différence de corrélation ne suffit pas à l’établir.

### R1 — Test prospectif gelé (S à monter)
- **Quoi** : figer aujourd'hui 2 ou 3 modèles (RW, ECM be–Brent, meilleur linéaire) et leurs hyperparamètres dans un fichier daté, puis noter chaque semaine leurs prévisions sur les données postérieures au 2026-11-27, sans jamais réajuster. Le calendrier d'iice (2024-12 → 2027-11) donne les dates finales à venir.
- **Pourquoi** : le hold-out 2024-11 → 2026-11 a été consulté 7 fois (`JOURNAL.md`). Aucun gain futur mesuré dessus ne sera crédible. Seul un échantillon jamais vu peut trancher.
- **Ne pas faire** : ajouter des modèles au ML quotidien. Sept essais et ~200 tests DM disent la même chose.

### R2 — Event study empilée (S-M)
- **Quoi** : une seule régression sur tous les flashs (EA + FR, IT, ES, avec effets fixes par indicateur), surprises standardisées, fenêtre choisie selon A11.
- **Pourquoi** : la taille d'effet minimale détectable est de 1,3 bp par σ indicateur par indicateur (`reports/stats/summary_v2.md` §5). Empiler multiplie les événements par ~4 et fait baisser cette taille d'environ ½ si les effets sont proches.

### R3 — Surprise contre un nowcast (L)
- **Quoi** : remplacer la prévision AR(p) des flashs EA par le nowcast d'inflation-trading-model (prix de l'énergie → HICP), calculé uniquement avec l'information disponible avant la publication.
- **Pourquoi** : la surprise actuelle contient une part que les économistes prévoyaient (`docs/assumptions.md`), ce qui dilue tout effet. Un nowcast nourri par l'énergie est plus proche du consensus de marché.
- **Dépend de** l'existence d'un nowcast rejouable en temps réel côté trading-model (`reports/a_v1_eval.md` existe ; disponibilité historique à vérifier) et de la décision D3.

### A12, A13 — Petite dette (S)
- `target_holidays` : une seule définition (celle de `panel.py:59`, qui va jusqu'en 2035 ; celle de `data_macro.py:201` s'arrête en 2030). `md_table` : une seule (`stats.py:62`).
- A13 réalisé. L reste l'ancre m+2. Quand le règlement requiert L+1, les deux premières publications doivent partager la même base et précéder le jour de transaction à Berlin. Le [contrôle de saisonnalité](assumptions.md#point-mort-breakeven) exclut `be_zc_lag` des tests prédictifs.
- Non retenu : renommer le package `src` ; supprimer `ml.py`/`stats.py` (ce sont les bibliothèques de la v2).

## 3. Ordre conseillé

**Vague 1 — fondations (≈ 2 jours)** : A1 → A2 → A3 → A6 → A4 (après D1), A5 (après D6). Fin de vague : CI verte sans données, une commande reproduit `reports/`.

**Vague 2 — données (≈ 4-5 jours)** : A11 (sonde, à faire tôt car elle oriente R2) → A8 → A7 → A9 → A10. Fin de vague : chaque série a un seul propriétaire, chaque date de publication porte sa source (`rule`, `exact`, `verified`), et l'indexation est recoupée avec iice.

**Vague 3 — recherche** : R1 dès la fin de A3 (son intérêt croît avec le temps, donc plus il démarre tôt, mieux c'est), puis R2, puis R3 si D3 le permet ; A12 au fil de l'eau.

## 4. Décisions à prendre par Ben

- **D1** — Runner de CI : GitHub hébergé, ou `local-ci` ? `local-ci` ne doit jamais servir un repo public (`~/Code/local-ci/README.md`) : visibilité de ce repo à confirmer.
- **D2** — Partage avec iice : instantanés versionnés (recommandé) ou dépendance Python.
- **D3** — Le calendrier historique vérifié reste-t-il dans inflation-trading-model ou migre-t-il dans iice (une seule source pour les trois repos) ? Et le nowcast de trading-model est-il fait pour être réutilisé ici ?
- **D4** — Données intrajournalières sous licence pour une vraie event study : oui ou non.
- **D5** — Export manuel AFT pour un point mort FR : oui ou non.
- **D6** — Commit de `git rm --cached` sur les 3 parquets.
- **D7** — Arrêter le ML quotidien au profit du test prospectif gelé (R1). **Tranché le 2026-12-11 : oui.** ML hors CI et hors `reproduce.sh`, code et tests gardés (`pytest -m ml`), tag local `research-frozen`.

Décisions d'architecture : `docs/adr/` (une ADR par changement de structure, statut « proposé » jusqu'au merge).
