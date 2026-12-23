<!-- target=be_10y mlag=1 -->
# Interprétation v2 — cible `be_10y` (market_lag=1)

> **À recalculer (2026-12-23).** Chiffres d'avant la correction de la courbe nominale Bundesbank, un taux annuel lu comme continu : point mort trop haut de z − ln(1+z), soit, en médiane annuelle, moins de 0,3 bp de 2015 à 2021 et 2,4 à 5 bp depuis 2023. Les données de marché, macro et FRED nécessaires manquaient pour les refaire. Le Δ de cette erreur est petit (10y : σ 0,08 bp par jour, 0,18 par semaine, contre 3,2 et 7,0 pour le point mort), mais l'effet sur ces résultats n'a pas été mesuré. Détail : `docs/assumptions.md`, « Point mort (breakeven) ».

Panel : panel.parquet modifié 2026-11-30 21:38, 2015-01-02 → 2026-11-27, 90 col..

## Vitesse de correction (ECM)

ECM direct : y(t,h) = c + α_h·ECT(t) + Δ retardés, ECT = L − a − b·100·log Brent, (a, b) par MCO sur les seules lignes de train. α_h = part de l'écart corrigée en h pas. Demi-vie (jours ouvrés) = h·ln 0,5 / ln(1 + α_h). Pool = tout l'échantillon avant le hold-out ; walk-forward = médiane [min, max] sur les 24 réestimations mensuelles.

| horizon | modèle | α_h (pool) | b (bp par +1 % Brent) | demi-vie (j) | α_h walk-forward | RMSE/RW | DM p | MCS |
|---|---|---|---|---|---|---|---|---|
| 1 | ecm | -0.0050 | 1.461 | 139 | -0.0049 [-0.0051, -0.0042] | 1.005 | 0.082 | oui |
| 1 | ecm_ttf | -0.0068 | 0.906 | 102 | -0.0068 [-0.0070, -0.0063] | 1.005 | 0.074 | oui |
| 5 | ecm | -0.0234 | 1.461 | 147 | -0.0228 [-0.0240, -0.0192] | 1.012 | 0.016 | oui |
| 5 | ecm_ttf | -0.0321 | 0.908 | 106 | -0.0318 [-0.0331, -0.0285] | 1.014 | 0.012 | oui |
| 21 | ecm | -0.0610 | 1.462 | 231 | -0.0610 [-0.0653, -0.0530] | 1.038 | 0.020 | oui |
| 21 | ecm_ttf | -0.1008 | 0.918 | 137 | -0.1020 [-0.1076, -0.0943] | 1.050 | 0.023 | oui |
| 1w | ecm | -0.0173 | 1.473 | 199 | -0.0171 [-0.0182, -0.0151] | 1.029 | 0.048 | oui |
| 1w | ecm_ttf | -0.0286 | 0.899 | 119 | -0.0286 [-0.0298, -0.0267] | 1.034 | 0.038 | oui |

VECM (rang 1, constante dans la relation) — α du point mort (par pas), médiane walk-forward : 1 -0.0038 (Brent +0.0062, β 1.950), 1w -0.0091 (Brent +0.0253, β 2.129), 21 -0.0034 (Brent +0.0058, β 1.981), 5 -0.0034 (Brent +0.0059, β 1.973).

## Importance par permutation — meilleur modèle non linéaire

Modèle ajusté sur le pool avant hold-out (hyperparamètres retenus), permutation sur le hold-out (10 répétitions), hausse de MSE en bp².

- **1** — lgbm_tuned (RMSE/RW 0.995) : `tgt_dbe_l2` +0.034, `mkt_copper_r5` +0.024, `us_be5y_d1` +0.022, `tgt_dbe_l6` +0.022, `us_be10y_d1` +0.018, `mkt_copper_r21` +0.017, `mkt_ttf_r5` +0.015, `mkt_copper_dev_ma20` +0.010
- **5** — lgbm (RMSE/RW 1.003) : `ctl_de_nom5y_d21` +0.346, `surp_esi_ea_ewm` +0.179, `ctl_vix_l1_d5` +0.179, `mkt_wheat_r21` +0.161, `mkt_copper_dev_ma20` +0.129, `mkt_copper_r21` +0.102, `surp_hicp_ea_final_energy_ewm` +0.100, `mkt_wheat_dev_ma20` +0.093
- **21** — lgbm_tuned (RMSE/RW 1.032) : `surp_hicp_ea_final_energy_ewm` +1.728, `surp_bcs_cons_price_exp_ea_ewm` +1.270, `surp_hicp_ea_final_headline_ewm` +1.198, `surp_us_cpi_headline_mom_ewm` +0.943, `tgt_dev_ma20` +0.914, `surp_us_cpi_core_mom_ewm` +0.751, `ctl_vix_l1_lvl` +0.539, `mkt_wheat_dev_ma20` +0.462
- **1w** — et (RMSE/RW 1.004) : `cal_month_02` +0.181, `ctl_de_nom5y_d21` +0.161, `ctl_de_nom10y_d21` +0.146, `cal_month_03` +0.138, `tgt_dbe_l9` +0.060, `ctl_de_nom5y_d1` +0.039, `us_be5y_d1` +0.034, `mkt_ttf_r1` +0.028

