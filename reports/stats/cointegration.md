# Cointégration et causalité de Granger

> **À recalculer (2026-12-23).** Chiffres d'avant la correction de la courbe nominale Bundesbank, un taux annuel lu comme continu : point mort trop haut de z − ln(1+z), soit, en médiane annuelle, moins de 0,3 bp de 2015 à 2021 et 2,4 à 5 bp depuis 2023. Les données de marché, macro et FRED nécessaires manquaient pour les refaire. Le Δ de cette erreur est petit (10y : σ 0,08 bp par jour, 0,18 par semaine, contre 3,2 et 7,0 pour le point mort), mais l'effet sur ces résultats n'a pas été mesuré. Détail : `docs/assumptions.md`, « Point mort (breakeven) ».

Point mort en %, log-prix ; lags choisis par AIC sur un VAR en niveaux (max 10 en journalier, 8 en hebdo). Johansen : constante non restreinte (det_order=0), k_ar_diff = p − 1, trace à 95 %.

## Point mort DE 10y — jour

### Engle-Granger (H0 : pas de cointégration)

| système | période | n | t EG | p EG | β (bp de be par +1 % de prix) |
|---|---|---|---|---|---|
| Brent | 2015-01-02 → 2026-11-27 | 3015 | -4.06 | 0.006 | brent 1.46 |
| TTF | 2017-10-23 → 2026-11-27 | 2303 | -3.02 | 0.107 | ttf 0.58 |
| Brent + TTF | 2017-10-23 → 2026-11-27 | 2303 | -2.70 | 0.380 | brent 0.82, ttf 0.35 |

### Johansen (trace)

| système | lags VAR (AIC) | trace r=0 | cv95 r=0 | trace r≤1 | cv95 r≤1 | rang (95 %) |
|---|---|---|---|---|---|---|
| Brent | 5 | 23.91 | 15.49 | 3.29 | 3.84 | 1 |
| TTF | 7 | 10.19 | 15.49 | 1.35 | 3.84 | 0 |
| Brent + TTF | 5 | 31.73 | 29.80 | 11.17 | 15.49 | 1 |

## Point mort DE 10y — hebdo

### Engle-Granger (H0 : pas de cointégration)

| système | période | n | t EG | p EG | β (bp de be par +1 % de prix) |
|---|---|---|---|---|---|
| Brent | 2015-01-02 → 2026-11-27 | 622 | -4.03 | 0.007 | brent 1.46 |
| TTF (n=475 < 500 : indicatif) | 2017-10-27 → 2026-11-27 | 475 | -2.82 | 0.158 | ttf 0.59 |
| Brent + TTF (n=475 < 500 : indicatif) | 2017-10-27 → 2026-11-27 | 475 | -2.82 | 0.320 | brent 0.82, ttf 0.35 |

### Johansen (trace)

| système | lags VAR (AIC) | trace r=0 | cv95 r=0 | trace r≤1 | cv95 r≤1 | rang (95 %) |
|---|---|---|---|---|---|---|
| Brent | 2 | 24.27 | 15.49 | 3.04 | 3.84 | 1 |
| TTF (n=475 < 500 : indicatif) | 1 | 13.75 | 15.49 | 1.43 | 3.84 | 0 |
| Brent + TTF (n=475 < 500 : indicatif) | 2 | 35.06 | 29.80 | 11.12 | 15.49 | 1 |

## Point mort DE 5y — jour

### Engle-Granger (H0 : pas de cointégration)

| système | période | n | t EG | p EG | β (bp de be par +1 % de prix) |
|---|---|---|---|---|---|
| Brent | 2018-04-16 → 2026-11-27 | 2184 | -3.68 | 0.019 | brent 1.94 |
| TTF | 2018-04-16 → 2026-11-27 | 2184 | -3.58 | 0.026 | ttf 0.76 |
| Brent + TTF | 2018-04-16 → 2026-11-27 | 2184 | -3.23 | 0.158 | brent 0.92, ttf 0.50 |

### Johansen (trace)

| système | lags VAR (AIC) | trace r=0 | cv95 r=0 | trace r≤1 | cv95 r≤1 | rang (95 %) |
|---|---|---|---|---|---|---|
| Brent | 3 | 19.80 | 15.49 | 2.10 | 3.84 | 1 |
| TTF | 5 | 13.63 | 15.49 | 1.56 | 3.84 | 0 |
| Brent + TTF | 5 | 33.66 | 29.80 | 13.88 | 15.49 | 1 |

## Point mort DE 5y — hebdo

### Engle-Granger (H0 : pas de cointégration)

| système | période | n | t EG | p EG | β (bp de be par +1 % de prix) |
|---|---|---|---|---|---|
| Brent (n=450 < 500 : indicatif) | 2018-04-20 → 2026-11-27 | 450 | -3.61 | 0.024 | brent 1.95 |
| TTF (n=450 < 500 : indicatif) | 2018-04-20 → 2026-11-27 | 450 | -3.67 | 0.020 | ttf 0.77 |
| Brent + TTF (n=450 < 500 : indicatif) | 2018-04-20 → 2026-11-27 | 450 | -3.40 | 0.113 | brent 0.93, ttf 0.50 |

