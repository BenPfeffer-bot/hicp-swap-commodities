# (e) Event study v2 : 17 indicateurs, MDE, Holm ; composante énergie des flashs

> **À recalculer (2026-12-23).** Chiffres d'avant la correction de la courbe nominale Bundesbank, un taux annuel lu comme continu : point mort trop haut de z − ln(1+z), soit, en médiane annuelle, moins de 0,3 bp de 2015 à 2021 et 2,4 à 5 bp depuis 2023. Les données de marché, macro et FRED nécessaires manquaient pour les refaire. Le Δ de cette erreur est petit (10y : σ 0,08 bp par jour, 0,18 par semaine, contre 3,2 et 7,0 pour le point mort), mais l'effet sur ces résultats n'a pas été mesuré. Détail : `docs/assumptions.md`, « Point mort (breakeven) ».

Δbe sur [−1,+1] = be(t+1) − be(t−2) (bp), t = 1er jour TARGET ≥ release_date, régressé sur `surprise_z` (NW 1 lag). « + Brent » : même régression avec Δlog Brent sur la même fenêtre (%) en contrôle, ce qui retire du bruit. MDE = 2,80 × se (5 % bilatéral, puissance 80 %), en bp par σ de surprise. p Holm : correction de Holm sur les 17 indicateurs, séparément pour chaque cible et chaque fenêtre. Hebdo : Δbe de la semaine W-FRI contenant la publication.

Flashs : `actual` = valeur du communiqué flash (`vintage=flash`) quand data-flash l'a trouvée, sinon valeur finale (erreur de mesure, β biaisé vers 0). Part `vintage=flash` dans les événements du panel : hicp_de_flash 0,0 % (0), hicp_ea_flash_core 21,7 % (31), hicp_ea_flash_energy 21,7 % (31), hicp_ea_flash_headline 79,0 % (113), hicp_es_flash 0,0 % (0), hicp_fr_flash 0,0 % (0), hicp_it_flash 0,0 % (0).

## be_10y (Svensson)

| indicateur | n | part flash | β [−1,+1] | p | p Holm | MDE | β + Brent | p Holm (+Brent) | MDE (+Brent) | β hebdo | p Holm hebdo | MDE hebdo |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| bcs_cons_price_exp_ea | 132 | 0,0 % | 0,29 | 0,430 | 1,000 | 1,04 | 0,29 | 1,000 | 1,03 | 0,42 | 1,000 | 1,40 |
| bcs_ind_price_exp_ea | 132 | 0,0 % | -0,37 | 0,509 | 1,000 | 1,57 | -0,37 | 1,000 | 1,53 | -0,31 | 1,000 | 1,97 |
| ecb_dfr_decision | 96 | 0,0 % | -0,13 | 0,851 | 1,000 | 1,93 | 0,05 | 1,000 | 1,71 | -0,01 | 1,000 | 1,89 |
| esi_ea | 132 | 0,0 % | -0,16 | 0,440 | 1,000 | 0,58 | -0,16 | 1,000 | 0,57 | 0,07 | 1,000 | 0,63 |
| hicp_de_flash | 140 | 0,0 % | 0,53 | 0,280 | 1,000 | 1,39 | 0,54 | 1,000 | 1,37 | 0,55 | 1,000 | 1,84 |
| hicp_ea_final_core | 142 | 0,0 % | -0,52 | 0,116 | 1,000 | 0,92 | -0,51* | 1,000 | 0,85 | -0,18 | 1,000 | 1,17 |
| hicp_ea_final_energy | 142 | 0,0 % | -0,04 | 0,915 | 1,000 | 1,04 | 0,03 | 1,000 | 0,98 | -0,15 | 1,000 | 1,70 |
| hicp_ea_final_headline | 142 | 0,0 % | -0,39 | 0,197 | 1,000 | 0,85 | -0,42 | 1,000 | 0,82 | -0,20 | 1,000 | 1,52 |
| hicp_ea_flash_core | 140 | 21,7 % | 0,83* | 0,058 | 0,979 | 1,23 | 0,73* | 1,000 | 1,19 | 0,93** | 0,605 | 1,24 |
| hicp_ea_flash_energy | 140 | 21,7 % | 0,15 | 0,755 | 1,000 | 1,36 | 0,25 | 1,000 | 1,33 | 0,39 | 1,000 | 1,25 |
| hicp_ea_flash_headline | 140 | 79,0 % | 0,55 | 0,220 | 1,000 | 1,26 | 0,54 | 1,000 | 1,22 | 1,00* | 1,000 | 1,63 |
| hicp_es_flash | 139 | 0,0 % | 0,10 | 0,838 | 1,000 | 1,42 | 0,18 | 1,000 | 1,42 | 0,78 | 1,000 | 1,85 |
| hicp_fr_flash | 140 | 0,0 % | 0,74* | 0,058 | 0,979 | 1,10 | 0,65* | 1,000 | 1,11 | 1,07* | 1,000 | 1,61 |
| hicp_it_flash | 140 | 0,0 % | 0,35 | 0,118 | 1,000 | 0,62 | 0,35* | 1,000 | 0,57 | 0,36 | 1,000 | 1,14 |
| ppi_ea | 139 | 0,0 % | -0,44 | 0,107 | 1,000 | 0,77 | -0,43* | 1,000 | 0,70 | -0,45 | 1,000 | 1,23 |
| us_cpi_core_mom | 139 | 0,0 % | 0,11 | 0,700 | 1,000 | 0,81 | 0,17 | 1,000 | 0,84 | 0,40 | 1,000 | 1,06 |
| us_cpi_headline_mom | 139 | 0,0 % | 0,50 | 0,314 | 1,000 | 1,40 | 0,62 | 1,000 | 1,33 | 1,65* | 1,000 | 2,51 |

