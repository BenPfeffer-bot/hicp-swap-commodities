# 0006 — Premières publications dans le lag de règlement

Date du 2026-12-25. Statut proposé.

## Contexte

Quand le règlement tombe après le premier jour du mois suivant, son indice de référence dépend de L+1. Avancer L modifierait la durée du lag et la fenêtre saisonnière. Lire L+1 dans la série révisée ne permettrait pas de dater sa disponibilité.

## Décision

L reste le mois de transaction moins deux mois. Pour ce seul cas, `bond_level` fournit à `adjust` les premières publications datées dans leur base d'origine. En leur absence, l'appel direct à `adjust` garde un lag manquant. Les règles propres à la fiche du matin restent inchangées.

Le booléen `lag_first_release` suit les valeurs récupérées dans les parquets par titre et par maturité. Le panel le décline par maturité. Les anciens parquets restent lisibles sans cette colonne.

## Conséquences

`diagnose-lag` compare les deux saisonnalités sur cinq années complètes avec les mêmes prix, paires et indices de référence. Le contrôle reste distinct des séries enregistrées. Les conditions de publication et le seuil d'exclusion des tests prédictifs figurent dans [les hypothèses](../assumptions.md#point-mort-breakeven).
