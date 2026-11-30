# hicp-swap-commodities

Comment l'inflation implicite euro réagit aux commodités et aux publications macro, puis tentative de prévision par machine learning.

La cible visée est le swap HICPxT zéro-coupon 1y. Sans données sous licence, le projet reconstruit un **point mort d'inflation allemand 10y** (5y en exploratoire) à partir de sources publiques : Bund€i de la Bundesbank contre la courbe nominale Svensson. Le pipeline accepte une autre cible via `--target`, par exemple un export CSV de swap déposé dans `data/raw/swap/`.

## Résultats (données jusqu'au 2026-11-27)

- **Brent** : +1 % ≈ +0,38 bp de point mort 10y en hebdo (t HAC 6,1). Les deux séries sont cointégrées. Le TTF n'ajoute rien une fois le Brent contrôlé.
- **Publications macro** (17 indicateurs, surprise = écart à un AR) : aucun effet mesurable sur le 10y.
- **Prévision** (ridge, lasso, LightGBM ; walk-forward ; hold-out 2024-11 → 2026-11) : aucun modèle ne bat la marche aléatoire une fois les séries de marché décalées sur l'horaire de la Bundesbank.

Détails : `reports/stats/summary.md`, `reports/ml/summary.md`, hypothèses dans `docs/assumptions.md`.

## Reproduire

```bash
uv sync
cp .env.example .env              # puis renseigner FRED_API_KEY (clé gratuite sur fred.stlouisfed.org)
uv run python -m src.data_market fetch
uv run python -m src.data_macro fetch && uv run python -m src.data_macro calendar && uv run python -m src.surprise build
uv run python -m src.breakeven fetch && uv run python -m src.breakeven build
uv run python -m src.panel build
uv run python -m src.stats
uv run python -m src.ml run && uv run python -m src.ml summary
uv run pytest -q
```

Les données brutes et traitées (`data/`) ne sont pas versionnées : elles se retéléchargent depuis FRED, la BCE, Eurostat, la Bundesbank et Yahoo Finance, chacun sous ses propres conditions d'utilisation.

## Organisation

`src/` contient le code, `tests/` les tests (dont les tests anti look-ahead), `reports/` les résultats, `docs/` les hypothèses. Le dossier `.team/` garde la méthode du projet : spec, briefs des agents, incidents et cas d'évaluation.
