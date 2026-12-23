# Statistiques descriptives et stationnarité

> **À recalculer (2026-12-23).** Chiffres d'avant la correction de la courbe nominale Bundesbank, un taux annuel lu comme continu : point mort trop haut de z − ln(1+z), soit, en médiane annuelle, moins de 0,3 bp de 2015 à 2021 et 2,4 à 5 bp depuis 2023. Les données de marché, macro et FRED nécessaires manquaient pour les refaire. Le Δ de cette erreur est petit (10y : σ 0,08 bp par jour, 0,18 par semaine, contre 3,2 et 7,0 pour le point mort), mais l'effet sur ces résultats n'a pas été mesuré. Détail : `docs/assumptions.md`, « Point mort (breakeven) ».

Panel : 2015-01-02 → 2026-11-27 (jours ouvrés TARGET). Δbe en bp, rendements log en %. TTF winsorisé au 1/99 % sauf mention « brut ».

## ADF / KPSS (niveaux et Δ, journalier)

ADF : H0 racine unitaire (lags par AIC). KPSS : H0 stationnarité (constante). Verdict « I(0) » si ADF rejette et KPSS ne rejette pas à 5 %.

| série | forme | n | ADF | p ADF | KPSS | p KPSS | verdict (5 %) |
|---|---|---|---|---|---|---|---|
| be_10y | niveau | 3015 | -1.696 | 0.433 | 5.556 | <0.01 | racine unitaire |
| be_10y | Δ | 2980 | -27.825 | <0.001 | 0.071 | >0.10 | I(0) |
| be_5y | niveau | 2184 | -1.486 | 0.540 | 3.445 | <0.01 | racine unitaire |
| be_5y | Δ | 2158 | -43.695 | <0.001 | 0.099 | >0.10 | I(0) |
| lp_brent | niveau | 3049 | -3.186 | 0.021 | 3.956 | <0.01 | ambigu |
| lp_brent | Δ | 3048 | -9.028 | <0.001 | 0.026 | >0.10 | I(0) |
| lp_ttf | niveau | 2329 | -1.389 | 0.588 | 2.679 | <0.01 | racine unitaire |
| lp_ttf | Δ | 2328 | -23.096 | <0.001 | 0.090 | >0.10 | I(0) |
| lp_wheat | niveau | 3049 | -2.563 | 0.101 | 3.708 | <0.01 | racine unitaire |
| lp_wheat | Δ | 3048 | -53.550 | <0.001 | 0.044 | >0.10 | I(0) |
| lp_copper | niveau | 3049 | -0.921 | 0.781 | 7.577 | <0.01 | racine unitaire |
| lp_copper | Δ | 3048 | -57.439 | <0.001 | 0.070 | >0.10 | I(0) |
| lp_gold | niveau | 3049 | 0.219 | 0.973 | 7.909 | <0.01 | racine unitaire |
| lp_gold | Δ | 3048 | -22.872 | <0.001 | 0.149 | >0.10 | I(0) |
| lp_eurusd | niveau | 3049 | -3.132 | 0.024 | 0.586 | 0.024 | ambigu |
| lp_eurusd | Δ | 3048 | -18.937 | <0.001 | 0.046 | >0.10 | I(0) |

## Distribution des variations journalières

| série (jour) | unité | n | moyenne | σ | p1 | p99 | |x|>10 % (rend.) |
|---|---|---|---|---|---|---|---|
| dbe_10y | bp | 2980 | 0.044 | 3.250 | -9.227 | 9.112 | – |
| dbe_5y | bp | 2158 | 0.046 | 4.118 | -11.094 | 11.821 | – |
| r_brent | % | 3049 | 0.017 | 3.157 | -7.287 | 7.438 | 28 |
| r_ttf | % | 2328 | 0.065 | 4.963 | -13.141 | 16.179 | 114 |
| r_wheat | % | 3049 | 0.000 | 1.931 | -4.260 | 5.467 | 3 |
| r_copper | % | 3049 | 0.022 | 1.523 | -4.010 | 3.618 | 2 |
| r_gold | % | 3049 | 0.037 | 1.060 | -2.920 | 2.850 | 1 |
| r_eurusd | % | 3049 | -0.003 | 0.489 | -1.267 | 1.280 | 0 |

## Corrélations par sous-période (Δ journalier, Δ hebdo W-FRI, niveaux)

