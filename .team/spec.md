# Spec — hicp-swap-commodities

## Objectif
Mesurer comment l'inflation implicite euro (cible publique : point mort allemand 10y, 5y exploratoire ; cible finale visée : swap HICPxT ZC 1y si un export CSV est fourni) co-évolue avec les commodités et réagit aux publications d'indicateurs macro publics, puis prévoir Δ(cible) à 1, 5 et 21 jours ouvrés hors échantillon.

## Décisions validées par Ben (2026-11-29)
- Pas de LSEG ni de Bloomberg. Cible = **point mort d'inflation reconstruit à partir de sources publiques** (obligations indexées OAT€i / Bund€i / BTP€i vs courbe nominale), en zéro-coupon, sur les maturités 1y/2y/5y/10y.
- Surprise = réel − prévision proxy (AR / modèle simple) estimée uniquement avec l'info disponible avant la publication.
- Granularité : journalière + event study autour des jours de publication.
- Clé FRED disponible dans `.env` (`FRED_API_KEY`).
- **2026-11-30, après le NO-GO L0** (aucun indexé € public journalier ne couvre le 1y/2y ; Bund€i seulement, 2y couvert 26 % des jours, aucun jour avant 2021) : cible = **point mort DE 10y** (depuis 2015) ; **5y** exploratoire (depuis 2018-04). Le pipeline doit accepter une autre cible via `--target`.

## Livrables (chacun testable)
| # | Livrable | Critère d'acceptation | Propriétaire |
|---|---|---|---|
| L0 | Faisabilité du point mort | `.team/reports/breakeven/feasibility.md` : sources trouvées (URL, format, licence), par source 1re/dernière date, fréquence, liste des titres indexés couverts. **Go** si ≥ 2 indexés € encadrent la maturité 2y la plupart des jours depuis ≤ 2012 et qu'une courbe nominale ZC publique journalière existe. Sinon **No-go** → stop, retour à Ben | breakeven |
| L1 | Courbe de points morts DE | `data/processed/breakeven.parquet` (`date, tenor, be_zc, n_bonds, flag_interp, issuer`) pour 10y (et 5y quand encadré), Bund€i vs courbe nominale Svensson Bundesbank, ajustement du lag d'indexation documenté. `tests/test_breakeven.py` : pas de doublon, be ∈ [−1 %, 5 %], moyenne 2022 > moyenne 2019 pour le 10y, aucune valeur hors des jours encadrés → vert | breakeven |
| L2 | Commodités & marché | `data/raw/market/*.parquet` journaliers : Brent, gaz TTF, blé, cuivre, or, EURUSD (FRED, ECB Data Portal ; autre source gratuite seulement si FRED/BCE ne couvrent pas, documentée). `.team/reports/data-market/coverage.md` (1re/dernière date, % manquants). `tests/test_market.py` (pas de doublon, prix > 0) → vert | data-market |
| L3 | Indicateurs macro + calendrier | `data/processed/releases.parquet` (`release_date, indicator, ref_period, actual, proxy_forecast, surprise, surprise_z`). Minimum : HICP EA flash & final (headline, core, énergie), flashs DE/FR/ES/IT, PPI EA, EC ESI + anticipations de prix, US CPI (vintages ALFRED), décisions de taux BCE. `tests/test_releases.py` : `proxy_forecast` n'utilise aucune donnée publiée à ou après `release_date` → vert | data-macro |
| L4 | Panel journalier | `data/processed/panel.parquet`, jours ouvrés TARGET, toutes les features datées t utilisables à la clôture de t. `tests/test_panel.py` (index unique, pas de look-ahead) → vert | stats |
| L5 | Analyse statistique | `python -m src.stats` → `reports/stats/summary.md` + figures : corrélations glissantes (niveaux & Δ), ADF/KPSS, cointégration (Engle-Granger/Johansen), Granger, pass-through Δbe ~ Δlog commodités (erreurs HAC), event study Δbe [−1,+1] vs surprise_z par indicateur | stats |
| L6 | Prévision ML | `python -m src.ml` → `reports/ml/results.csv` (modèle × horizon : RMSE, MAE, hit rate, Diebold-Mariano vs marche aléatoire), walk-forward fenêtre croissante. Baselines RW, AR ; modèles ridge/lasso, gradient boosting. `tests/test_ml_leakage.py` → vert. **Gelé (D7, 2026-12-11)** : hors CI et hors `reproduce.sh`, `uv run pytest -m ml` à la demande | ml |
| L7 | Synthèse | Rapport publié (artifact) : résultats, limites du proxy vs vrai swap, prochaines étapes | orchestrator |

## Actions requises
- Toute feature datée t n'utilise que l'info disponible au plus tard à la clôture de t (horodatage de publication, pas période de référence).
- Valeurs de 1re publication quand disponibles (ALFRED pour US) ; sinon documenter le biais de révision.
- Sorties lourdes dans `.team/reports/<nom>/` ; retour à l'orchestrator ≤ 10 lignes.
- Fetchs idempotents avec cache `data/raw/`, exit ≠ 0 sur erreur.
- Lire `FRED_API_KEY` via l'environnement ; ne jamais l'afficher ni la logger.

## Actions interdites
- commit / push sans accord de Ben
- Afficher, logger ou commiter le contenu de `.env`
- Scraper un site dont les CGU l'interdisent ou contourner un paywall
- Tuner les hyperparamètres sur la période de test finale
- Modifier un fichier dont on n'est pas propriétaire (passer par l'orchestrator)

