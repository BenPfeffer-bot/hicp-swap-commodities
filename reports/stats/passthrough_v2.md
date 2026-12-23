# Pass-through v2 : Dimson, Δ sur 2 jours, contrôles

> **À recalculer (2026-12-23).** Chiffres d'avant la correction de la courbe nominale Bundesbank, un taux annuel lu comme continu : point mort trop haut de z − ln(1+z), soit, en médiane annuelle, moins de 0,3 bp de 2015 à 2021 et 2,4 à 5 bp depuis 2023. Les données de marché, macro et FRED nécessaires manquaient pour les refaire. Le Δ de cette erreur est petit (10y : σ 0,08 bp par jour, 0,18 par semaine, contre 3,2 et 7,0 pour le point mort), mais l'effet sur ces résultats n'a pas été mesuré. Détail : `docs/assumptions.md`, « Point mort (breakeven) ».

Δbe (bp) ~ rendements log (%) ; cellule = coefficient Brent (t HAC) ; pour Dimson, somme t + t−1 (t du test de la somme). Contrôles : Δ point mort US de même maturité décalé d'1 jour ouvré (`dus`, bp), Δ taux nominal ZC DE de même maturité (`dnom`, bp), ΔVIX décalé d'1 jour (points) ; Δlog EURUSD (fixing BCE) fait déjà partie des 6 séries de la régression jointe. Journalier : NW 5 lags ; hebdo W-FRI : NW 4 lags. Toutes les spécifications sont rapportées, sans sélection.

## be_10y (Svensson) — jour

| spécification | n | début | Brent | R² | US BE l1 | nominal DE | EURUSD | VIX l1 | Brent t / t−1 |
|---|---|---|---|---|---|---|---|---|---|
| v1 : jointe 6 séries, contemporaine | 2276 | 2017-10-24 | 0,09 (2,2)** | 0,033 |  |  | -0,39 (-2,2)** |  |  |
| Brent seul (depuis 2015) | 2980 | 2015-01-05 | 0,13 (3,1)*** | 0,016 |  |  |  |  |  |
| Brent + contrôles (depuis 2015) | 2980 | 2015-01-05 | 0,09 (2,3)** | 0,212 | 0,29 (9,3)*** | 0,22 (10,6)*** | -0,40 (-2,3)** | 0,02 (0,5) |  |
| Dimson : jointe, t et t−1 (Σ Brent) | 2275 | 2017-10-25 | 0,30 (4,5)*** | 0,097 |  |  | -0,41 (-2,2)** |  | 0,09 / 0,21 |
| jointe + contrôles | 2276 | 2017-10-24 | 0,06 (1,5) | 0,254 | 0,29 (8,3)*** | 0,23 (9,9)*** | -0,23 (-1,4) | 0,04 (1,1) |  |
| Dimson + contrôles (Σ Brent) | 2275 | 2017-10-25 | 0,17 (3,2)*** | 0,277 | 0,24 (6,9)*** | 0,23 (10,2)*** | -0,29 (-1,8)* | 0,06 (1,5) | 0,06 / 0,11 |
| Dimson + contrôles, Brent winsorisé 1/99 % | 2275 | 2017-10-25 | 0,28 (5,4)*** | 0,282 | 0,24 (7,0)*** | 0,23 (9,9)*** | -0,31 (-1,9)* | 0,06 (1,5) | 0,11 / 0,17 |
| Δ sur 2 jours, jointe | 2249 | 2017-10-25 | 0,20 (3,5)*** | 0,070 |  |  | -0,00 (-0,0) |  |  |
| Δ sur 2 jours, jointe + contrôles | 2249 | 2017-10-25 | 0,09 (1,8)* | 0,311 | 0,37 (9,5)*** | 0,19 (6,8)*** | 0,08 (0,4) | 0,02 (0,3) |  |

## be_10y (Svensson) — hebdo

