# Synthèse stats v2 — le pass-through commodités → point mort est-il sous-estimé ?

> Recalculé le 2026-12-23 sur les mêmes données sources, arrêtées au 2026-11-27 (échantillon effectif réduit pour certaines estimations Nelson-Siegel), après la correction de la courbe nominale Bundesbank. L'écart avec les chiffres publiés auparavant mélange cette correction et des changements de code antérieurs, dont l'effet n'a pas été isolé commit par commit. Tous les résultats sont in-sample. Détail : `docs/assumptions.md`, « Point mort (breakeven) ».

Panel TARGET 2015-01-02 → 2026-11-27 ; cible point mort ZC DE 10y `be_10y` (Svensson, v1) et `be_ns_10y` (courbe réelle Nelson-Siegel ajustée, L8), 5y en annexe. Coefficients en bp de point mort pour +1 % de Brent, t HAC. Régression « jointe » = Brent, TTF, blé, cuivre, or, EURUSD (depuis 2017-10-23), comme en v1. Contrôles = Δ point mort US décalé d'1 jour, Δ nominal ZC DE, ΔVIX décalé d'1 jour (VSTOXX : pas de source gratuite claire).

## Pass-through Brent selon la spécification (10y)

| spécification | 10y jour | 10y hebdo | ns_10y jour | ns_10y hebdo |
|---|---|---|---|---|
| v1 : jointe, contemporaine | 0,09 (2,2)** | 0,37 (5,5)*** | 0,09 (2,4)** | 0,34 (5,2)*** |
| Dimson Σ t, t−1 | 0,30 (4,6)*** | 0,38 (4,8)*** | 0,29 (4,8)*** | 0,36 (4,7)*** |
| jointe + contrôles | 0,06 (1,5) | 0,21 (4,2)*** | 0,06 (1,7)* | 0,18 (3,7)*** |
| Dimson + contrôles | 0,17 (3,2)*** | 0,18 (2,9)*** | 0,17 (3,4)*** | 0,17 (2,6)*** |
| Dimson + contrôles, Brent winsorisé | 0,28 (5,5)*** | 0,20 (2,8)*** | 0,27 (5,4)*** | 0,18 (2,5)** |
| Δ 2 jours | 0,20 (3,5)*** |  | 0,20 (3,7)*** |  |
| Brent seul 2015+ | 0,13 (3,1)*** | 0,40 (7,2)*** | 0,11 (3,1)*** | 0,37 (6,6)*** |
| Brent + contrôles 2015+ | 0,09 (2,3)** | 0,22 (4,7)*** | 0,08 (2,3)** | 0,20 (4,2)*** |

## Réponses

**(1) Dimson et contrôles.** En journalier, le coefficient contemporain v1 (0,09 (t 2,2)) passe à 0,30 (t 4,6) avec Dimson (Σ t, t−1) et 0,20 (t 3,5) en Δ sur 2 jours. Les clôtures non synchrones sont une explication possible, non testée. Avec les contrôles : 0,06 (t 1,5) (contemporain), 0,17 (t 3,2) (Dimson), 0,28 (t 5,5) en Dimson avec le Brent winsorisé 1/99 % (le 2020-04-21, Dated Brent −64 %, pèse lourd). En hebdo, v1 0,37 (t 5,5), Dimson 0,38 (t 4,8), contrôles 0,21 (t 4,2), Dimson + contrôles 0,18 (t 2,9). Le coefficient Brent est plus bas avec les contrôles, dont le point mort US décalé (0,46 bp par bp, t 6,8) et le nominal DE (0,13 bp par bp, t 2,8) ; un facteur commun « reflation » est une explication possible, non testée. Les horaires de clôture en sont une aussi pour l'écart journalier/hebdo de la v1.