Significatifs à 5 % — bruts : [−1,+1] 0, + Brent 0, hebdo 1 ; après Holm : 0, 0, 0 (sur 17).

## be_ns_10y (NS réel)

| indicateur | n | part flash | β [−1,+1] | p | p Holm | MDE | β + Brent | p Holm (+Brent) | MDE (+Brent) | β hebdo | p Holm hebdo | MDE hebdo |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| bcs_cons_price_exp_ea | 130 | 0,0 % | 0,21 | 0,547 | 1,000 | 0,98 | 0,21 | 1,000 | 0,98 | 0,25 | 1,000 | 1,31 |
| bcs_ind_price_exp_ea | 130 | 0,0 % | -0,36 | 0,496 | 1,000 | 1,50 | -0,36 | 1,000 | 1,47 | -0,35 | 1,000 | 1,94 |
| ecb_dfr_decision | 94 | 0,0 % | -0,06 | 0,933 | 1,000 | 2,10 | 0,13 | 1,000 | 1,87 | 0,13 | 1,000 | 1,97 |
| esi_ea | 130 | 0,0 % | -0,14 | 0,510 | 1,000 | 0,58 | -0,14 | 1,000 | 0,55 | 0,07 | 1,000 | 0,64 |
| hicp_de_flash | 137 | 0,0 % | 0,47 | 0,325 | 1,000 | 1,33 | 0,46 | 1,000 | 1,31 | 0,34 | 1,000 | 1,76 |
| hicp_ea_final_core | 140 | 0,0 % | -0,45 | 0,182 | 1,000 | 0,94 | -0,44 | 1,000 | 0,87 | 0,03 | 1,000 | 1,20 |
| hicp_ea_final_energy | 140 | 0,0 % | 0,06 | 0,876 | 1,000 | 1,00 | 0,12 | 1,000 | 0,94 | 0,17 | 1,000 | 1,59 |
| hicp_ea_final_headline | 140 | 0,0 % | -0,24 | 0,421 | 1,000 | 0,84 | -0,26 | 1,000 | 0,82 | 0,29 | 1,000 | 1,14 |
| hicp_ea_flash_core | 137 | 21,7 % | 0,85** | 0,041 | 0,701 | 1,16 | 0,75* | 1,000 | 1,13 | 0,92** | 0,639 | 1,25 |
| hicp_ea_flash_energy | 137 | 21,7 % | -0,04 | 0,929 | 1,000 | 1,22 | 0,05 | 1,000 | 1,19 | 0,10 | 1,000 | 1,11 |
| hicp_ea_flash_headline | 137 | 79,0 % | 0,37 | 0,384 | 1,000 | 1,21 | 0,36 | 1,000 | 1,17 | 0,71 | 1,000 | 1,59 |
| hicp_es_flash | 137 | 0,0 % | 0,14 | 0,782 | 1,000 | 1,39 | 0,20 | 1,000 | 1,38 | 0,73 | 1,000 | 1,85 |
| hicp_fr_flash | 137 | 0,0 % | 0,70* | 0,074 | 1,000 | 1,09 | 0,60 | 1,000 | 1,10 | 0,80 | 1,000 | 1,55 |
| hicp_it_flash | 137 | 0,0 % | 0,30 | 0,166 | 1,000 | 0,61 | 0,30 | 1,000 | 0,56 | 0,27 | 1,000 | 1,10 |
| ppi_ea | 137 | 0,0 % | -0,42 | 0,122 | 1,000 | 0,76 | -0,41 | 1,000 | 0,70 | -0,34 | 1,000 | 1,21 |
| us_cpi_core_mom | 137 | 0,0 % | 0,26 | 0,302 | 1,000 | 0,72 | 0,31 | 1,000 | 0,75 | 0,43 | 1,000 | 1,08 |
| us_cpi_headline_mom | 137 | 0,0 % | 0,69 | 0,127 | 1,000 | 1,26 | 0,77* | 1,000 | 1,22 | 1,89* | 0,805 | 2,70 |