| spécification | n | début | Brent | R² | US BE l1 | nominal DE | EURUSD | VIX l1 | Brent t / t−1 |
|---|---|---|---|---|---|---|---|---|---|
| v1 : jointe 6 séries, contemporaine | 474 | 2017-11-03 | 0,38 (5,6)*** | 0,172 |  |  | 0,07 (0,2) |  |  |
| Brent seul (depuis 2015) | 621 | 2015-01-09 | 0,41 (7,2)*** | 0,127 |  |  |  |  |  |
| Brent + contrôles (depuis 2015) | 621 | 2015-01-09 | 0,22 (4,7)*** | 0,393 | 0,44 (7,8)*** | 0,15 (3,8)*** | -0,47 (-1,5) | -0,04 (-0,5) |  |
| Dimson : jointe, t et t−1 (Σ Brent) | 473 | 2017-11-10 | 0,39 (4,8)*** | 0,194 |  |  | 0,08 (0,2) |  | 0,37 / 0,02 |
| jointe + contrôles | 474 | 2017-11-03 | 0,21 (4,2)*** | 0,458 | 0,46 (6,9)*** | 0,15 (3,1)*** | -0,11 (-0,3) | 0,04 (0,7) |  |
| Dimson + contrôles (Σ Brent) | 473 | 2017-11-10 | 0,19 (2,9)*** | 0,464 | 0,45 (6,8)*** | 0,15 (3,1)*** | -0,09 (-0,3) | 0,03 (0,5) | 0,21 / -0,03 |
| Dimson + contrôles, Brent winsorisé 1/99 % | 473 | 2017-11-10 | 0,20 (2,8)*** | 0,466 | 0,45 (7,1)*** | 0,14 (3,0)*** | -0,09 (-0,3) | 0,03 (0,4) | 0,24 / -0,04 |

## be_ns_10y (NS réel) — jour

| spécification | n | début | Brent | R² | US BE l1 | nominal DE | EURUSD | VIX l1 | Brent t / t−1 |
|---|---|---|---|---|---|---|---|---|---|
| v1 : jointe 6 séries, contemporaine | 2276 | 2017-10-24 | 0,09 (2,3)** | 0,033 |  |  | -0,43 (-2,4)** |  |  |
| Brent seul (depuis 2015) | 2935 | 2015-03-11 | 0,12 (3,1)*** | 0,015 |  |  |  |  |  |
| Brent + contrôles (depuis 2015) | 2935 | 2015-03-11 | 0,08 (2,3)** | 0,227 | 0,27 (8,8)*** | 0,23 (11,3)*** | -0,32 (-2,4)** | 0,04 (1,2) |  |
| Dimson : jointe, t et t−1 (Σ Brent) | 2275 | 2017-10-25 | 0,29 (4,7)*** | 0,095 |  |  | -0,44 (-2,4)** |  | 0,09 / 0,20 |
| jointe + contrôles | 2276 | 2017-10-24 | 0,06 (1,6) | 0,265 | 0,28 (8,0)*** | 0,24 (10,2)*** | -0,26 (-1,7)* | 0,05 (1,4) |  |
| Dimson + contrôles (Σ Brent) | 2275 | 2017-10-25 | 0,17 (3,3)*** | 0,286 | 0,23 (6,6)*** | 0,24 (10,5)*** | -0,32 (-2,0)** | 0,07 (1,9)* | 0,06 / 0,11 |
| Dimson + contrôles, Brent winsorisé 1/99 % | 2275 | 2017-10-25 | 0,27 (5,3)*** | 0,290 | 0,23 (6,7)*** | 0,23 (10,2)*** | -0,34 (-2,1)** | 0,07 (1,8)* | 0,10 / 0,17 |
| Δ sur 2 jours, jointe | 2249 | 2017-10-25 | 0,20 (3,7)*** | 0,068 |  |  | -0,07 (-0,3) |  |  |
| Δ sur 2 jours, jointe + contrôles | 2249 | 2017-10-25 | 0,09 (1,9)* | 0,313 | 0,36 (8,9)*** | 0,20 (6,9)*** | 0,02 (0,1) | 0,03 (0,7) |  |

## be_ns_10y (NS réel) — hebdo

| spécification | n | début | Brent | R² | US BE l1 | nominal DE | EURUSD | VIX l1 | Brent t / t−1 |
|---|---|---|---|---|---|---|---|---|---|
| v1 : jointe 6 séries, contemporaine | 474 | 2017-11-03 | 0,35 (5,2)*** | 0,155 |  |  | -0,02 (-0,0) |  |  |
| Brent seul (depuis 2015) | 611 | 2015-03-20 | 0,38 (6,7)*** | 0,127 |  |  |  |  |  |
| Brent + contrôles (depuis 2015) | 611 | 2015-03-20 | 0,20 (4,4)*** | 0,414 | 0,42 (7,1)*** | 0,16 (3,9)*** | -0,21 (-0,9) | 0,02 (0,4) |  |
| Dimson : jointe, t et t−1 (Σ Brent) | 473 | 2017-11-10 | 0,36 (4,7)*** | 0,178 |  |  | 0,00 (0,0) |  | 0,34 / 0,02 |
| jointe + contrôles | 474 | 2017-11-03 | 0,18 (3,7)*** | 0,449 | 0,45 (6,4)*** | 0,15 (3,1)*** | -0,19 (-0,5) | 0,08 (1,3) |  |
| Dimson + contrôles (Σ Brent) | 473 | 2017-11-10 | 0,16 (2,5)** | 0,455 | 0,45 (6,3)*** | 0,16 (3,1)*** | -0,17 (-0,5) | 0,07 (1,0) | 0,19 / -0,02 |
| Dimson + contrôles, Brent winsorisé 1/99 % | 473 | 2017-11-10 | 0,17 (2,4)** | 0,457 | 0,45 (6,6)*** | 0,15 (3,1)*** | -0,16 (-0,5) | 0,06 (1,0) | 0,21 / -0,04 |

