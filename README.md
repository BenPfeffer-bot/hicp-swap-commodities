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
uv run python -m src.data_market fetch
uv run python -m src.data_macro fetch && uv run python -m src.data_macro calendar && uv run python -m src.surprise build
uv run python -m src.breakeven fetch && uv run python -m src.breakeven build
uv run python -m src.flash_vintages fetch && uv run python -m src.flash_vintages build && uv run python -m src.surprise build
uv run python -m src.data_controls fetch
uv run python -m src.panel build
uv run python -m src.stats && uv run python -m src.stats_v2 && uv run python -m src.stats_v2 summary
uv run python -m src.ml run && uv run python -m src.ml summary
uv run python -m src.ml_v2 run --target be_10y && uv run python -m src.ml_v2 summary
uv run pytest -q
```

Les données brutes et traitées (`data/`) ne sont pas versionnées : elles se retéléchargent depuis FRED, la BCE, Eurostat, la Bundesbank et Yahoo Finance, chacun sous ses propres conditions d'utilisation.

## Organisation

`src/` contient le code, `tests/` les tests (dont les tests anti look-ahead), `reports/` les résultats, `docs/` les hypothèses. Le dossier `.team/` garde la méthode du projet : spec, briefs des agents, incidents et cas d'évaluation.
