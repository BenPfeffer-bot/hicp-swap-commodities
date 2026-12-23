# Event study : Δbe autour des publications vs surprise_z

> **À recalculer (2026-12-23).** Chiffres d'avant la correction de la courbe nominale Bundesbank, un taux annuel lu comme continu : point mort trop haut de z − ln(1+z), soit, en médiane annuelle, moins de 0,3 bp de 2015 à 2021 et 2,4 à 5 bp depuis 2023. Les données de marché, macro et FRED nécessaires manquaient pour les refaire. Le Δ de cette erreur est petit (10y : σ 0,08 bp par jour, 0,18 par semaine, contre 3,2 et 7,0 pour le point mort), mais l'effet sur ces résultats n'a pas été mesuré. Détail : `docs/assumptions.md`, « Point mort (breakeven) ».

Par indicateur : Δbe sur [−1,+1] = be(t+1) − be(t−2) en bp (t = 1er jour TARGET ≥ release_date), régressé sur `surprise_z` avec erreurs Newey-West (1 lag). Recoupement hebdo : Δbe de la semaine W-FRI contenant la publication. β en bp de point mort par écart-type de surprise. EMD 80 % = effet minimal détectable (5 % bilatéral, puissance 80 %) ≈ 2,8 × se. Fenêtre fixée ex ante, non modifiée a posteriori.