Significatifs à 5 % — bruts : [−1,+1] 1, + Brent 0, hebdo 1 ; après Holm : 0, 0, 0 (sur 17).

## be_5y (annexe)

| indicateur | n | part flash | β [−1,+1] | p | p Holm | MDE | β + Brent | p Holm (+Brent) | MDE (+Brent) | β hebdo | p Holm hebdo | MDE hebdo |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| bcs_cons_price_exp_ea | 95 | 0,0 % | 0,12 | 0,822 | 1,000 | 1,51 | 0,11 | 1,000 | 1,42 | 0,03 | 1,000 | 1,63 |
| bcs_ind_price_exp_ea | 95 | 0,0 % | -0,64 | 0,429 | 1,000 | 2,28 | -0,70 | 1,000 | 2,22 | -0,79 | 1,000 | 3,12 |
| ecb_dfr_decision | 70 | 0,0 % | -0,02 | 0,985 | 1,000 | 2,90 | 0,32 | 1,000 | 2,35 | 0,10 | 1,000 | 3,16 |
| esi_ea | 95 | 0,0 % | -0,13 | 0,342 | 1,000 | 0,40 | -0,15 | 1,000 | 0,52 | 0,11 | 1,000 | 0,59 |
| hicp_de_flash | 101 | 0,0 % | 0,27 | 0,698 | 1,000 | 1,96 | 0,27 | 1,000 | 1,91 | -0,20 | 1,000 | 2,66 |
| hicp_ea_final_core | 104 | 0,0 % | -0,76 | 0,120 | 1,000 | 1,37 | -0,71* | 1,000 | 1,20 | -0,51 | 1,000 | 1,80 |
| hicp_ea_final_energy | 104 | 0,0 % | 0,29 | 0,615 | 1,000 | 1,59 | 0,40 | 1,000 | 1,52 | 0,49 | 1,000 | 2,25 |
| hicp_ea_final_headline | 104 | 0,0 % | -0,21 | 0,679 | 1,000 | 1,40 | -0,25 | 1,000 | 1,37 | 0,24 | 1,000 | 1,75 |
| hicp_ea_flash_core | 101 | 21,7 % | 0,73 | 0,226 | 1,000 | 1,70 | 0,60 | 1,000 | 1,62 | 0,90 | 1,000 | 1,88 |
| hicp_ea_flash_energy | 101 | 21,7 % | -0,27 | 0,695 | 1,000 | 1,91 | -0,15 | 1,000 | 1,78 | -0,05 | 1,000 | 1,53 |
| hicp_ea_flash_headline | 101 | 79,0 % | 0,46 | 0,464 | 1,000 | 1,78 | 0,40 | 1,000 | 1,59 | 0,61 | 1,000 | 2,03 |
| hicp_es_flash | 101 | 0,0 % | -0,36 | 0,605 | 1,000 | 1,96 | -0,32 | 1,000 | 1,90 | 0,84 | 1,000 | 2,61 |
| hicp_fr_flash | 101 | 0,0 % | 1,10* | 0,068 | 1,000 | 1,68 | 0,93 | 1,000 | 1,66 | 1,21* | 1,000 | 1,84 |
| hicp_it_flash | 101 | 0,0 % | 0,43 | 0,314 | 1,000 | 1,21 | 0,43 | 1,000 | 1,12 | 0,13 | 1,000 | 1,48 |
| ppi_ea | 101 | 0,0 % | -0,77** | 0,034 | 0,580 | 1,02 | -0,76** | 0,424 | 0,95 | -0,50 | 1,000 | 1,40 |
| us_cpi_core_mom | 100 | 0,0 % | 0,21 | 0,583 | 1,000 | 1,06 | 0,30 | 1,000 | 1,13 | 0,23 | 1,000 | 1,52 |
| us_cpi_headline_mom | 100 | 0,0 % | 1,15 | 0,231 | 1,000 | 2,70 | 1,35 | 1,000 | 2,56 | 1,96 | 1,000 | 5,34 |

