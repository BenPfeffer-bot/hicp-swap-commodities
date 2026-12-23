# Synthèse stats v2 — le pass-through commodités → point mort est-il sous-estimé ?

> **À recalculer (2026-12-23).** Chiffres d'avant la correction de la courbe nominale Bundesbank, un taux annuel lu comme continu : point mort trop haut de z − ln(1+z), soit, en médiane annuelle, moins de 0,3 bp de 2015 à 2021 et 2,4 à 5 bp depuis 2023. Les données de marché, macro et FRED nécessaires manquaient pour les refaire. Le Δ de cette erreur est petit (10y : σ 0,08 bp par jour, 0,18 par semaine, contre 3,2 et 7,0 pour le point mort), mais l'effet sur ces résultats n'a pas été mesuré. Détail : `docs/assumptions.md`, « Point mort (breakeven) ». Vaut aussi pour les figures et les fichiers JSON de ce dossier.

Panel TARGET 2015-01-02 → 2026-11-27 ; cible point mort ZC DE 10y `be_10y` (Svensson, v1) et `be_ns_10y` (courbe réelle Nelson-Siegel ajustée, L8), 5y en annexe. Coefficients en bp de point mort pour +1 % de Brent, t HAC. Régression « jointe » = Brent, TTF, blé, cuivre, or, EURUSD (depuis 2017-10-23), comme en v1. Contrôles = Δ point mort US décalé d'1 jour, Δ nominal ZC DE, ΔVIX décalé d'1 jour (VSTOXX : pas de source gratuite claire).

## Pass-through Brent selon la spécification (10y)

| spécification | 10y jour | 10y hebdo | ns_10y jour | ns_10y hebdo |
|---|---|---|---|---|
| v1 : jointe, contemporaine | 0,09 (2,2)** | 0,38 (5,6)*** | 0,09 (2,3)** | 0,35 (5,2)*** |
| Dimson Σ t, t−1 | 0,30 (4,5)*** | 0,39 (4,8)*** | 0,29 (4,7)*** | 0,36 (4,7)*** |
| jointe + contrôles | 0,06 (1,5) | 0,21 (4,2)*** | 0,06 (1,6) | 0,18 (3,7)*** |
| Dimson + contrôles | 0,17 (3,2)*** | 0,19 (2,9)*** | 0,17 (3,3)*** | 0,16 (2,5)** |
| Dimson + contrôles, Brent winsorisé | 0,28 (5,4)*** | 0,20 (2,8)*** | 0,27 (5,3)*** | 0,17 (2,4)** |
| Δ 2 jours | 0,20 (3,5)*** |  | 0,20 (3,7)*** |  |
| Brent seul 2015+ | 0,13 (3,1)*** | 0,41 (7,2)*** | 0,12 (3,1)*** | 0,38 (6,7)*** |
| Brent + contrôles 2015+ | 0,09 (2,3)** | 0,22 (4,7)*** | 0,08 (2,3)** | 0,20 (4,4)*** |

## Réponses

**(1) Dimson et contrôles.** En journalier, le coefficient contemporain v1 (0,09 (t 2,2)) passe à 0,30 (t 4,5) avec Dimson (Σ t, t−1) et 0,20 (t 3,5) en Δ sur 2 jours : une partie du choc Brent du jour t n'entre dans le point mort que le lendemain (clôtures non synchrones). Avec les contrôles : 0,06 (t 1,5) (contemporain), 0,17 (t 3,2) (Dimson), 0,28 (t 5,4) en Dimson avec le Brent winsorisé 1/99 % (le 2020-04-21, Dated Brent −64 %, pèse lourd). En hebdo, v1 0,38 (t 5,6), Dimson 0,39 (t 4,8), contrôles 0,21 (t 4,2), Dimson + contrôles 0,19 (t 2,9). Les contrôles absorbent une partie du coefficient : le point mort US décalé (0,46 bp par bp, t 6,9) et le nominal DE (0,15 bp par bp, t 3,1) portent probablement un facteur commun « reflation » que le Brent captait en partie. L'écart journalier/hebdo de la v1 vient donc surtout des horaires de clôture ; l'hebdo, déjà robuste aux horaires, ne change que par les contrôles.

