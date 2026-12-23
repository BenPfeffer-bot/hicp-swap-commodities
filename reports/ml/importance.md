# Interprétation — cible `be_10y`

> **À recalculer (2026-12-23).** Chiffres d'avant la correction de la courbe nominale Bundesbank, un taux annuel lu comme continu : point mort trop haut de z − ln(1+z), soit, en médiane annuelle, moins de 0,3 bp de 2015 à 2021 et 2,4 à 5 bp depuis 2023. Les données de marché, macro et FRED nécessaires manquaient pour les refaire. Le Δ de cette erreur est petit (10y : σ 0,08 bp par jour, 0,18 par semaine, contre 3,2 et 7,0 pour le point mort), mais l'effet sur ces résultats n'a pas été mesuré. Détail : `docs/assumptions.md`, « Point mort (breakeven) ».

Modèles ajustés sur tout le pool de tuning (t + h < début du hold-out) avec les hyperparamètres retenus. Coefficients ridge/lasso = coefficients sur features standardisées (bp de Δcible par écart-type). Importance LightGBM = hausse de MSE (bp²) quand la feature est permutée sur le hold-out (10 répétitions, modèle jamais réestimé sur le test).

## h = 1

**ridge** ({'alpha': 1000.0}, 78 coefficients non nuls) : `us_be10y_d1` +0.347, `mkt_brent_fut_r1` +0.263, `us_be5y_d1` +0.255, `us_be10y_d5` +0.195, `mkt_brent_r1` +0.177, `us_be5y_d5` +0.160, `tgt_dbe_l2` -0.150, `tgt_dev_ma20` -0.148, `mkt_wti_r1` +0.139, `us_be10y_d21` +0.123, `tgt_chg_5d` -0.115, `surp_ecb_dfr_decision_ewm` +0.112

**lasso** ({'c': 0.046415888336127774}, 9 coefficients non nuls) : `us_be10y_d1` +0.500, `mkt_brent_fut_r1` +0.458, `us_be5y_d1` +0.209, `us_be10y_d5` +0.103, `mkt_brent_r1` +0.080, `us_be5y_d5` +0.060, `tgt_dbe_l2` -0.057, `tgt_dev_ma20` -0.053, `us_be10y_d21` +0.010

**LightGBM** permutation (MSE test du modèle fixe = 8.03 bp²) : `us_be10y_d1` +0.287, `us_be5y_d1` +0.227, `tgt_dev_ma20` +0.110, `mkt_brent_fut_r1` +0.105, `mkt_brent_r1` +0.094, `mkt_wti_r1` +0.049, `us_be5y_d21` +0.039, `tgt_chg_5d` +0.038, `tgt_dbe_l3` +0.033, `us_be10y_d5` +0.032, `tgt_dev_ma60` +0.026, `us_be5y_d5` +0.025

## h = 5

**ridge** ({'alpha': 3162.2776601683795}, 78 coefficients non nuls) : `us_be5y_d5` +0.352, `surp_ecb_dfr_decision_ewm` +0.338, `surp_bcs_cons_price_exp_ea_ewm` +0.333, `us_be10y_d1` +0.327, `us_be5y_d1` +0.327, `us_be10y_d5` +0.312, `tgt_dev_ma20` -0.255, `surp_bcs_ind_price_exp_ea_ewm` +0.246, `tgt_chg_5d` -0.233, `mkt_copper_r21` +0.215, `surp_us_cpi_core_mom_ewm` -0.199, `cal_month_04` +0.199

**lasso** ({'c': 0.1}, 5 coefficients non nuls) : `us_be5y_d1` +0.419, `us_be10y_d1` +0.318, `us_be5y_d5` +0.299, `mkt_brent_fut_r21` +0.046, `mkt_copper_r21` +0.032

**LightGBM** permutation (MSE test du modèle fixe = 33.83 bp²) : `mkt_copper_dev_ma20` +0.300, `us_be5y_d1` +0.281, `us_be10y_d1` +0.195, `us_be5y_d5` +0.176, `mkt_wheat_r21` +0.137, `surp_hicp_ea_final_energy_ewm` +0.118, `mkt_copper_r5` +0.115, `us_be10y_d5` +0.075, `mkt_brent_fut_r1` +0.074, `tgt_dev_ma60` +0.069, `mkt_wti_dev_ma20` +0.055, `mkt_copper_r21` +0.050

## h = 21

**ridge** ({'alpha': 10000.0}, 78 coefficients non nuls) : `mkt_brent_fut_r21` +0.419, `mkt_brent_r21` +0.378, `mkt_copper_r21` +0.341, `mkt_wti_r21` +0.301, `mkt_ttf_r21` +0.250, `mkt_brent_dev_ma20` +0.247, `mkt_brent_fut_dev_ma20` +0.238, `cal_month_03` +0.236, `mkt_wheat_dev_ma20` +0.223, `mkt_copper_dev_ma20` +0.221, `surp_bcs_ind_price_exp_ea_ewm` +0.208, `us_be5y_d1` +0.200

**lasso** ({'c': 0.21544346900318823}, 1 coefficients non nuls) : `mkt_brent_fut_r21` +0.717

**LightGBM** permutation (MSE test du modèle fixe = 153.85 bp²) : `surp_hicp_ea_final_headline_ewm` +2.391, `surp_hicp_ea_final_energy_ewm` +1.630, `tgt_dev_ma60` +1.160, `surp_bcs_cons_price_exp_ea_ewm` +1.083, `surp_us_cpi_headline_mom_ewm` +1.074, `mkt_wheat_dev_ma20` +0.633, `surp_us_cpi_core_mom_ewm` +0.596, `tgt_chg_5d` +0.355, `tgt_dev_ma20` +0.342, `mkt_copper_dev_ma20` +0.165, `tgt_dbe_l0` +0.031, `mkt_wheat_r5` +0.026

Figure : `reports/ml/forecast_vs_actual_h5.png` (meilleur modèle hors RW à h = 5 : lasso).
Tableaux complets : `reports/ml/importance_coefs.csv`, `reports/ml/importance_perm.csv`.
