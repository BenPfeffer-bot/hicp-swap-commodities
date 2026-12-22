# 0003 — Fixings HICPxT sans date de publication : étiquetés dans la courbe ZC, pas retirés

Date : 2026-12-23. Statut : proposé (accepté au merge de Ben).

## Contexte
La copie des fixings (`vendor/iice/HICPXT_EA.csv`) donne `published_on` depuis 2016-01. Avant, la date de première publication est inconnue : rien ne prouve qu'une valeur était parue le jour où un calcul historique l'utilise.

## Deux formes envisagées
1. Retirer les mois sans date. La courbe ne commencerait qu'en 2017-03 au lieu de 2014-04, et la saisonnalité sur 10 ans n'aurait sa fenêtre complète qu'en 2026-03.
2. Garder tout l'historique, étiqueter ce qui dépend d'un mois sans date, et mesurer l'effet par un contrôle à part.

## Décision
Forme 2 : rien n'est filtré avant 2016.

- Les trois CSV `hicpxt_zc_synth_*` ont une colonne `fixings_publication`. « date de publication inconnue » : changer un fixing sans date changerait la valeur.
- Cellule vide : aucun fixing sans date de cette copie n'entre dans la valeur. Elle ne dit rien de `b_sa`, dont la saisonnalité vient de la série Eurostat courante, révisée et sans dates.
- `python -m src.zc_curve strict` refait la courbe avec les seuls fixings datés et affiche l'écart en bp. Il n'écrit rien. Ses indices sont en rapport à I_B : leur niveau en base 2025 dépendrait de la moyenne 2025, connue en 2026.

## Conséquences
- Un lecteur qui vérifie la liste exacte des colonnes de ces CSV doit accepter la nouvelle ; `breakeven_observations.csv` ne l'a pas.
- Dater les mois d'avant 2016 dans la source, puis recopier le fichier, retire les étiquettes sans changer le code.
