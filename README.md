# hicp-swap-commodities

Comment l'inflation implicite euro réagit aux commodités et aux publications macro, puis tentative de prévision par machine learning.

La cible visée est le swap HICPxT zéro-coupon 1y. Sans données sous licence, le projet reconstruit un **point mort d'inflation allemand 10y** (5y en exploratoire) à partir de sources publiques : Bund€i de la Bundesbank contre la courbe nominale Svensson. Le pipeline accepte une autre cible via `--target`.

## Résultats (données jusqu'au 2026-11-27)

- **Brent** : +1 % ≈ +0,4 bp de point mort 10y, en hebdo comme en journalier une fois corrigé le décalage des clôtures (Dimson : 0,13 → 0,38 bp ; les cotations Bundesbank sont relevées en cours de journée). Plus fort sur le 5y (0,60). Même ordre de grandeur que les points morts américains (US 10y 0,43, US 5y 0,64) : l'euro n'est pas moins sensible au pétrole.
- **Contrôles** (point mort US de la veille, taux nominal, EURUSD, VIX) : le coefficient tombe à ≈ 0,2 bp, borne basse puisque ces contrôles portent une partie du même choc. Pas de régime 2021-2023 plus fort ni d'asymétrie hausse/baisse robustes.
- **Publications macro** (17 indicateurs, surprise = écart à un AR ; flashs HICP EA en vraie valeur flash depuis 2018-03) : aucun effet détectable sur le 10y après correction de Holm ; l'échantillon ne voit pas d'effet inférieur à ≈ 1,3 bp par écart-type de surprise.
- **Prévision** (17 modèles dont ridge, lasso, elastic net, forêts, LightGBM, SVR, MLP, Markov-switching, ECM/VECM, stacking ; walk-forward ; Model Confidence Set) : aucun modèle ne bat la marche aléatoire, à 1, 5, 21 jours ni en hebdo. Audit indépendant : pas de fuite. Historique des essais : `reports/ml/JOURNAL.md`.

Détails : `reports/stats/summary_v2.md`, `reports/ml/summary_v2.md`, hypothèses dans `docs/assumptions.md`.

## Reproduire

```bash
uv sync
cp .env.example .env              # puis renseigner FRED_API_KEY (clé gratuite sur fred.stlouisfed.org)
scripts/reproduce.sh              # fetch → panel → stats → ML → tests, dans l'ordre
scripts/reproduce.sh --from panel # repart des données déjà en cache
```

Le script s'arrête à la première erreur. Les étapes et leurs commandes sont listées dans `scripts/reproduce.sh`. Sans `data/`, `uv run pytest -q` saute les tests qui lisent les sorties du pipeline (marqueur `data`) ; `-m "not slow"` écarte ceux qui reconstruisent le panel.

Les données brutes et traitées (`data/`) ne sont pas versionnées : elles se retéléchargent depuis FRED, la BCE, Eurostat, la Bundesbank et Yahoo Finance, chacun sous ses propres conditions d'utilisation.

`breakeven build` écrit aussi `data/snapshots/breakeven_observations.csv`, le `be_zc` en table longue d'observations (colonnes `series_id, ref_period, value, available_at` d'`inflation_model.observations`, plus `source_key`, `vintage` = date du dernier fetch, `sha256` des entrées brutes), et son entrée dans `data/snapshots/SOURCES.toml` (commit, sha256 du CSV). `available_at` est en UTC avec fuseau, alors qu'`inflation_model` stocke aujourd'hui l'heure de Paris sans fuseau : à la lecture, le convertir avec `pd.to_datetime(s).dt.tz_convert("Europe/Paris").dt.tz_localize(None)`. Un repo voisin recopie le CSV et vérifie ce sha256.

`python -m src.zc_curve build` (après `breakeven build`) écrit une courbe zéro-coupon HICPxT **synthétique** dans le même format : taux par pilier 1y/2y/5y/10y, indices attendus mois par mois, forwards 1y1y/2y3y/5y5y et carry/roll 1 mois (`data/snapshots/hicpxt_zc_synth_*.csv`). Aucune cotation de swap publique n'existe : c'est le point mort cash des Bund€i plus un écart ι (swap − cash, 0 par défaut) plus la saisonnalité estimée sur 10 ans de fixings recopiés d'iice (`vendor/iice/`, sha256 dans `vendor/SOURCES.toml`). Le court terme est le plus souvent extrapolé à plat, ce que signalent les séries `extrap_*`. `python -m src.zc_curve iota` affiche la sensibilité du dernier jour à ι (grille −30 à +30 bp). Formules et limites : `docs/assumptions.md`.

`python -m src.egb fetch` puis `build` écrivent la courbe nominale Bund (zéro-coupon et pair, 1 à 30 ans, depuis les paramètres Svensson de la Bundesbank) et des spreads contre Bund dans le même format : Espagne 5 et 10 ans en quotidien (Banco de España), France, Italie et Espagne 10 ans en mensuel (rendements de convergence BCE). Ils écrivent aussi la courbe zone euro toutes notations de la BCE (Svensson, quotidienne depuis 2004, une moyenne de zone, pas une courbe pays) et ses spreads quotidiens contre la courbe AAA BCE, contre Bund et de l'Espagne contre elle. Pas de quotidien France (l'API Webstat exige une clé) ni Italie (aucune API publique), pas de 2 ni 30 ans, pas de point mort hors Allemagne faute d'OAT€i et de BTP€i. Sources, conditions et limites : `docs/assumptions.md`.