**(2) 2021-2023.** Pas de régime 2021-2023 robuste. Hebdo, jointe + contrôles : 0,18 / 0,14 / 0,26 bp (avant 2021, 2021-2023, 2024 et après ; t 2,8 / 1,1 / 4,3), Chow Brent p 0,575 ; hebdo v1 sans contrôles : 0,28 / 0,39 / 0,46 (Chow Brent p 0,387). Journalier Dimson + contrôles : 0,12 / 0,46 / 0,20 (t 2,5 / 3,9 / 4,8, Chow Brent p 0,013 ; 0,123 avec le Brent winsorisé). Le pic journalier tient en partie à la semaine du 2022-03-07 (0,37 sans elle, voir `regimes_v2.md`). Le journalier montre un pic en 2021-2023, l'hebdo non : le pic journalier ne survit pas au recoupement ; en hebdo Dimson + contrôles, le β 2021-2023 tombe même à -0,01 (t -0,0), non significatif ; les seuls β Brent négatifs de toutes les tables sont ceux-là (hebdo Dimson + contrôles 2021-2023, toutes cibles, de −0,05 à 0). Les Chow « tous coefficients » rejettent (hebdo p < 0,001) ; ce test global ne dit pas quel coefficient change. Asymétrie hausses/baisses : 0,22 / 0,19 en hebdo (p égalité 0,751), 0,03 / 0,08 en journalier (p 0,512) : pas d'asymétrie détectable. Coefficient glissant 2 ans : `rolling_passthrough_v2.png`.

**(3) États-Unis.** Ordres de grandeur proches dans des régressions séparées ; l'équivalence n'est pas testée. Hebdo (Brent seul) : ΔT10YIE 0,43 (t 5,8) contre 0,40 (t 7,2) pour le 10y DE ; ΔT5YIE 0,64 (t 6,4) (WTI 0,61 (t 6,9)) contre 0,59 (t 6,8) pour le 5y DE (depuis 2018-04). En journalier contemporain : T5YIE 0,44 (t 5,5), T10YIE 0,31 (t 5,5), 10y DE 0,13 (t 3,1) ; en Dimson, 10y DE 0,38 (t 5,6). Les horaires de clôture sont une explication possible de cet écart, non testée. R² hebdo : US 10y 0,15, DE 10y 0,13. Le coefficient hebdo estimé est plus élevé en 5y qu'en 10y aux États-Unis comme en Allemagne, sans test de la différence.

**(4) `be_ns`.** Sur `be_ns_10y` : v1 hebdo 0,34 (t 5,2) (contre 0,37 (t 5,5)), jointe + contrôles 0,18 (t 3,7) (contre 0,21 (t 4,2)), Dimson + contrôles journalier 0,17 (t 3,4) (contre 0,17 (t 3,2)) ; sous-périodes hebdo 0,17 / 0,15 / 0,20. Les conclusions ne changent pas : même ordre de grandeur, mêmes signes, même absence de régime 2021-2023 plus fort.

**(5) Event study.** Composante énergie du flash EA : β 0,16 bp par σ (p 0,736, n 140), MDE 1,35 bp par σ en [−1,+1], 1,32 avec le Brent de la fenêtre en contrôle, 1,23 en hebdo. Pour l'énergie, 31 événement(s) (21,7 %) utilisent la vraie valeur flash (`vintage=flash`) ; les autres, la valeur finale, avec erreur. Sur 17 indicateurs, MDE 0,58-1,90 bp par σ en [−1,+1] ; significatifs à 5 % : 1 brut / 0 après Holm en [−1,+1] (0 / 0 avant le recalcul : `hicp_fr_flash` passe de p 0,0579 à 0,04998 ; la surprise y est calculée sur la valeur finale, à la date estimée du flash), 0 / 0 avec contrôle Brent, 1 / 0 en hebdo. Aucun effet significatif à 5 % après Holm ; le minimum détectable (puissance 80 %) dépend de l'indicateur, voir `events_v2.md`.

## Limites

- Point mort Bund€i reconstruit (pas un swap HICPxT) ; 10y interpolé entre le 2033 et le 2046 depuis 2023-04 (Δ journaliers bruités).
- Points morts US = Treasury − TIPS (FRED), sans correction de saisonnalité ni de prime de liquidité ; comparaison US/euro sur des maturités et des marchés de profondeur très différente.
- Le coefficient « avec contrôles » est conditionnel au point mort US et au nominal DE, qui peuvent eux-mêmes réagir au choc pétrolier (canal possible, non testé).
- Surprises = réel − AR(p), sans consensus. Vraies valeurs flash dans le panel, zone euro : indice global 113, sous-jacent 31, énergie 31 ; les autres flashs, dont tous les nationaux, sont mesurés sur la valeur finale.

Détails : `passthrough_v2.md`, `us_v2.md`, `regimes_v2.md`, `events_v2.md`, figures `rolling_passthrough_v2.png`, `events_v2.png`, chiffres dans `results_v2.json`.