Significatifs à 5 % — bruts : [−1,+1] 1, + Brent 1, hebdo 0 ; après Holm : 0, 0, 0 (sur 17).

## be_ns_5y (annexe)

| indicateur | n | part flash | β [−1,+1] | p | p Holm | MDE | β + Brent | p Holm (+Brent) | MDE (+Brent) | β hebdo | p Holm hebdo | MDE hebdo |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| bcs_cons_price_exp_ea | 95 | 0,0 % | 0,12 | 0,822 | 1,000 | 1,48 | 0,11 | 1,000 | 1,43 | 0,02 | 1,000 | 1,62 |
| bcs_ind_price_exp_ea | 95 | 0,0 % | -0,68 | 0,393 | 1,000 | 2,23 | -0,73 | 1,000 | 2,18 | -0,77 | 1,000 | 3,12 |
| ecb_dfr_decision | 70 | 0,0 % | 0,15 | 0,875 | 1,000 | 2,73 | 0,49 | 1,000 | 2,20 | 0,28 | 1,000 | 2,96 |
| esi_ea | 95 | 0,0 % | -0,16 | 0,296 | 1,000 | 0,42 | -0,17 | 1,000 | 0,51 | 0,12 | 1,000 | 0,58 |
| hicp_de_flash | 101 | 0,0 % | 0,28 | 0,691 | 1,000 | 1,95 | 0,28 | 1,000 | 1,90 | -0,19 | 1,000 | 2,73 |
| hicp_ea_final_core | 104 | 0,0 % | -0,80* | 0,087 | 1,000 | 1,31 | -0,75* | 1,000 | 1,16 | -0,68 | 1,000 | 1,75 |
| hicp_ea_final_energy | 104 | 0,0 % | 0,22 | 0,686 | 1,000 | 1,55 | 0,33 | 1,000 | 1,49 | 0,30 | 1,000 | 2,26 |
| hicp_ea_final_headline | 104 | 0,0 % | -0,25 | 0,596 | 1,000 | 1,33 | -0,29 | 1,000 | 1,31 | 0,06 | 1,000 | 1,65 |
| hicp_ea_flash_core | 101 | 21,7 % | 0,74 | 0,227 | 1,000 | 1,72 | 0,61 | 1,000 | 1,65 | 0,93 | 1,000 | 1,83 |
| hicp_ea_flash_energy | 101 | 21,7 % | -0,26 | 0,700 | 1,000 | 1,88 | -0,15 | 1,000 | 1,76 | -0,11 | 1,000 | 1,59 |
| hicp_ea_flash_headline | 101 | 79,0 % | 0,44 | 0,470 | 1,000 | 1,72 | 0,38 | 1,000 | 1,53 | 0,61 | 1,000 | 2,10 |
| hicp_es_flash | 101 | 0,0 % | -0,37 | 0,592 | 1,000 | 1,95 | -0,33 | 1,000 | 1,88 | 0,72 | 1,000 | 2,74 |
| hicp_fr_flash | 101 | 0,0 % | 1,00* | 0,086 | 1,000 | 1,63 | 0,84 | 1,000 | 1,61 | 1,08* | 1,000 | 1,81 |
| hicp_it_flash | 101 | 0,0 % | 0,34 | 0,425 | 1,000 | 1,18 | 0,34 | 1,000 | 1,09 | 0,01 | 1,000 | 1,51 |
| ppi_ea | 101 | 0,0 % | -0,63* | 0,090 | 1,000 | 1,04 | -0,61* | 1,000 | 0,94 | -0,51 | 1,000 | 1,58 |
| us_cpi_core_mom | 100 | 0,0 % | 0,18 | 0,649 | 1,000 | 1,10 | 0,28 | 1,000 | 1,16 | 0,23 | 1,000 | 1,59 |
| us_cpi_headline_mom | 100 | 0,0 % | 0,95 | 0,311 | 1,000 | 2,64 | 1,15 | 1,000 | 2,50 | 1,90 | 1,000 | 5,18 |

Significatifs à 5 % — bruts : [−1,+1] 0, + Brent 0, hebdo 0 ; après Holm : 0, 0, 0 (sur 17).

Figure : `events_v2.png`.

Plusieurs publications tombent le même jour (flashs EA et nationaux, BCS/ESI) : chaque β est univarié et capte aussi les autres publications du jour.

