# Event study : Δbe autour des publications vs surprise_z

Par indicateur : Δbe sur [−1,+1] = be(t+1) − be(t−2) en bp (t = 1er jour TARGET ≥ release_date), régressé sur `surprise_z` avec erreurs Newey-West (1 lag). Recoupement hebdo : Δbe de la semaine W-FRI contenant la publication. β en bp de point mort par écart-type de surprise. EMD 80 % = effet minimal détectable (5 % bilatéral, puissance 80 %) ≈ 2,8 × se. Fenêtre fixée ex ante, non modifiée a posteriori.

Publications : jeu d'origine de cette étude, d'avant les valeurs flash tirées des communiqués Eurostat ; la v2 (`events_v2.md`) utilise ces valeurs.

**Avertissement flashs** : pour les flashs HICP (EA et nationaux), `actual` = valeur finale (le flash n'est pas archivé publiquement) et la date est reconstruite par règle (±1-2 jours ouvrés) : la surprise flash est une variable mesurée avec erreur, et le β est biaisé vers 0. Résultats donnés à part.

Surprise = réel − AR(p) (pas de consensus de marché) : une partie de la « surprise » était anticipée par les économistes, ce qui biaise aussi les β vers 0.

## DE 10y

### Indicateurs hors flash

| indicateur | n év. | % dates exactes | σ z | β [−1,+1] | se | p | EMD 80 % | β jour 0 | β hebdo | p hebdo | |Δbe| publ. / autres (bp) | p Welch |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| bcs_cons_price_exp_ea | 132 | 0 | 1.31 | 0.29 | 0.37 | 0.430 | 1.03 | 0.25 | 0.41 | 0.411 | 2.26 / 2.21 | 0.761 |
| bcs_ind_price_exp_ea | 132 | 0 | 1.36 | -0.38 | 0.56 | 0.493 | 1.56 | -0.16 | -0.33 | 0.646 | 2.26 / 2.21 | 0.761 |
| ecb_dfr_decision | 96 | 100 | 1.18 | -0.12 | 0.68 | 0.864 | 1.90 | -0.31 | 0.01 | 0.988 | 2.55 / 2.20 | 0.194 |
| esi_ea | 132 | 0 | 2.36 | -0.17 | 0.21 | 0.413 | 0.58 | -0.04 | 0.06 | 0.801 | 2.26 / 2.21 | 0.761 |
| hicp_ea_final_core | 142 | 93 | 1.47 | -0.51 | 0.33 | 0.118 | 0.91 | 0.03 | -0.18 | 0.658 | 1.97 / 2.22 | 0.134 |
| hicp_ea_final_energy | 142 | 93 | 1.36 | -0.04 | 0.37 | 0.911 | 1.03 | -0.04 | -0.17 | 0.784 | 1.97 / 2.22 | 0.134 |
| hicp_ea_final_headline | 142 | 93 | 1.37 | -0.39 | 0.30 | 0.200 | 0.85 | -0.19 | -0.21 | 0.697 | 1.97 / 2.22 | 0.134 |
| ppi_ea | 139 | 0 | 2.08 | -0.43 | 0.27 | 0.113 | 0.77 | -0.01 | -0.43 | 0.317 | 2.44 / 2.20 | 0.327 |
| us_cpi_core_mom | 139 | 100 | 1.44 | 0.12 | 0.29 | 0.682 | 0.80 | -0.08 | 0.40 | 0.293 | 1.92 / 2.22 | 0.082 |
| us_cpi_headline_mom | 139 | 100 | 0.83 | 0.50 | 0.50 | 0.311 | 1.39 | -0.08 | 1.66* | 0.062 | 1.92 / 2.22 | 0.082 |

### Flashs (erreur de mesure, voir avertissement)

| indicateur | n év. | % dates exactes | σ z | β [−1,+1] | se | p | EMD 80 % | β jour 0 | β hebdo | p hebdo | |Δbe| publ. / autres (bp) | p Welch |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| hicp_de_flash | 140 | 0 | 1.59 | 0.54 | 0.49 | 0.270 | 1.37 | 0.00 | 0.55 | 0.405 | 2.47 / 2.20 | 0.205 |
| hicp_ea_flash_core | 140 | 0 | 1.29 | 0.79* | 0.43 | 0.067 | 1.21 | 0.46* | 0.90** | 0.044 | 2.47 / 2.20 | 0.205 |
| hicp_ea_flash_energy | 140 | 0 | 1.56 | 0.13 | 0.48 | 0.780 | 1.33 | -0.18 | 0.45 | 0.303 | 2.47 / 2.20 | 0.205 |
| hicp_ea_flash_headline | 140 | 0 | 1.33 | 0.62 | 0.38 | 0.106 | 1.07 | 0.03 | 0.84 | 0.153 | 2.47 / 2.20 | 0.205 |
| hicp_es_flash | 139 | 0 | 1.37 | 0.11 | 0.50 | 0.831 | 1.41 | -0.29 | 0.81 | 0.216 | 2.38 / 2.20 | 0.426 |
| hicp_fr_flash | 140 | 0 | 1.28 | 0.76** | 0.39 | 0.050 | 1.08 | 0.24 | 1.07* | 0.062 | 2.47 / 2.20 | 0.205 |
| hicp_it_flash | 140 | 0 | 1.79 | 0.35 | 0.22 | 0.107 | 0.61 | 0.06 | 0.36 | 0.374 | 2.47 / 2.20 | 0.205 |

Jours avec au moins une publication : |Δbe| moyen 2.22 bp (n=768) vs 2.21 bp les autres jours (n=2212), p Welch 0.918.

`hicp_fr_flash` en [−1,+1] passe de p 0,0579 à 0,04998 au recalcul, donc juste sous 5 % ; ces p sont bruts, la correction de Holm est dans `events_v2.md`. La surprise y est calculée sur la valeur finale, à la date estimée du flash.

## DE 5y (exploratoire)

### Indicateurs hors flash

| indicateur | n év. | % dates exactes | σ z | β [−1,+1] | se | p | EMD 80 % | β jour 0 | β hebdo | p hebdo | |Δbe| publ. / autres (bp) | p Welch |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| bcs_cons_price_exp_ea | 95 | 0 | 1.31 | 0.13 | 0.54 | 0.807 | 1.50 | 0.36 | 0.04 | 0.940 | 2.65 / 2.65 | 0.986 |
| bcs_ind_price_exp_ea | 95 | 0 | 1.36 | -0.66 | 0.81 | 0.412 | 2.27 | -0.47 | -0.81 | 0.467 | 2.65 / 2.65 | 0.986 |
| ecb_dfr_decision | 70 | 100 | 1.18 | -0.02 | 1.03 | 0.985 | 2.87 | -0.66* | 0.10 | 0.929 | 3.14 / 2.63 | 0.291 |
| esi_ea | 95 | 0 | 2.36 | -0.15 | 0.14 | 0.277 | 0.39 | -0.06 | 0.09 | 0.677 | 2.65 / 2.65 | 0.986 |
| hicp_ea_final_core | 104 | 93 | 1.47 | -0.76 | 0.48 | 0.118 | 1.35 | 0.01 | -0.52 | 0.415 | 2.39 / 2.66 | 0.271 |
| hicp_ea_final_energy | 104 | 93 | 1.36 | 0.28 | 0.57 | 0.618 | 1.59 | -0.08 | 0.46 | 0.566 | 2.39 / 2.66 | 0.271 |
| hicp_ea_final_headline | 104 | 93 | 1.37 | -0.21 | 0.50 | 0.677 | 1.41 | -0.07 | 0.22 | 0.730 | 2.39 / 2.66 | 0.271 |
| ppi_ea | 101 | 0 | 2.08 | -0.76** | 0.36 | 0.037 | 1.02 | -0.14 | -0.48 | 0.335 | 2.75 / 2.64 | 0.763 |
| us_cpi_core_mom | 100 | 100 | 1.44 | 0.21 | 0.38 | 0.580 | 1.06 | -0.25 | 0.23 | 0.671 | 2.36 / 2.66 | 0.332 |
| us_cpi_headline_mom | 100 | 100 | 0.83 | 1.18 | 0.96 | 0.222 | 2.70 | 0.02 | 1.96 | 0.302 | 2.36 / 2.66 | 0.332 |

### Flashs (erreur de mesure, voir avertissement)

| indicateur | n év. | % dates exactes | σ z | β [−1,+1] | se | p | EMD 80 % | β jour 0 | β hebdo | p hebdo | |Δbe| publ. / autres (bp) | p Welch |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| hicp_de_flash | 101 | 0 | 1.59 | 0.28 | 0.69 | 0.685 | 1.94 | -0.23 | -0.21 | 0.826 | 3.12 / 2.63 | 0.163 |
| hicp_ea_flash_core | 101 | 0 | 1.29 | 0.61 | 0.59 | 0.305 | 1.66 | 0.30 | 0.74 | 0.276 | 3.12 / 2.63 | 0.163 |
| hicp_ea_flash_energy | 101 | 0 | 1.56 | -0.23 | 0.68 | 0.732 | 1.91 | -0.56 | 0.03 | 0.949 | 3.12 / 2.63 | 0.163 |
| hicp_ea_flash_headline | 101 | 0 | 1.33 | 0.41 | 0.53 | 0.436 | 1.47 | -0.27 | 0.26 | 0.703 | 3.12 / 2.63 | 0.163 |
| hicp_es_flash | 101 | 0 | 1.37 | -0.35 | 0.69 | 0.618 | 1.94 | -0.70 | 0.88 | 0.336 | 3.11 / 2.63 | 0.194 |
| hicp_fr_flash | 101 | 0 | 1.28 | 1.12* | 0.60 | 0.061 | 1.67 | -0.01 | 1.21* | 0.062 | 3.12 / 2.63 | 0.163 |
| hicp_it_flash | 101 | 0 | 1.79 | 0.44 | 0.43 | 0.300 | 1.20 | -0.09 | 0.13 | 0.800 | 3.12 / 2.63 | 0.163 |

Jours avec au moins une publication : |Δbe| moyen 2.66 bp (n=560) vs 2.64 bp les autres jours (n=1598), p Welch 0.901.

Plusieurs publications tombent le même jour (flashs nationaux et EA, BCS/ESI) : chaque β est univarié et capte aussi les autres publications du jour.