**Avertissement flashs** : pour les flashs HICP (EA et nationaux), `actual` = valeur finale (le flash n'est pas archivé publiquement) et la date est reconstruite par règle (±1-2 jours ouvrés) : la surprise flash est une variable mesurée avec erreur, et le β est biaisé vers 0. Résultats donnés à part.

Surprise = réel − AR(p) (pas de consensus de marché) : une partie de la « surprise » était anticipée par les économistes, ce qui biaise aussi les β vers 0.

## DE 10y

### Indicateurs hors flash

| indicateur | n év. | % dates exactes | σ z | β [−1,+1] | se | p | EMD 80 % | β jour 0 | β hebdo | p hebdo | |Δbe| publ. / autres (bp) | p Welch |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| bcs_cons_price_exp_ea | 132 | 0 | 1.31 | 0.29 | 0.37 | 0.430 | 1.04 | 0.23 | 0.42 | 0.406 | 2.27 / 2.23 | 0.831 |
| bcs_ind_price_exp_ea | 132 | 0 | 1.36 | -0.37 | 0.56 | 0.509 | 1.56 | -0.15 | -0.31 | 0.660 | 2.27 / 2.23 | 0.831 |
| ecb_dfr_decision | 96 | 100 | 1.18 | -0.13 | 0.69 | 0.851 | 1.93 | -0.32 | -0.01 | 0.984 | 2.58 / 2.22 | 0.193 |
| esi_ea | 132 | 0 | 2.36 | -0.16 | 0.21 | 0.440 | 0.58 | -0.01 | 0.07 | 0.769 | 2.27 / 2.23 | 0.831 |
| hicp_ea_final_core | 142 | 93 | 1.47 | -0.52 | 0.33 | 0.116 | 0.92 | 0.04 | -0.18 | 0.668 | 1.99 / 2.24 | 0.124 |
| hicp_ea_final_energy | 142 | 93 | 1.36 | -0.04 | 0.37 | 0.915 | 1.04 | -0.04 | -0.15 | 0.801 | 1.99 / 2.24 | 0.124 |
| hicp_ea_final_headline | 142 | 93 | 1.37 | -0.39 | 0.30 | 0.197 | 0.85 | -0.19 | -0.20 | 0.707 | 1.99 / 2.24 | 0.124 |
| ppi_ea | 139 | 0 | 2.08 | -0.44 | 0.28 | 0.107 | 0.77 | -0.01 | -0.45 | 0.303 | 2.46 / 2.22 | 0.338 |
| us_cpi_core_mom | 139 | 100 | 1.44 | 0.11 | 0.29 | 0.700 | 0.81 | -0.09 | 0.40 | 0.295 | 1.94 / 2.25 | 0.074 |
| us_cpi_headline_mom | 139 | 100 | 0.83 | 0.50 | 0.50 | 0.314 | 1.40 | -0.08 | 1.65* | 0.065 | 1.94 / 2.25 | 0.074 |

### Flashs (erreur de mesure, voir avertissement)

| indicateur | n év. | % dates exactes | σ z | β [−1,+1] | se | p | EMD 80 % | β jour 0 | β hebdo | p hebdo | |Δbe| publ. / autres (bp) | p Welch |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| hicp_de_flash | 140 | 0 | 1.59 | 0.53 | 0.50 | 0.280 | 1.39 | 0.01 | 0.55 | 0.398 | 2.52 / 2.22 | 0.185 |
| hicp_ea_flash_core | 140 | 0 | 1.29 | 0.80* | 0.43 | 0.066 | 1.22 | 0.47* | 0.91** | 0.042 | 2.52 / 2.22 | 0.185 |
| hicp_ea_flash_energy | 140 | 0 | 1.56 | 0.12 | 0.48 | 0.799 | 1.33 | -0.19 | 0.44 | 0.319 | 2.52 / 2.22 | 0.185 |
| hicp_ea_flash_headline | 140 | 0 | 1.33 | 0.61 | 0.39 | 0.114 | 1.09 | 0.02 | 0.85 | 0.153 | 2.52 / 2.22 | 0.185 |
| hicp_es_flash | 139 | 0 | 1.37 | 0.10 | 0.51 | 0.838 | 1.42 | -0.31 | 0.78 | 0.236 | 2.43 / 2.22 | 0.389 |
| hicp_fr_flash | 140 | 0 | 1.28 | 0.74* | 0.39 | 0.058 | 1.10 | 0.24 | 1.07* | 0.064 | 2.52 / 2.22 | 0.185 |
| hicp_it_flash | 140 | 0 | 1.79 | 0.35 | 0.22 | 0.118 | 0.62 | 0.06 | 0.36 | 0.371 | 2.52 / 2.22 | 0.185 |

Jours avec au moins une publication : |Δbe| moyen 2.24 bp (n=768) vs 2.23 bp les autres jours (n=2212), p Welch 0.950.

## DE 5y (exploratoire)

### Indicateurs hors flash

| indicateur | n év. | % dates exactes | σ z | β [−1,+1] | se | p | EMD 80 % | β jour 0 | β hebdo | p hebdo | |Δbe| publ. / autres (bp) | p Welch |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| bcs_cons_price_exp_ea | 95 | 0 | 1.31 | 0.12 | 0.54 | 0.822 | 1.51 | 0.32 | 0.03 | 0.957 | 2.71 / 2.68 | 0.926 |
| bcs_ind_price_exp_ea | 95 | 0 | 1.36 | -0.64 | 0.81 | 0.429 | 2.28 | -0.44 | -0.79 | 0.478 | 2.71 / 2.68 | 0.926 |
| ecb_dfr_decision | 70 | 100 | 1.18 | -0.02 | 1.04 | 0.985 | 2.90 | -0.68* | 0.10 | 0.932 | 3.20 / 2.66 | 0.271 |
| esi_ea | 95 | 0 | 2.36 | -0.13 | 0.14 | 0.342 | 0.40 | 0.00 | 0.11 | 0.602 | 2.71 / 2.68 | 0.926 |
| hicp_ea_final_core | 104 | 93 | 1.47 | -0.76 | 0.49 | 0.120 | 1.36 | 0.02 | -0.51 | 0.432 | 2.42 / 2.69 | 0.261 |
| hicp_ea_final_energy | 104 | 93 | 1.36 | 0.29 | 0.57 | 0.615 | 1.59 | -0.09 | 0.49 | 0.546 | 2.42 / 2.69 | 0.261 |
| hicp_ea_final_headline | 104 | 93 | 1.37 | -0.21 | 0.50 | 0.679 | 1.40 | -0.07 | 0.24 | 0.707 | 2.42 / 2.69 | 0.261 |
| ppi_ea | 101 | 0 | 2.08 | -0.77** | 0.37 | 0.034 | 1.02 | -0.15 | -0.50 | 0.316 | 2.79 / 2.68 | 0.737 |
| us_cpi_core_mom | 100 | 100 | 1.44 | 0.21 | 0.38 | 0.583 | 1.06 | -0.26 | 0.23 | 0.669 | 2.39 / 2.69 | 0.322 |
| us_cpi_headline_mom | 100 | 100 | 0.83 | 1.15 | 0.97 | 0.231 | 2.70 | 0.01 | 1.96 | 0.305 | 2.39 / 2.69 | 0.322 |

### Flashs (erreur de mesure, voir avertissement)

| indicateur | n év. | % dates exactes | σ z | β [−1,+1] | se | p | EMD 80 % | β jour 0 | β hebdo | p hebdo | |Δbe| publ. / autres (bp) | p Welch |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| hicp_de_flash | 101 | 0 | 1.59 | 0.27 | 0.70 | 0.698 | 1.96 | -0.23 | -0.20 | 0.831 | 3.21 / 2.65 | 0.125 |
| hicp_ea_flash_core | 101 | 0 | 1.29 | 0.62 | 0.59 | 0.295 | 1.66 | 0.30 | 0.78 | 0.258 | 3.21 / 2.65 | 0.125 |
| hicp_ea_flash_energy | 101 | 0 | 1.56 | -0.26 | 0.68 | 0.702 | 1.90 | -0.59 | 0.01 | 0.989 | 3.21 / 2.65 | 0.125 |
| hicp_ea_flash_headline | 101 | 0 | 1.33 | 0.40 | 0.53 | 0.456 | 1.49 | -0.29 | 0.26 | 0.713 | 3.21 / 2.65 | 0.125 |
| hicp_es_flash | 101 | 0 | 1.37 | -0.36 | 0.70 | 0.605 | 1.95 | -0.74 | 0.84 | 0.368 | 3.20 / 2.66 | 0.151 |
| hicp_fr_flash | 101 | 0 | 1.28 | 1.10* | 0.60 | 0.068 | 1.68 | -0.01 | 1.21* | 0.065 | 3.21 / 2.65 | 0.125 |
| hicp_it_flash | 101 | 0 | 1.79 | 0.43 | 0.43 | 0.314 | 1.21 | -0.09 | 0.13 | 0.812 | 3.21 / 2.65 | 0.125 |

Jours avec au moins une publication : |Δbe| moyen 2.71 bp (n=560) vs 2.67 bp les autres jours (n=1598), p Welch 0.808.

Plusieurs publications tombent le même jour (flashs nationaux et EA, BCS/ESI) : chaque β est univarié et capte aussi les autres publications du jour.

