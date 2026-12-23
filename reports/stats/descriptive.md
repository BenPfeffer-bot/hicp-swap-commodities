# Statistiques descriptives et stationnarité

Panel : 2015-01-02 → 2026-11-27 (jours ouvrés TARGET). Δbe en bp, rendements log en %. TTF winsorisé au 1/99 % sauf mention « brut ».

## ADF / KPSS (niveaux et Δ, journalier)

ADF : H0 racine unitaire (lags par AIC). KPSS : H0 stationnarité (constante). Verdict « I(0) » si ADF rejette et KPSS ne rejette pas à 5 %.

| série | forme | n | ADF | p ADF | KPSS | p KPSS | verdict (5 %) |
|---|---|---|---|---|---|---|---|
| be_10y | niveau | 3015 | -1.733 | 0.414 | 5.430 | <0.01 | racine unitaire |
| be_10y | Δ | 2980 | -27.830 | <0.001 | 0.074 | >0.10 | I(0) |
| be_5y | niveau | 2184 | -1.495 | 0.536 | 3.347 | <0.01 | racine unitaire |
| be_5y | Δ | 2158 | -43.567 | <0.001 | 0.100 | >0.10 | I(0) |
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
| dbe_10y | bp | 2980 | 0.043 | 3.221 | -9.162 | 8.831 | – |
| dbe_5y | bp | 2158 | 0.044 | 4.079 | -11.021 | 11.813 | – |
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
| 10y | avant 2021 | Brent | 0.133 | – | 0.346 | 0.744 | 1493 |
| 10y | avant 2021 | TTF | 0.024 | 0.020 | 0.117 | 0.849 | 789 |
| 10y | avant 2021 | Blé | -0.021 | – | 0.031 | -0.227 | 1493 |
| 10y | avant 2021 | Cuivre | 0.087 | – | 0.243 | 0.403 | 1493 |
| 10y | avant 2021 | Or | -0.070 | – | -0.036 | -0.598 | 1493 |
| 10y | avant 2021 | EURUSD | -0.006 | – | 0.020 | 0.232 | 1493 |
| 10y | 2021-2023 | Brent | 0.102 | – | 0.273 | 0.740 | 751 |
| 10y | 2021-2023 | TTF | 0.142 | 0.170 | 0.070 | 0.542 | 751 |
| 10y | 2021-2023 | Blé | 0.037 | – | 0.080 | 0.310 | 751 |
| 10y | 2021-2023 | Cuivre | -0.014 | – | 0.214 | -0.312 | 751 |
| 10y | 2021-2023 | Or | 0.097 | – | 0.099 | 0.312 | 751 |
| 10y | 2021-2023 | EURUSD | -0.106 | – | -0.044 | -0.853 | 751 |
| 10y | après 2023 | Brent | 0.180 | – | 0.563 | 0.875 | 736 |
| 10y | après 2023 | TTF | 0.209 | 0.221 | 0.275 | 0.534 | 736 |
| 10y | après 2023 | Blé | 0.051 | – | 0.126 | 0.796 | 736 |
| 10y | après 2023 | Cuivre | 0.086 | – | 0.120 | 0.469 | 736 |
| 10y | après 2023 | Or | -0.057 | – | -0.035 | 0.129 | 736 |
| 10y | après 2023 | EURUSD | -0.142 | – | -0.040 | -0.006 | 736 |
| 5y | avant 2021 | Brent | 0.193 | – | 0.522 | 0.893 | 671 |
| 5y | avant 2021 | TTF | 0.014 | 0.009 | 0.095 | 0.846 | 671 |
| 5y | avant 2021 | Blé | 0.025 | – | 0.055 | -0.238 | 671 |
| 5y | avant 2021 | Cuivre | 0.152 | – | 0.423 | 0.380 | 671 |
| 5y | avant 2021 | Or | -0.054 | – | 0.092 | -0.764 | 671 |
| 5y | avant 2021 | EURUSD | 0.094 | – | 0.264 | 0.378 | 671 |
| 5y | 2021-2023 | Brent | 0.124 | – | 0.298 | 0.844 | 751 |
| 5y | 2021-2023 | TTF | 0.137 | 0.160 | 0.149 | 0.704 | 751 |
| 5y | 2021-2023 | Blé | 0.044 | – | 0.096 | 0.519 | 751 |
| 5y | 2021-2023 | Cuivre | -0.017 | – | 0.177 | -0.258 | 751 |
| 5y | 2021-2023 | Or | 0.073 | – | 0.092 | 0.133 | 751 |
| 5y | 2021-2023 | EURUSD | -0.100 | – | -0.063 | -0.861 | 751 |
| 5y | après 2023 | Brent | 0.194 | – | 0.639 | 0.885 | 736 |
| 5y | après 2023 | TTF | 0.227 | 0.246 | 0.336 | 0.666 | 736 |
| 5y | après 2023 | Blé | 0.049 | – | 0.154 | 0.778 | 736 |
| 5y | après 2023 | Cuivre | 0.062 | – | 0.042 | 0.629 | 736 |
| 5y | après 2023 | Or | -0.063 | – | -0.090 | 0.345 | 736 |
| 5y | après 2023 | EURUSD | -0.158 | – | -0.105 | 0.141 | 736 |

Figures : `rolling_corr_changes.png` (Δ, journalier et hebdo), `rolling_corr_levels.png` (niveaux), `breakeven_levels.png`.