Figure : `reports/ml/forecast_vs_actual_h21_v2_be_10y.png` (meilleur modèle hors RW à h = 21 : ar, plus l'ECM).
Tableaux : `reports/ml/importance_perm_v2_be_10y.csv`, `reports/ml/ecm_params_v2_be_10y.csv`.
<!-- target=be_ns_10y mlag=1 -->
# Interprétation v2 — cible `be_ns_10y` (market_lag=1)

Panel : panel.parquet modifié 2026-11-30 21:38, 2015-01-02 → 2026-11-27, 90 col..

## Vitesse de correction (ECM)

ECM direct : y(t,h) = c + α_h·ECT(t) + Δ retardés, ECT = L − a − b·100·log Brent, (a, b) par MCO sur les seules lignes de train. α_h = part de l'écart corrigée en h pas. Demi-vie (jours ouvrés) = h·ln 0,5 / ln(1 + α_h). Pool = tout l'échantillon avant le hold-out ; walk-forward = médiane [min, max] sur les 24 réestimations mensuelles.

| horizon | modèle | α_h (pool) | b (bp par +1 % Brent) | demi-vie (j) | α_h walk-forward | RMSE/RW | DM p | MCS |
|---|---|---|---|---|---|---|---|---|
| 1 | ecm | -0.0042 | 1.478 | 163 | -0.0042 [-0.0044, -0.0036] | 1.005 | 0.087 | oui |
| 1 | ecm_ttf | -0.0065 | 0.893 | 107 | -0.0065 [-0.0068, -0.0062] | 1.005 | 0.069 | oui |
| 5 | ecm | -0.0206 | 1.478 | 167 | -0.0204 [-0.0213, -0.0171] | 1.011 | 0.037 | oui |
| 5 | ecm_ttf | -0.0315 | 0.895 | 108 | -0.0316 [-0.0327, -0.0289] | 1.015 | 0.025 | oui |
| 21 | ecm | -0.0505 | 1.479 | 281 | -0.0510 [-0.0552, -0.0450] | 1.036 | 0.027 | oui |
| 21 | ecm_ttf | -0.0974 | 0.905 | 142 | -0.0995 [-0.1050, -0.0944] | 1.052 | 0.038 | oui |
| 1w | ecm | -0.0153 | 1.489 | 225 | -0.0153 [-0.0162, -0.0135] | 1.025 | 0.078 | oui |
| 1w | ecm_ttf | -0.0291 | 0.882 | 117 | -0.0291 [-0.0303, -0.0278] | 1.032 | 0.053 | oui |

VECM (rang 1, constante dans la relation) — α du point mort (par pas), médiane walk-forward : 1 -0.0032 (Brent +0.0061, β 2.022), 1w -0.0121 (Brent +0.0224, β 2.122), 21 -0.0027 (Brent +0.0057, β 2.072), 5 -0.0031 (Brent +0.0057, β 2.010).

## Importance par permutation — meilleur modèle non linéaire

Modèle ajusté sur le pool avant hold-out (hyperparamètres retenus), permutation sur le hold-out (10 répétitions), hausse de MSE en bp².

- **1** — lgbm_tuned (RMSE/RW 0.997) : `tgt_dbe_l5` +0.030, `tgt_dbe_l6` +0.021, `tgt_dbe_l2` +0.017, `us_be10y_d1` +0.013, `mkt_copper_r21` +0.012, `ctl_vix_l1_d21` +0.012, `mkt_copper_r5` +0.010, `us_be5y_d5` +0.010
- **5** — lgbm_tuned (RMSE/RW 1.003) : `ctl_de_nom5y_d21` +0.212, `ctl_vix_l1_d5` +0.197, `mkt_copper_r21` +0.135, `mkt_wheat_r21` +0.134, `surp_esi_ea_ewm` +0.090, `tgt_dbe_l6` +0.079, `ctl_vix_l1_lvl` +0.076, `mkt_wheat_dev_ma20` +0.059
- **21** — lgbm_tuned (RMSE/RW 1.044) : `ctl_vix_l1_lvl` +1.043, `surp_hicp_ea_final_energy_ewm` +0.941, `surp_us_cpi_headline_mom_ewm` +0.825, `surp_hicp_ea_final_headline_ewm` +0.741, `tgt_dev_ma60` +0.732, `tgt_dev_ma20` +0.621, `ctl_de_nom5y_d5` +0.374, `surp_bcs_cons_price_exp_ea_ewm` +0.359
- **1w** — et (RMSE/RW 1.005) : `ctl_de_nom10y_d5` +0.020, `ctl_de_nom5y_d5` +0.016, `mkt_wheat_r21` +0.016, `ctl_lp_eurusd_ny_l1_d5` +0.010, `us_be5y_d1` +0.010, `ctl_de_nom10y_d1` +0.009, `mkt_brent_r5` +0.009, `ctl_de_nom5y_d21` +0.006

Figure : `reports/ml/forecast_vs_actual_h21_v2_be_ns_10y.png` (meilleur modèle hors RW à h = 21 : msar, plus l'ECM).
Tableaux : `reports/ml/importance_perm_v2_be_ns_10y.csv`, `reports/ml/ecm_params_v2_be_ns_10y.csv`.
