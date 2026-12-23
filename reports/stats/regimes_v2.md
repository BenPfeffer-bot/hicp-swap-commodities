# (d) Régimes : sous-périodes, test de Chow, asymétrie, coefficient glissant

> **À recalculer (2026-12-23).** Chiffres d'avant la correction de la courbe nominale Bundesbank, un taux annuel lu comme continu : point mort trop haut de z − ln(1+z), soit, en médiane annuelle, moins de 0,3 bp de 2015 à 2021 et 2,4 à 5 bp depuis 2023. Les données de marché, macro et FRED nécessaires manquaient pour les refaire. Le Δ de cette erreur est petit (10y : σ 0,08 bp par jour, 0,18 par semaine, contre 3,2 et 7,0 pour le point mort), mais l'effet sur ces résultats n'a pas été mesuré. Détail : `docs/assumptions.md`, « Point mort (breakeven) ».

Sous-périodes : avant 2021, 2021-2023, 2024 et après. β Brent par sous-période (régressions séparées, NW) ; Chow robuste = Wald HAC sur toutes les interactions période × régresseurs (« Chow tout ») ou sur les seuls termes Brent (« Chow Brent »). Spécifications « jointe » depuis 2017-10-23 (TTF) : la 1re sous-période y couvre 2017-10 → 2020 ; « Brent + contrôles » depuis 2015.

## be_10y (Svensson) — jour

| spécification | avant 2021 (n) | 2021-2023 (n) | 2024 et après (n) | Chow tout p | Chow Brent p | hausses / baisses Brent | p égalité |
|---|---|---|---|---|---|---|---|
| v1 : jointe 6 séries, contemporaine | 0,07 (1,3) [789] | 0,17 (2,2)** [751] | 0,10 (1,5) [736] | < 0,001 | 0,576 | 0,03 / 0,13 | 0,144 |
| Brent + contrôles (depuis 2015) | 0,07 (1,4) [1493] | 0,20 (2,1)** [751] | 0,09 (2,2)** [736] | < 0,001 | 0,437 | 0,05 / 0,12 | 0,236 |
| jointe + contrôles | 0,04 (0,9) [789] | 0,18 (2,2)** [751] | 0,04 (1,0) [736] | < 0,001 | 0,289 | 0,00 / 0,10 | 0,121 |
| Dimson + contrôles (Σ Brent) | 0,12 (2,5)** [788] | 0,46 (3,8)*** [751] | 0,20 (4,8)*** [736] | < 0,001 | 0,015 | 0,03 / 0,08 | 0,499 |
| Dimson + contrôles, Brent winsorisé 1/99 % | 0,21 (3,0)*** [788] | 0,46 (4,0)*** [751] | 0,21 (4,1)*** [736] | < 0,001 | 0,134 | 0,01 / 0,09 | 0,215 |

## be_10y (Svensson) — hebdo

| spécification | avant 2021 (n) | 2021-2023 (n) | 2024 et après (n) | Chow tout p | Chow Brent p | hausses / baisses Brent | p égalité |
|---|---|---|---|---|---|---|---|
| v1 : jointe 6 séries, contemporaine | 0,28 (2,8)*** [165] | 0,40 (2,7)*** [157] | 0,47 (5,5)*** [152] | 0,493 | 0,350 | 0,29 / 0,46 | 0,222 |
| Brent + contrôles (depuis 2015) | 0,20 (3,3)*** [312] | 0,16 (1,3) [157] | 0,30 (5,5)*** [152] | < 0,001 | 0,406 | 0,23 / 0,21 | 0,852 |
| jointe + contrôles | 0,18 (2,8)*** [165] | 0,14 (1,1) [157] | 0,25 (4,2)*** [152] | < 0,001 | 0,583 | 0,22 / 0,19 | 0,776 |
| Dimson + contrôles (Σ Brent) | 0,19 (2,5)** [164] | -0,01 (-0,0) [157] | 0,22 (2,6)** [152] | < 0,001 | 0,471 | 0,22 / 0,20 | 0,873 |
| Dimson + contrôles, Brent winsorisé 1/99 % | 0,24 (3,1)*** [164] | -0,02 (-0,1) [157] | 0,18 (2,3)** [152] | < 0,001 | 0,446 | 0,22 / 0,21 | 0,900 |

## be_ns_10y (NS réel) — jour

