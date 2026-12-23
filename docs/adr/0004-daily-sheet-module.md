# 0004 — Fiche inflation du matin dans un module à part (`src/daily_sheet.py`)

Date : 2026-12-23. Statut : proposé (accepté au merge de Ben).

## Contexte
Points morts, signal, saisonnalité et calendrier existent, chacun avec sa commande, et lisent la dernière donnée en cache sans dire son âge. Il faut une seule table par matin, à une date de référence, où chaque ligne porte sa date et sa source.

## Deux formes envisagées
1. Lire `bond_level.parquet` et `breakeven.parquet`, comme `linker_rv`. Rapide, mais leur saisonnalité vient de la série Eurostat courante : une révision parue après la date de référence y entrerait.
2. Recalculer depuis les fichiers bruts, tronqués à ce qui était paru à la date de référence, avec les fixings datés de `vendor/iice`.

## Décision
Forme 2, dans un module en aval qui appelle `breakeven`, `linker_rv` et `zc_curve`. Interface : `sheet(asof, raw) -> DataFrame`, `carry(...)`, `python -m src.daily_sheet [--asof ...] [--refresh]`. Le libellé du signal sort de `linker_rv.cmd_screen` dans `linker_rv.signal`, sans changer l'écran.

Taux de financement : le dépôt ne récupérait aucun taux court (la courbe Bund à un mois n'est pas un taux de financement). La fiche ajoute l'€STR de la BCE, dans son propre cache.

## Conséquences
- Environ une minute de calcul : λ de `be_ns` se recalcule sur tout l'historique.
- Les points morts peuvent s'écarter légèrement de `linker_rv screen`, qui lit la série révisée (moins de 0,1 bp le 2026-12-22).
- La fiche dépend de la mise à jour de `vendor/iice` : tant que le dernier fixing n'y est pas, le portage est vide et le dit.