Rapportées par sous-période, sans agrégat unique (corrélations instables). Les corrélations en niveau portent sur des séries I(1) : indicatives seulement.

| tenor | période | commodité | Δ jour | Δ jour (TTF brut) | Δ hebdo | niveau (be vs log-prix) | n jours |
|---|---|---|---|---|---|---|---|
| 10y | avant 2021 | Brent | 0.131 | – | 0.347 | 0.744 | 1493 |
| 10y | avant 2021 | TTF | 0.024 | 0.019 | 0.116 | 0.849 | 789 |
| 10y | avant 2021 | Blé | -0.021 | – | 0.031 | -0.226 | 1493 |
| 10y | avant 2021 | Cuivre | 0.087 | – | 0.245 | 0.404 | 1493 |
| 10y | avant 2021 | Or | -0.072 | – | -0.037 | -0.597 | 1493 |
| 10y | avant 2021 | EURUSD | -0.004 | – | 0.019 | 0.233 | 1493 |
| 10y | 2021-2023 | Brent | 0.101 | – | 0.272 | 0.730 | 751 |
| 10y | 2021-2023 | TTF | 0.143 | 0.170 | 0.069 | 0.529 | 751 |
| 10y | 2021-2023 | Blé | 0.036 | – | 0.082 | 0.292 | 751 |
| 10y | 2021-2023 | Cuivre | -0.014 | – | 0.210 | -0.323 | 751 |
| 10y | 2021-2023 | Or | 0.094 | – | 0.092 | 0.319 | 751 |
| 10y | 2021-2023 | EURUSD | -0.109 | – | -0.049 | -0.854 | 751 |
| 10y | après 2023 | Brent | 0.178 | – | 0.560 | 0.876 | 736 |
| 10y | après 2023 | TTF | 0.206 | 0.219 | 0.270 | 0.558 | 736 |
| 10y | après 2023 | Blé | 0.050 | – | 0.126 | 0.798 | 736 |
| 10y | après 2023 | Cuivre | 0.089 | – | 0.126 | 0.508 | 736 |
| 10y | après 2023 | Or | -0.059 | – | -0.039 | 0.172 | 736 |
| 10y | après 2023 | EURUSD | -0.143 | – | -0.034 | 0.027 | 736 |
| 5y | avant 2021 | Brent | 0.188 | – | 0.527 | 0.893 | 671 |
| 5y | avant 2021 | TTF | 0.013 | 0.008 | 0.093 | 0.846 | 671 |
| 5y | avant 2021 | Blé | 0.028 | – | 0.053 | -0.238 | 671 |
| 5y | avant 2021 | Cuivre | 0.149 | – | 0.428 | 0.381 | 671 |
| 5y | avant 2021 | Or | -0.053 | – | 0.095 | -0.763 | 671 |
| 5y | avant 2021 | EURUSD | 0.098 | – | 0.266 | 0.379 | 671 |
| 5y | 2021-2023 | Brent | 0.123 | – | 0.297 | 0.838 | 751 |
| 5y | 2021-2023 | TTF | 0.138 | 0.160 | 0.149 | 0.694 | 751 |
| 5y | 2021-2023 | Blé | 0.042 | – | 0.097 | 0.504 | 751 |
| 5y | 2021-2023 | Cuivre | -0.016 | – | 0.175 | -0.268 | 751 |
| 5y | 2021-2023 | Or | 0.071 | – | 0.086 | 0.144 | 751 |
| 5y | 2021-2023 | EURUSD | -0.102 | – | -0.066 | -0.866 | 751 |
| 5y | après 2023 | Brent | 0.192 | – | 0.636 | 0.884 | 736 |
| 5y | après 2023 | TTF | 0.227 | 0.245 | 0.333 | 0.670 | 736 |
| 5y | après 2023 | Blé | 0.050 | – | 0.153 | 0.779 | 736 |
| 5y | après 2023 | Cuivre | 0.064 | – | 0.047 | 0.635 | 736 |
| 5y | après 2023 | Or | -0.066 | – | -0.095 | 0.349 | 736 |
| 5y | après 2023 | EURUSD | -0.160 | – | -0.101 | 0.144 | 736 |

Figures : `rolling_corr_changes.png` (Δ, journalier et hebdo), `rolling_corr_levels.png` (niveaux), `breakeven_levels.png`.
