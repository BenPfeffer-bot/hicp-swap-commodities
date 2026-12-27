# Cointégration et causalité de Granger

Point mort en %, log-prix ; lags choisis par AIC sur un VAR en niveaux (max 10 en journalier, 8 en hebdo). Johansen : constante non restreinte (det_order=0), k_ar_diff = p − 1, trace à 95 %.

## Point mort DE 10y — jour

### Engle-Granger (H0 : pas de cointégration)

| système | période | n | t EG | p EG | β (bp de be par +1 % de prix) |
|---|---|---|---|---|---|
| Brent | 2015-01-02 → 2026-11-27 | 3015 | -4.11 | 0.005 | brent 1.43 |
| TTF | 2017-10-23 → 2026-11-27 | 2303 | -3.07 | 0.096 | ttf 0.58 |
| Brent + TTF | 2017-10-23 → 2026-11-27 | 2303 | -2.75 | 0.356 | brent 0.80, ttf 0.35 |

### Johansen (trace)

| système | lags VAR (AIC) | trace r=0 | cv95 r=0 | trace r≤1 | cv95 r≤1 | rang (95 %) |
|---|---|---|---|---|---|---|
| Brent | 5 | 24.23 | 15.49 | 3.41 | 3.84 | 1 |
| TTF | 7 | 10.36 | 15.49 | 1.38 | 3.84 | 0 |
| Brent + TTF | 5 | 32.01 | 29.80 | 11.41 | 15.49 | 1 |

Brent : la dernière cotation utilisée est celle du 2026-11-24, reportée jusqu'au 27/11 (3 jours TARGET au plus). Avec les cotations des 25, 26 et 27/11, présentes dans un relevé plus récent, la trace Brent vaut 23,76 au lieu de 24,23, même rang. Reconstruction : le fichier d'origine n'a pas été retrouvé. Voir `docs/assumptions.md`.

Engle-Granger 10y–TTF en journalier : p passe de 0,107 à 0,096 au recalcul, donc sous 10 %. La cointégration 10y–TTF n'est pas établie au seuil de 5 % : hebdo p 0,145, rang de Johansen 0 aux deux fréquences. Sur le 5y–TTF, exploratoire, Engle-Granger passe sous 5 % (p 0,023 / 0,018, hebdo indicatif) mais le rang de Johansen est 0 : les deux tests se contredisent.

## Point mort DE 10y — hebdo

### Engle-Granger (H0 : pas de cointégration)

| système | période | n | t EG | p EG | β (bp de be par +1 % de prix) |
|---|---|---|---|---|---|
| Brent | 2015-01-02 → 2026-11-27 | 622 | -4.08 | 0.005 | brent 1.43 |
| TTF (n=475 < 500 : indicatif) | 2017-10-27 → 2026-11-27 | 475 | -2.87 | 0.145 | ttf 0.58 |
| Brent + TTF (n=475 < 500 : indicatif) | 2017-10-27 → 2026-11-27 | 475 | -2.87 | 0.295 | brent 0.80, ttf 0.35 |

### Johansen (trace)

| système | lags VAR (AIC) | trace r=0 | cv95 r=0 | trace r≤1 | cv95 r≤1 | rang (95 %) |
|---|---|---|---|---|---|---|
| Brent | 2 | 24.60 | 15.49 | 3.16 | 3.84 | 1 |
| TTF (n=475 < 500 : indicatif) | 1 | 12.21 | 15.49 | 1.18 | 3.84 | 0 |
| Brent + TTF (n=475 < 500 : indicatif) | 2 | 35.32 | 29.80 | 11.33 | 15.49 | 1 |

Ligne TTF corrigée le 2026-12-26, sur les mêmes données : traces 12,21 et 1,18 au lieu de 14,26 et 1,42. À l'ordre 1, statsmodels 0.15.0 prend le niveau courant au lieu du niveau retardé ([correctif amont](https://github.com/statsmodels/statsmodels/pull/10807)). Le rang reste 0. C'est la seule ligne d'ordre 1 ; les autres ne changent pas. Résultat in-sample, indicatif (475 semaines).

## Point mort DE 5y — jour

### Engle-Granger (H0 : pas de cointégration)

| système | période | n | t EG | p EG | β (bp de be par +1 % de prix) |
|---|---|---|---|---|---|
| Brent | 2018-04-16 → 2026-11-27 | 2184 | -3.70 | 0.019 | brent 1.92 |
| TTF | 2018-04-16 → 2026-11-27 | 2184 | -3.62 | 0.023 | ttf 0.76 |
| Brent + TTF | 2018-04-16 → 2026-11-27 | 2184 | -3.26 | 0.149 | brent 0.90, ttf 0.50 |

### Johansen (trace)

| système | lags VAR (AIC) | trace r=0 | cv95 r=0 | trace r≤1 | cv95 r≤1 | rang (95 %) |
|---|---|---|---|---|---|---|
| Brent | 3 | 19.88 | 15.49 | 2.14 | 3.84 | 1 |
| TTF | 10 | 12.53 | 15.49 | 1.30 | 3.84 | 0 |
| Brent + TTF | 5 | 33.83 | 29.80 | 14.15 | 15.49 | 1 |

## Point mort DE 5y — hebdo

### Engle-Granger (H0 : pas de cointégration)

