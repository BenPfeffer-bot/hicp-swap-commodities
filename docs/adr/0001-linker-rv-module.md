# 0001 — Écran valeur relative Bund€i dans un module à part (`src/linker_rv.py`)

Date : 2026-12-14. Statut : accepté.

## Contexte
`bund_rv` (valeur relative des Bunds nominaux) a quitté ce repo pour `egb-desk` le 2026-12-14. Ben veut le même écran pour les Bund€i : quel linker est cher ou bon marché contre le nominal. Le point mort par titre existe déjà : `breakeven.bond_level` (`b_sa`, point mort plat contre la courbe nominale Svensson Bundesbank, corrigé de la saisonnalité), écrit dans `data/work/breakeven/bond_level.parquet`.

## Deux formes envisagées
1. Une commande `screen` de plus dans `src/breakeven.py` (1 338 lignes, déjà probe/fetch/build/diagnose/diagnose-ns).
2. Un module `src/linker_rv.py` qui lit `bond_level.parquet` et ne dépend que de `breakeven.BONDS`, `REPORT_DIR`.

## Décision
Forme 2. `breakeven` garde une seule responsabilité (construire le point mort) ; l'écran est un consommateur en aval, comme l'était `bund_rv`, et se teste sans données sur des points morts synthétiques. Interface publique ajoutée : `rv(bl) -> DataFrame` (date, isin, maturity, years, b_sa, resid_bp, basket, z), `zscore`, `W`, `Z_IN`, `BOND_LEVEL`, CLI `python -m src.linker_rv screen`. Rien ne change dans `breakeven`.

Protocole repris de `bund_rv` (`c578dde`) : W = 60, |z| > 2, z sur observations valides, rien après t. Trois écarts dus au petit nombre de titres (3 à 5 vivants) : moyenne et non médiane du jour, jour à NaN si un titre vivant manque, z remis à zéro à chaque changement de panier. Détail : `docs/assumptions.md`, « Valeur relative Bund€i ».

## Conséquences
- `bond_level.parquet` devient une interface entre deux modules : renommer `b_sa` ou déplacer le fichier casse l'écran (le test `test_real_panel` le voit quand les données sont là).
- Pas de backtest, de coûts ni de snapshot : à ajouter seulement si l'écran sert.