| spécification | avant 2021 (n) | 2021-2023 (n) | 2024 et après (n) | Chow tout p | Chow Brent p | hausses / baisses Brent | p égalité |
|---|---|---|---|---|---|---|---|
| v1 : jointe 6 séries, contemporaine | 0,08 (1,6) [789] | 0,16 (2,1)** [751] | 0,09 (1,3) [736] | < 0,001 | 0,667 | 0,04 / 0,13 | 0,227 |
| Brent + contrôles (depuis 2015) | 0,06 (1,5) [1448] | 0,19 (2,0)** [751] | 0,08 (2,0)** [736] | < 0,001 | 0,439 | 0,05 / 0,11 | 0,312 |
| jointe + contrôles | 0,05 (1,2) [789] | 0,17 (2,1)** [751] | 0,04 (0,8) [736] | < 0,001 | 0,320 | 0,01 / 0,09 | 0,195 |
| Dimson + contrôles (Σ Brent) | 0,12 (2,6)*** [788] | 0,46 (3,9)*** [751] | 0,17 (4,2)*** [736] | < 0,001 | 0,022 | 0,04 / 0,07 | 0,636 |
| Dimson + contrôles, Brent winsorisé 1/99 % | 0,21 (3,1)*** [788] | 0,46 (4,0)*** [751] | 0,17 (3,6)*** [736] | < 0,001 | 0,080 | 0,02 / 0,08 | 0,318 |

## be_ns_10y (NS réel) — hebdo

| spécification | avant 2021 (n) | 2021-2023 (n) | 2024 et après (n) | Chow tout p | Chow Brent p | hausses / baisses Brent | p égalité |
|---|---|---|---|---|---|---|---|
| v1 : jointe 6 séries, contemporaine | 0,26 (2,5)** [165] | 0,40 (2,8)*** [157] | 0,42 (5,4)*** [152] | 0,439 | 0,435 | 0,27 / 0,42 | 0,275 |
| Brent + contrôles (depuis 2015) | 0,20 (3,0)*** [302] | 0,16 (1,4) [157] | 0,24 (4,8)*** [152] | < 0,001 | 0,787 | 0,22 / 0,19 | 0,812 |
| jointe + contrôles | 0,17 (2,3)** [165] | 0,14 (1,1) [157] | 0,20 (3,5)*** [152] | < 0,001 | 0,898 | 0,20 / 0,16 | 0,726 |
| Dimson + contrôles (Σ Brent) | 0,18 (2,1)** [164] | -0,04 (-0,2) [157] | 0,18 (2,4)** [152] | < 0,001 | 0,539 | 0,20 / 0,17 | 0,809 |
| Dimson + contrôles, Brent winsorisé 1/99 % | 0,22 (2,6)*** [164] | -0,05 (-0,2) [157] | 0,16 (2,2)** [152] | < 0,001 | 0,601 | 0,20 / 0,17 | 0,834 |

## be_5y — jour (annexe)

| spécification | avant 2021 (n) | 2021-2023 (n) | 2024 et après (n) | Chow tout p | Chow Brent p | hausses / baisses Brent | p égalité |
|---|---|---|---|---|---|---|---|
| v1 : jointe 6 séries, contemporaine | 0,09 (1,4) [671] | 0,28 (3,1)*** [751] | 0,14 (1,4) [736] | 0,001 | 0,227 | 0,05 / 0,19 | 0,149 |
| Brent + contrôles (depuis 2015) | 0,06 (1,0) [671] | 0,27 (2,7)*** [751] | 0,13 (2,2)** [736] | < 0,001 | 0,190 | 0,04 / 0,15 | 0,189 |
| jointe + contrôles | 0,05 (1,0) [671] | 0,26 (2,7)*** [751] | 0,07 (1,0) [736] | < 0,001 | 0,163 | 0,02 / 0,12 | 0,208 |
| Dimson + contrôles (Σ Brent) | 0,15 (2,5)** [671] | 0,71 (4,9)*** [751] | 0,30 (4,6)*** [736] | < 0,001 | < 0,001 | 0,06 / 0,10 | 0,695 |
| Dimson + contrôles, Brent winsorisé 1/99 % | 0,31 (4,4)*** [671] | 0,74 (5,3)*** [751] | 0,31 (4,3)*** [736] | < 0,001 | 0,018 | 0,03 / 0,11 | 0,341 |

## be_5y — hebdo (annexe)