| système | période | n | t EG | p EG | β (bp de be par +1 % de prix) |
|---|---|---|---|---|---|
| Brent (n=450 < 500 : indicatif) | 2018-04-20 → 2026-11-27 | 450 | -3.62 | 0.023 | brent 1.93 |
| TTF (n=450 < 500 : indicatif) | 2018-04-20 → 2026-11-27 | 450 | -3.71 | 0.018 | ttf 0.76 |
| Brent + TTF (n=450 < 500 : indicatif) | 2018-04-20 → 2026-11-27 | 450 | -3.43 | 0.106 | brent 0.91, ttf 0.50 |

### Johansen (trace)

| système | lags VAR (AIC) | trace r=0 | cv95 r=0 | trace r≤1 | cv95 r≤1 | rang (95 %) |
|---|---|---|---|---|---|---|
| Brent (n=450 < 500 : indicatif) | 4 | 25.02 | 15.49 | 2.16 | 3.84 | 1 |
| TTF (n=450 < 500 : indicatif) | 3 | 13.38 | 15.49 | 1.09 | 3.84 | 0 |
| Brent + TTF (n=450 < 500 : indicatif) | 2 | 36.45 | 29.80 | 13.85 | 15.49 | 1 |

## Granger : Δlog commodité → Δbe

Régression Δbe ~ constante + p lags de Δbe + p lags de Δlog prix (p par AIC sur le VAR bivarié). p F = test F classique ; p HAC = Wald avec erreurs Newey-West (p lags). Σ coef = somme des coefficients des lags du prix (bp de be pour +1 % cumulé).

### DE 10y — jour

| commodité | lags | n | F | p F | p HAC | Σ coef |
|---|---|---|---|---|---|---|
| Brent | 4 | 2976 | 43.637 | <0.001 | <0.001 | 0.307 |
| TTF | 5 | 2271 | 6.319 | <0.001 | 0.008 | 0.115 |
| Blé | 4 | 2976 | 5.535 | <0.001 | 0.060 | 0.189 |
| Cuivre | 3 | 2977 | 13.359 | <0.001 | <0.001 | 0.412 |
| Or | 1 | 2979 | 0.107 | 0.744 | 0.770 | 0.018 |
| EURUSD | 4 | 2976 | 1.753 | 0.136 | 0.304 | 0.088 |
| TTF (brut) | 5 | 2271 | 8.314 | <0.001 | 0.005 | 0.122 |

### DE 10y — hebdo

| commodité | lags | n | F | p F | p HAC | Σ coef |
|---|---|---|---|---|---|---|
| Brent | 1 | 620 | 10.547 | 0.001 | 0.017 | 0.157 |
| TTF | 1 | 473 | 0.765 | 0.382 | 0.466 | 0.028 |
| Blé | 1 | 620 | 0.875 | 0.350 | 0.287 | 0.059 |
| Cuivre | 1 | 620 | 7.508 | 0.006 | 0.009 | 0.234 |
| Or | 1 | 620 | 1.982 | 0.160 | 0.196 | 0.173 |
| EURUSD | 1 | 620 | 0.005 | 0.946 | 0.954 | -0.018 |
| TTF (brut) | 1 | 473 | 1.216 | 0.271 | 0.359 | 0.032 |

### DE 5y — jour

| commodité | lags | n | F | p F | p HAC | Σ coef |
|---|---|---|---|---|---|---|
| Brent | 2 | 2156 | 77.929 | <0.001 | <0.001 | 0.342 |
| TTF | 5 | 2153 | 9.308 | <0.001 | 0.001 | 0.193 |
| Blé | 2 | 2156 | 18.988 | <0.001 | <0.001 | 0.374 |
| Cuivre | 3 | 2155 | 10.332 | <0.001 | <0.001 | 0.536 |
| Or | 1 | 2157 | 0.045 | 0.832 | 0.854 | 0.017 |
| EURUSD | 1 | 2157 | 0.017 | 0.896 | 0.921 | -0.025 |
| TTF (brut) | 5 | 2153 | 11.919 | <0.001 | 0.002 | 0.207 |

### DE 5y — hebdo

| commodité | lags | n | F | p F | p HAC | Σ coef |
|---|---|---|---|---|---|---|
| Brent | 1 | 448 | 4.130 | 0.043 | 0.119 | 0.150 |
| TTF | 2 | 447 | 2.952 | 0.053 | 0.040 | -0.050 |
| Blé | 1 | 448 | 2.007 | 0.157 | 0.107 | 0.132 |
| Cuivre | 1 | 448 | 12.379 | <0.001 | 0.001 | 0.450 |
| Or | 1 | 448 | 3.221 | 0.073 | 0.061 | 0.332 |
| EURUSD | 1 | 448 | 0.058 | 0.809 | 0.833 | -0.107 |
| TTF (brut) | 2 | 447 | 3.558 | 0.029 | 0.023 | -0.033 |

## Exclusions et remarques

- Aucune série exclue en journalier (toutes ≥ 500 obs après `dropna()`).
- En hebdo, les systèmes avec TTF (depuis 2017-10) et le 5y (depuis 2018-04) ont < 500 semaines : conservés comme recoupement, marqués « indicatif ».
- Les points morts sont jugés I(1) ou proches (voir `descriptive.md`) ; une cointégration avec les log-prix ne dit rien du sens de causalité et est sensible aux ruptures (2021-2022).