### Johansen (trace)

| système | lags VAR (AIC) | trace r=0 | cv95 r=0 | trace r≤1 | cv95 r≤1 | rang (95 %) |
|---|---|---|---|---|---|---|
| Brent (n=450 < 500 : indicatif) | 4 | 24.98 | 15.49 | 2.10 | 3.84 | 1 |
| TTF (n=450 < 500 : indicatif) | 3 | 13.21 | 15.49 | 1.07 | 3.84 | 0 |
| Brent + TTF (n=450 < 500 : indicatif) | 2 | 36.31 | 29.80 | 13.65 | 15.49 | 1 |

## Granger : Δlog commodité → Δbe

Régression Δbe ~ constante + p lags de Δbe + p lags de Δlog prix (p par AIC sur le VAR bivarié). p F = test F classique ; p HAC = Wald avec erreurs Newey-West (p lags). Σ coef = somme des coefficients des lags du prix (bp de be pour +1 % cumulé).

### DE 10y — jour

| commodité | lags | n | F | p F | p HAC | Σ coef |
|---|---|---|---|---|---|---|
| Brent | 4 | 2976 | 43.916 | <0.001 | <0.001 | 0.311 |
| TTF | 5 | 2271 | 6.187 | <0.001 | 0.009 | 0.115 |
| Blé | 4 | 2976 | 5.579 | <0.001 | 0.056 | 0.190 |
| Cuivre | 4 | 2976 | 9.937 | <0.001 | <0.001 | 0.445 |
| Or | 1 | 2979 | 0.028 | 0.868 | 0.882 | 0.009 |
| EURUSD | 4 | 2976 | 1.721 | 0.142 | 0.310 | 0.096 |
| TTF (brut) | 5 | 2271 | 8.172 | <0.001 | 0.005 | 0.122 |

### DE 10y — hebdo

| commodité | lags | n | F | p F | p HAC | Σ coef |
|---|---|---|---|---|---|---|
| Brent | 1 | 620 | 10.742 | 0.001 | 0.016 | 0.160 |
| TTF | 1 | 473 | 0.802 | 0.371 | 0.454 | 0.029 |
| Blé | 1 | 620 | 0.841 | 0.360 | 0.300 | 0.058 |
| Cuivre | 1 | 620 | 7.401 | 0.007 | 0.009 | 0.234 |
| Or | 1 | 620 | 1.906 | 0.168 | 0.206 | 0.171 |
| EURUSD | 1 | 620 | 0.001 | 0.972 | 0.976 | -0.009 |
| TTF (brut) | 1 | 473 | 1.254 | 0.263 | 0.351 | 0.032 |

### DE 5y — jour

| commodité | lags | n | F | p F | p HAC | Σ coef |
|---|---|---|---|---|---|---|
| Brent | 2 | 2156 | 78.457 | <0.001 | <0.001 | 0.350 |
| TTF | 5 | 2153 | 9.177 | <0.001 | 0.001 | 0.194 |
| Blé | 2 | 2156 | 18.852 | <0.001 | <0.001 | 0.376 |
| Cuivre | 3 | 2155 | 9.969 | <0.001 | <0.001 | 0.532 |
| Or | 1 | 2157 | 0.004 | 0.950 | 0.957 | 0.005 |
| EURUSD | 1 | 2157 | 0.018 | 0.892 | 0.918 | -0.027 |
| TTF (brut) | 5 | 2153 | 11.779 | <0.001 | 0.003 | 0.209 |

### DE 5y — hebdo

| commodité | lags | n | F | p F | p HAC | Σ coef |
|---|---|---|---|---|---|---|
| Brent | 1 | 448 | 4.334 | 0.038 | 0.108 | 0.155 |
| TTF | 2 | 447 | 3.052 | 0.048 | 0.036 | -0.051 |
| Blé | 1 | 448 | 1.946 | 0.164 | 0.113 | 0.131 |
| Cuivre | 1 | 448 | 12.175 | <0.001 | 0.001 | 0.449 |
| Or | 1 | 448 | 3.174 | 0.075 | 0.064 | 0.331 |
| EURUSD | 1 | 448 | 0.053 | 0.818 | 0.840 | -0.103 |
| TTF (brut) | 2 | 447 | 3.641 | 0.027 | 0.021 | -0.034 |

## Exclusions et remarques

- Aucune série exclue en journalier (toutes ≥ 500 obs après `dropna()`).
- En hebdo, les systèmes avec TTF (depuis 2017-10) et le 5y (depuis 2018-04) ont < 500 semaines : conservés comme recoupement, marqués « indicatif ».
- Les points morts sont jugés I(1) ou proches (voir `descriptive.md`) ; une cointégration avec les log-prix ne dit rien du sens de causalité et est sensible aux ruptures (2021-2022).