**(2) 2021-2023.** Pas de régime 2021-2023 robuste. Hebdo, jointe + contrôles : 0,18 / 0,14 / 0,25 bp (avant 2021, 2021-2023, 2024 et après ; t 2,8 / 1,1 / 4,2), Chow Brent p 0,583 ; hebdo v1 sans contrôles : 0,28 / 0,40 / 0,47 (Chow Brent p 0,350). Journalier Dimson + contrôles : 0,12 / 0,46 / 0,20 (t 2,5 / 3,8 / 4,8, Chow Brent p 0,015 ; 0,134 avec le Brent winsorisé). Le pic journalier tient en partie à la semaine du 2022-03-07 (0,37 sans elle, voir `regimes_v2.md`). Le journalier montre un pic en 2021-2023, l'hebdo non : le pic journalier ne survit pas au recoupement ; en hebdo Dimson + contrôles, le β 2021-2023 tombe même à -0,01 (t -0,0), non significatif ; les seuls β Brent négatifs de toutes les tables sont ceux-là (hebdo Dimson + contrôles 2021-2023, toutes cibles, de −0,05 à 0). Les Chow « tous coefficients » rejettent (hebdo p < 0,001) à cause des contrôles (le poids du point mort US varie), pas du Brent. Asymétrie hausses/baisses : 0,22 / 0,19 en hebdo (p égalité 0,776), 0,03 / 0,08 en journalier (p 0,499) : pas d'asymétrie détectable. Coefficient glissant 2 ans : `rolling_passthrough_v2.png`.

**(3) États-Unis.** À maturité et horaire comparables, le résultat US ne diffère pas vraiment. Hebdo (Brent seul) : ΔT10YIE 0,43 (t 5,8) contre 0,41 (t 7,2) pour le 10y DE ; ΔT5YIE 0,64 (t 6,4) (WTI 0,61 (t 6,9)) contre 0,60 (t 6,8) pour le 5y DE (depuis 2018-04). En journalier, l'US est net dès le contemporain (T5YIE 0,44 (t 5,5), T10YIE 0,31 (t 5,5)), parce que le pétrole et les points morts US clôturent à New York ; le 10y DE contemporain ne fait que 0,13 (t 3,1), mais 0,38 (t 5,6) en Dimson, au niveau de l'US. R² hebdo : US 10y 0,15, DE 10y 0,13. Le pass-through euro n'est donc pas plus faible par nature : la v1 le sous-estimait en journalier à cause des horaires, et il est plus fort en 5y qu'en 10y des deux côtés de l'Atlantique.

**(4) `be_ns`.** Sur `be_ns_10y` : v1 hebdo 0,35 (t 5,2) (contre 0,38 (t 5,6)), jointe + contrôles 0,18 (t 3,7) (contre 0,21 (t 4,2)), Dimson + contrôles journalier 0,17 (t 3,3) (contre 0,17 (t 3,2)) ; sous-périodes hebdo 0,17 / 0,14 / 0,20. Les conclusions ne changent pas : même ordre de grandeur, mêmes signes, même absence de régime 2021-2023 plus fort.

**(5) Event study.** Composante énergie du flash EA : β 0,15 bp par σ (p 0,755, n 140), MDE 1,36 bp par σ en [−1,+1], 1,33 avec le Brent de la fenêtre en contrôle, 1,25 en hebdo. Seuls 31 événement(s) (21,7 %) utilisent la vraie valeur flash (`vintage=flash`) : la surprise reste mesurée sur la valeur finale, avec erreur. Sur 17 indicateurs, MDE 0,58-1,93 bp par σ ; significatifs à 5 % : 0 bruts / 0 après Holm en [−1,+1], 0 / 0 avec contrôle Brent, 1 / 0 en hebdo. Aucune publication ne déplace le point mort 10y d'un montant détectable : un effet d'1 bp par σ est à la limite de ce que l'échantillon peut voir.

## Limites

- Point mort Bund€i reconstruit (pas un swap HICPxT) ; 10y interpolé entre le 2033 et le 2046 depuis 2023-04 (Δ journaliers bruités).
- Points morts US = Treasury − TIPS (FRED), sans correction de saisonnalité ni de prime de liquidité ; comparaison US/euro sur des maturités et des marchés de profondeur très différente.
- Les contrôles (point mort US, nominal DE) sont eux-mêmes en partie des canaux du choc pétrolier : le coefficient « avec contrôles » est un effet partiel, une borne basse du pass-through total.
- Surprises = réel − AR(p), sans consensus ; flashs mesurés sur la valeur finale sauf 31 cas.

Détails : `passthrough_v2.md`, `us_v2.md`, `regimes_v2.md`, `events_v2.md`, figures `rolling_passthrough_v2.png`, `events_v2.png`, chiffres dans `results_v2.json`.