## be_5y — jour (annexe)

| spécification | n | début | Brent | R² | US BE l1 | nominal DE | EURUSD | VIX l1 | Brent t / t−1 |
|---|---|---|---|---|---|---|---|---|---|
| v1 : jointe 6 séries, contemporaine | 2158 | 2018-04-17 | 0,13 (2,5)** | 0,038 |  |  | -0,63 (-2,6)*** |  |  |
| Brent seul (depuis 2015) | 2158 | 2018-04-17 | 0,16 (2,8)*** | 0,019 |  |  |  |  |  |
| Brent + contrôles (depuis 2015) | 2158 | 2018-04-17 | 0,10 (2,0)** | 0,245 | 0,33 (9,3)*** | 0,25 (7,9)*** | -0,46 (-2,0)** | 0,04 (0,9) |  |
| Dimson : jointe, t et t−1 (Σ Brent) | 2158 | 2018-04-17 | 0,43 (4,5)*** | 0,128 |  |  | -0,65 (-2,7)*** |  | 0,14 / 0,30 |
| jointe + contrôles | 2158 | 2018-04-17 | 0,08 (1,6) | 0,259 | 0,33 (9,6)*** | 0,25 (8,3)*** | -0,36 (-1,7)* | 0,04 (0,8) |  |
| Dimson + contrôles (Σ Brent) | 2158 | 2018-04-17 | 0,24 (3,3)*** | 0,290 | 0,26 (7,9)*** | 0,25 (8,3)*** | -0,42 (-2,0)** | 0,06 (1,3) | 0,08 / 0,16 |
| Dimson + contrôles, Brent winsorisé 1/99 % | 2158 | 2018-04-17 | 0,43 (6,8)*** | 0,301 | 0,25 (7,6)*** | 0,25 (8,1)*** | -0,46 (-2,2)** | 0,06 (1,2) | 0,15 / 0,28 |
| Δ sur 2 jours, jointe | 2132 | 2018-04-18 | 0,30 (3,9)*** | 0,090 |  |  | -0,26 (-0,9) |  |  |
| Δ sur 2 jours, jointe + contrôles | 2132 | 2018-04-18 | 0,13 (2,1)** | 0,319 | 0,39 (9,7)*** | 0,21 (6,1)*** | -0,06 (-0,3) | 0,03 (0,5) |  |

## be_5y — hebdo (annexe)

| spécification | n | début | Brent | R² | US BE l1 | nominal DE | EURUSD | VIX l1 | Brent t / t−1 |
|---|---|---|---|---|---|---|---|---|---|
| v1 : jointe 6 séries, contemporaine | 449 | 2018-04-27 | 0,54 (5,9)*** | 0,189 |  |  | -0,10 (-0,2) |  |  |
| Brent seul (depuis 2015) | 449 | 2018-04-27 | 0,60 (6,8)*** | 0,171 |  |  |  |  |  |
| Brent + contrôles (depuis 2015) | 449 | 2018-04-27 | 0,30 (4,2)*** | 0,418 | 0,46 (5,8)*** | 0,16 (2,5)** | -0,29 (-0,7) | 0,10 (1,0) |  |
| Dimson : jointe, t et t−1 (Σ Brent) | 449 | 2018-04-27 | 0,56 (5,1)*** | 0,228 |  |  | -0,09 (-0,2) |  | 0,52 / 0,04 |
| jointe + contrôles | 449 | 2018-04-27 | 0,25 (3,7)*** | 0,432 | 0,46 (6,0)*** | 0,16 (2,4)** | -0,22 (-0,5) | 0,10 (1,1) |  |
| Dimson + contrôles (Σ Brent) | 449 | 2018-04-27 | 0,27 (3,0)*** | 0,444 | 0,44 (5,7)*** | 0,16 (2,4)** | -0,21 (-0,5) | 0,06 (0,7) | 0,26 / 0,01 |
| Dimson + contrôles, Brent winsorisé 1/99 % | 449 | 2018-04-27 | 0,29 (2,9)*** | 0,447 | 0,44 (5,8)*** | 0,15 (2,4)** | -0,20 (-0,4) | 0,06 (0,6) | 0,30 / -0,01 |