| spécification | avant 2021 (n) | 2021-2023 (n) | 2024 et après (n) | Chow tout p | Chow Brent p | hausses / baisses Brent | p égalité |
|---|---|---|---|---|---|---|---|
| v1 : jointe 6 séries, contemporaine | 0,37 (2,7)*** [140] | 0,61 (3,5)*** [157] | 0,67 (5,9)*** [152] | 0,573 | 0,235 | 0,39 / 0,67 | 0,105 |
| Brent + contrôles (depuis 2015) | 0,27 (2,3)** [140] | 0,23 (1,5) [157] | 0,42 (5,5)*** [152] | 0,091 | 0,376 | 0,32 / 0,29 | 0,791 |
| jointe + contrôles | 0,22 (2,4)** [140] | 0,13 (0,8) [157] | 0,39 (4,5)*** [152] | 0,009 | 0,244 | 0,26 / 0,25 | 0,887 |
| Dimson + contrôles (Σ Brent) | 0,26 (2,6)*** [140] | -0,01 (-0,0) [157] | 0,38 (3,0)*** [152] | < 0,001 | 0,197 | 0,25 / 0,26 | 0,971 |
| Dimson + contrôles, Brent winsorisé 1/99 % | 0,34 (3,2)*** [140] | -0,00 (-0,0) [157] | 0,34 (2,8)*** [152] | 0,001 | 0,211 | 0,25 / 0,26 | 0,940 |

## be_ns_5y — jour (annexe)

| spécification | avant 2021 (n) | 2021-2023 (n) | 2024 et après (n) | Chow tout p | Chow Brent p | hausses / baisses Brent | p égalité |
|---|---|---|---|---|---|---|---|
| v1 : jointe 6 séries, contemporaine | 0,09 (1,4) [671] | 0,28 (3,1)*** [751] | 0,13 (1,4) [736] | < 0,001 | 0,217 | 0,05 / 0,19 | 0,123 |
| Brent + contrôles (depuis 2015) | 0,06 (1,0) [671] | 0,27 (2,7)*** [751] | 0,12 (2,1)** [736] | < 0,001 | 0,180 | 0,03 / 0,15 | 0,159 |
| jointe + contrôles | 0,05 (0,9) [671] | 0,26 (2,7)*** [751] | 0,06 (0,9) [736] | < 0,001 | 0,139 | 0,01 / 0,12 | 0,175 |
| Dimson + contrôles (Σ Brent) | 0,14 (2,4)** [671] | 0,68 (4,8)*** [751] | 0,28 (4,6)*** [736] | < 0,001 | < 0,001 | 0,05 / 0,10 | 0,608 |
| Dimson + contrôles, Brent winsorisé 1/99 % | 0,28 (4,0)*** [671] | 0,70 (5,3)*** [751] | 0,29 (4,3)*** [736] | < 0,001 | 0,018 | 0,02 / 0,11 | 0,290 |

## be_ns_5y — hebdo (annexe)

| spécification | avant 2021 (n) | 2021-2023 (n) | 2024 et après (n) | Chow tout p | Chow Brent p | hausses / baisses Brent | p égalité |
|---|---|---|---|---|---|---|---|
| v1 : jointe 6 séries, contemporaine | 0,38 (2,7)*** [140] | 0,58 (3,4)*** [157] | 0,65 (5,9)*** [152] | 0,694 | 0,298 | 0,38 / 0,66 | 0,107 |
| Brent + contrôles (depuis 2015) | 0,26 (2,5)** [140] | 0,20 (1,3) [157] | 0,40 (5,3)*** [152] | 0,125 | 0,388 | 0,31 / 0,27 | 0,740 |
| jointe + contrôles | 0,21 (2,5)** [140] | 0,10 (0,6) [157] | 0,37 (4,5)*** [152] | 0,005 | 0,203 | 0,26 / 0,23 | 0,817 |
| Dimson + contrôles (Σ Brent) | 0,25 (2,7)*** [140] | -0,01 (-0,0) [157] | 0,35 (2,9)*** [152] | < 0,001 | 0,220 | 0,25 / 0,24 | 0,923 |
| Dimson + contrôles, Brent winsorisé 1/99 % | 0,33 (3,3)*** [140] | -0,00 (-0,0) [157] | 0,31 (2,7)*** [152] | < 0,001 | 0,181 | 0,25 / 0,25 | 0,950 |

Figure : `rolling_passthrough_v2.png` (coefficient Brent glissant 2 ans, Brent + EURUSD + contrôles ; journalier en Dimson Σ t, t−1, Brent winsorisé 1/99 % : sans winsorisation, le 2020-04-21 (Dated Brent −64 %, valeur EIA réelle) écrase le coefficient de toutes les fenêtres qui le contiennent).

Observations influentes (distance de Cook, journalier Dimson + contrôles) : 2022-03-07, 2020-04-21, 2020-03-23, 2022-03-02, 2022-03-09. Sans 2022-03-07 → 2022-03-10, le β 2021-2023 journalier passe de 0,46 à 0,37 (t 3,9) : le pic journalier 2021-2023 tient en partie à la semaine qui suit l'invasion de l'Ukraine.