## Fichiers partagés et propriétaire unique
| Fichier | Propriétaire |
|---|---|
| `pyproject.toml`, `uv.lock`, `.gitignore`, `docs/assumptions.md`, `src/__init__.py`, `tests/conftest.py` | orchestrator |
| `src/breakeven.py`, `data/raw/linkers/`, `data/raw/nominal/`, `data/processed/breakeven.parquet` | breakeven |
| `src/data_market.py`, `data/raw/market/` | data-market |
| `src/data_macro.py`, `src/surprise.py`, `data/raw/macro/`, `data/processed/releases.parquet` | data-macro |
| `src/panel.py`, `src/stats.py`, `data/processed/panel.parquet`, `reports/stats/` | stats |
| `src/ml.py`, `reports/ml/` | ml |

## Ordonnancement
Phase 1 (parallèle) : breakeven (L0 → go/no-go → L1), data-market, data-macro → Phase 2 : stats (L4 puis L5) → ml démarre dès que L4 est vert, en parallèle de L5 → L7.

## Contraintes
- Python 3.11+, pandas, statsmodels, scikit-learn, lightgbm ; env via `uv`. Besoin d'une nouvelle dépendance → demander à l'orchestrator.
- Le proxy 1y est le point faible (peu de titres indexés proches de l'échéance, saisonnalité forte) : si le 1y est trop bruité, la cible principale passe au 2y et le 1y devient exploratoire, sur décision de l'orchestrator avec Ben.
- Modèles : data-market = haiku ; data-macro = sonnet (logique surprise/vintages) ; breakeven / stats / ml = opus.

## Phase 4 — améliorations (validée par Ben le 2026-11-30)
Contexte : aucune source publique de swap HICPxT (vérifié : la BCE ne publie que des enquêtes SPF/CES). Ben ne veut pas utiliser la base de son employeur. On améliore donc la cible publique, l'économétrie et la prévision.

| # | Livrable | Critère de fin | Propriétaire |
|---|---|---|---|
| L3-bis | Vraies valeurs flash HICP EA | `hicp_flash_vintages.parquet`, `releases.parquet` avec `vintage=flash` | data-flash (en cours) |
| L8 | Courbe réelle ajustée | `breakeven.parquet` gagne `be_ns` (et `be_ns_ecb`) : Nelson-Siegel(-Svensson) réel ajusté chaque jour sur tous les Bund€i cotés, point mort ZC = nominal Svensson − réel ajusté (Fisher exact, saisonnalité comme `be_zc`). Critère : corrélation des Δ journaliers avec le contrôle BCE > celle de `be_zc` (0,53 ; 0,43 après 2023-04), écart de niveau moyen vs `be_zc` < 10 bp, tests verts | breakeven |
| L9 | Stats v2 | `reports/stats/summary_v2.md` : (a) réplication US sur `T5YIE`/`T10YIE` (FRED) vs Brent/WTI ; (b) correction de Dimson (Δlog Brent t et t−1) et Δ sur 2 jours ; (c) contrôles : point mort US retardé d'1 jour, Δ taux nominal 10y, EURUSD, VIX/VSTOXX ; (d) régimes : coefficient glissant, avant 2021 / 2021-2023 / après, asymétrie hausse/baisse ; (e) event study sur la composante énergie des flashs, taille d'effet minimale détectable, correction Holm sur les 17 indicateurs ; tout recoupé en hebdo ; sur `be_10y` et `be_ns_10y` | stats |
| L10 | ML v2 | `reports/ml/results_v2.csv` + `summary_v2.md` : ECM/VECM fondé sur la cointégration be–Brent, nouveaux algos (elastic net, random forest, extra trees, LightGBM réglé, SVR, MLP, Markov-switching AR, moyenne/stacking), horizons 1/5/21 j et cible hebdo, `--market-lag 1` par défaut, Model Confidence Set (Hansen, `arch.bootstrap.MCS`) sur l'ensemble des modèles, sur les deux cibles. Hold-out inchangé (2024-11 → 2026-11). **Gelé (D7, 2026-12-11)**, comme L6 | ml |

Propriétaires phase 4 :
| Fichier | Propriétaire |
|---|---|
| `src/flash_vintages.py`, `src/surprise.py`, `data/raw/eurostat_flash/`, `data/processed/hicp_flash_vintages.parquet`, `data/processed/releases.parquet` | data-flash |
| `src/breakeven.py`, `tests/test_breakeven*.py`, `data/processed/breakeven.parquet` | breakeven |
| `src/data_controls.py`, `data/raw/controls/`, `data/processed/controls.parquet`, `src/panel.py`, `src/stats.py`, `src/stats_v2.py`, `tests/test_controls.py`, `tests/test_panel.py`, `tests/test_stats*.py`, `data/processed/panel.parquet`, `reports/stats/` | stats |
| `src/ml.py`, `src/ml_v2.py`, `tests/test_ml*.py`, `reports/ml/` | ml |

Ordonnancement phase 4 : breakeven, stats et ml en parallèle. Signaux par fichier : breakeven écrit `.team/reports/breakeven/NS_GREEN.md` quand `be_ns` est dans `breakeven.parquet` ; stats écrit `.team/reports/stats/PANEL_V2_GREEN.md` quand `panel.parquet` contient `be_ns_*` et les contrôles. ml démarre avec le panel actuel et relance sur le panel v2 dès que ce signal apparaît. data-flash peut lancer `panel build` à la fin de sa collecte : la reconstruction est déterministe.