## be_ns_5y — jour (annexe)

| spécification | n | début | Brent | R² | US BE l1 | nominal DE | EURUSD | VIX l1 | Brent t / t−1 |
|---|---|---|---|---|---|---|---|---|---|
| v1 : jointe 6 séries, contemporaine | 2158 | 2018-04-17 | 0,13 (2,4)** | 0,038 |  |  | -0,53 (-2,3)** |  |  |
| Brent seul (depuis 2015) | 2158 | 2018-04-17 | 0,16 (2,8)*** | 0,019 |  |  |  |  |  |
| Brent + contrôles (depuis 2015) | 2158 | 2018-04-17 | 0,10 (2,0)** | 0,231 | 0,32 (9,4)*** | 0,23 (7,3)*** | -0,38 (-1,7)* | 0,03 (0,6) |  |
| Dimson : jointe, t et t−1 (Σ Brent) | 2158 | 2018-04-17 | 0,41 (4,4)*** | 0,123 |  |  | -0,57 (-2,5)** |  | 0,13 / 0,28 |
| jointe + contrôles | 2158 | 2018-04-17 | 0,07 (1,6) | 0,246 | 0,32 (9,7)*** | 0,23 (7,6)*** | -0,28 (-1,4) | 0,03 (0,5) |  |
| Dimson + contrôles (Σ Brent) | 2158 | 2018-04-17 | 0,23 (3,2)*** | 0,276 | 0,26 (8,0)*** | 0,23 (7,6)*** | -0,36 (-1,7)* | 0,05 (1,0) | 0,08 / 0,15 |
| Dimson + contrôles, Brent winsorisé 1/99 % | 2158 | 2018-04-17 | 0,40 (6,5)*** | 0,286 | 0,24 (7,6)*** | 0,23 (7,4)*** | -0,39 (-1,9)* | 0,04 (0,9) | 0,15 / 0,26 |
| Δ sur 2 jours, jointe | 2132 | 2018-04-18 | 0,29 (3,7)*** | 0,088 |  |  | -0,18 (-0,7) |  |  |
| Δ sur 2 jours, jointe + contrôles | 2132 | 2018-04-18 | 0,12 (2,0)** | 0,310 | 0,38 (10,1)*** | 0,19 (5,5)*** | -0,00 (-0,0) | 0,01 (0,1) |  |

## be_ns_5y — hebdo (annexe)

| spécification | n | début | Brent | R² | US BE l1 | nominal DE | EURUSD | VIX l1 | Brent t / t−1 |
|---|---|---|---|---|---|---|---|---|---|
| v1 : jointe 6 séries, contemporaine | 449 | 2018-04-27 | 0,53 (6,0)*** | 0,185 |  |  | -0,02 (-0,0) |  |  |
| Brent seul (depuis 2015) | 449 | 2018-04-27 | 0,58 (6,8)*** | 0,168 |  |  |  |  |  |
| Brent + contrôles (depuis 2015) | 449 | 2018-04-27 | 0,29 (4,2)*** | 0,422 | 0,46 (6,1)*** | 0,15 (2,5)** | -0,17 (-0,4) | 0,06 (0,6) |  |
| Dimson : jointe, t et t−1 (Σ Brent) | 449 | 2018-04-27 | 0,55 (5,1)*** | 0,219 |  |  | -0,02 (-0,0) |  | 0,51 / 0,04 |
| jointe + contrôles | 449 | 2018-04-27 | 0,25 (3,7)*** | 0,432 | 0,45 (6,3)*** | 0,16 (2,5)** | -0,14 (-0,3) | 0,07 (0,7) |  |
| Dimson + contrôles (Σ Brent) | 449 | 2018-04-27 | 0,26 (2,9)*** | 0,441 | 0,44 (5,9)*** | 0,15 (2,5)** | -0,14 (-0,3) | 0,04 (0,4) | 0,25 / 0,01 |
| Dimson + contrôles, Brent winsorisé 1/99 % | 449 | 2018-04-27 | 0,28 (2,9)*** | 0,443 | 0,44 (6,1)*** | 0,15 (2,4)** | -0,13 (-0,3) | 0,03 (0,4) | 0,29 / -0,01 |

Signe du coefficient Brent : positif dans toutes les spécifications.