`python -m src.bund_rv fetch` puis `build` mesurent chaque titre fédéral coté (Bundesbank BBSSY, prix et rendement par ISIN) contre la courbe Svensson Bundesbank du jour : écart en bp, z-score sur 60 cotations, carry et roll 3 mois, plus les trades 2s10s, 5s30s et 2s5s10s sur taux zéro. `screen` affiche les titres les plus bon marché et les plus chers du dernier jour, `backtest` la règle |z| > 2 (sortie à z = 0 ou après 20 cotations), `backtest --costs` le même résultat par maturité, après un bid-offer bas et haut, `backtest --hedged` le gain couvert par les deux titres voisins sous le protocole H1 (`--track` : suivi en avant du 1-2 ans). Méthode et limites : `docs/assumptions.md`, section « Valeur relative Bund » ; registre des essais : `docs/specs-tried.md`.

`python -m src.bund_futures fetch` relève chez Eurex les paniers livrables, facteurs de conversion et settlements des futures Schatz, Bobl, Bund et Buxl (≈ 53 séances gardées par Eurex : chaque `fetch` ajoute à l'existant), plus les prix BBSSY et l'€STR, sans clé. `check` recalcule les facteurs de conversion et sort en code 1 si l'un s'écarte d'Eurex de 1e-6 ou plus, `basis` calcule base brute, carry, base nette, repo implicite et CTD (`data/processed/bund_futures_basis.parquet`). Prix non synchrones (BBSSY contre settlement de 17:15) : le niveau de base n'est pas exécutable. Sources, formules et limites : `docs/bund-futures.md`.

`python -m src.eurex_archive daily` archive chaque jour, en ajout seul et hors du dépôt (`~/Data/hsc-archive` ou `$HSC_ARCHIVE_DIR`), les réponses brutes d'Eurex (paniers, facteurs, settlements des futures allemands, OAT, BTP et Bono), de BBSSY et de l'€STR, avec le sha256 de chaque fichier dans un manifeste ; `check` recalcule les facteurs des huit contrats à 1e-6, `verify` recontrôle les sha256. Le test du hedger sur futures réels qui lira cette archive est pré-enregistré dans `docs/rfq-hedge-real-futures.md`.

`python -m src.auctions fetch` puis `build` écrivent les résultats d'adjudication allemands (Finanzagentur, depuis 1999) et espagnols (Tesoro, depuis 2014) en observations longues (`data/processed/auctions.parquet`, instantané `data/snapshots/auction_observations.csv`). `concession` mesure, après `bund_rv build`, la dégradation du titre adjugé contre la courbe avant l'adjudication et son redressement après (étude exploratoire, protocole fixé avant le run). Sources, conditions, heures de publication et résultats : `docs/auctions.md`.

`python -m src.rfq_hedge` couvre en futures Eurex un RFQ fictif sur chaque titre coté du panneau `bund_rv` et mesure le résidu à 1 jour en bp de DV01, contre trois baselines (B1 ratio de DV01, B2 régression, B3 durées partielles). `build` écrit les événements (`data/processed/rfq_hedge_events.parquet` ; il faut `breakeven fetch`, `bund_rv fetch` et `bund_rv build`), `price <isin> <date>` donne prix et rendement modèle, écart, z, carry/roll et DV01 d'un titre, `baselines` les RMS par pli de développement 2016-2022, `metric` celui de la méthode (`src/rfq_hedge_method.py`), `test` celui du test 2023-2026. Le test a été lu une seule fois : `test` ne sert qu'à reproduire ce chiffre, jamais à choisir une méthode. Les chiffres publiés se reproduisent au commit de clôture 53ceb39 (`git worktree add <dossier> 53ceb39`), avec les écarts que décrit la section « Reproduction » de `docs/rfq-hedge.md`. Fichiers figés : `src/rfq_hedge.py`, `tests/test_rfq_hedge.py`, `src/bund_rv.py`, `src/bund_futures.py`, `src/breakeven.py`. Boucle ouverte, une modification de l'un d'eux fait répondre `metric` et `test` « REJET : fichiers figés modifiés », et seul un nouveau commit `chore(rfq-hedge): freeze` permet de relancer ; boucle close (cas de `main`), ils avertissent et renvoient au commit de clôture. Les futures de développement sont synthétiques (CTD / facteur) : gain non démontré sur futures réels. Protocole, résultats et limites : `docs/rfq-hedge.md`.

## ML gelé (décision D7, 2026-12-11)

Aucun modèle n'a battu la marche aléatoire : le ML sort de la CI et de `scripts/reproduce.sh`. Le code et les tests restent, à la demande :

```bash
uv run pytest -m ml                                   # tests ML (exclus par défaut)
uv run python -m src.ml run && uv run python -m src.ml summary
uv run python -m src.ml_v2 run --target be_10y && uv run python -m src.ml_v2 summary
```

L'état d'avant le gel est marqué par le tag local `research-frozen`.

## Organisation

`src/` contient le code, `tests/` les tests (dont les tests anti look-ahead), `reports/` les résultats, `docs/` les hypothèses.
