# 0001 — Écran valeur relative Bund€i dans un module à part (`src/linker_rv.py`)

Date : 2026-12-14. Statut : proposé (accepté au merge de Ben).

## Contexte
`bund_rv` (valeur relative des Bunds nominaux) a quitté ce repo pour `egb-desk` le 2026-12-14. Ben veut le même écran pour les Bund€i : quel linker est cher ou bon marché contre le nominal. Le point mort par titre existe déjà : `breakeven.bond_level` (`b_sa`, point mort plat contre la courbe nominale Svensson Bundesbank, corrigé de la saisonnalité), écrit dans `data/work/breakeven/bond_level.parquet`.

## Deux formes envisagées
1. Une commande `screen` de plus dans `src/breakeven.py` (1 338 lignes, déjà probe/fetch/build/diagnose/diagnose-ns).
2. Un module `src/linker_rv.py` qui lit `bond_level.parquet` et ne dépend que de `breakeven.BONDS`, `REPORT_DIR`.

## Décision
Forme 2. `breakeven` garde une seule responsabilité (construire le point mort) ; l'écran est un consommateur en aval, comme l'était `bund_rv`, et se teste sans données sur des points morts synthétiques. Interface publique ajoutée : `rv(bl) -> DataFrame` (date, isin, maturity, years, b_sa, resid_bp, basket, z), `zscore`, `W`, `Z_IN`, `BOND_LEVEL`, CLI `python -m src.linker_rv screen`. Rien ne change dans `breakeven`.

Protocole repris de `bund_rv` (`c578dde`) : écart à une courbe ajustée le jour même, W = 60, |z| > 2, z sur observations valides, rien après t. La courbe est ici une droite de `b_sa` en maturité résiduelle (moindres carrés sur les titres vivants du jour) : elle retire niveau et pente du point mort, que le z ne neutralisait pas avec un simple écart à la moyenne (relecture : corrélation −0,45 entre résidu du 2033 et pente du jour depuis 2025-04-15). Écarts dus au petit nombre de titres (3 à 5 vivants) : pas de décalage par la médiane du jour (`bund_rv` en prenait un), au moins 3 titres, jour à NaN si un titre vivant manque, z remis à zéro à chaque changement de panier. Avec 3 titres (depuis 2025-04-15) le résidu a 1 degré de liberté : c'est un papillon pondéré par la maturité, et les trois z ont la même valeur absolue. |z| > 2 est un classement, pas un test à 5 % (résidu très autocorrélé). Détail : `docs/assumptions.md`, « Valeur relative Bund€i ».

## Conséquences
- `bond_level.parquet` devient une interface entre deux modules : renommer `b_sa` ou déplacer le fichier casse l'écran (le test `test_real_panel` le voit quand les données sont là).
- Pas de backtest, de coûts ni de snapshot : à ajouter seulement si l'écran sert.
