# Journal des expériences ML (cible publique : point mort DE 10y)

Toutes les variantes essayées sur le hold-out 2024-11-28 → 2026-11-26, dans l'ordre. Le hold-out a été vu à chaque ligne : un gain obtenu après plusieurs essais ne vaut pas validation (voir la ligne « multiplicité » de `summary_v2.md`).

| # | Date | Expérience | Modèles | Ce qui change | Résultat | Fichiers |
|---|---|---|---|---|---|---|
| 1 | 2026-11-30 | v1, `market_lag 0` | RW, AR, ridge, lasso, LightGBM | protocole de base, h = 1/5/21 | LightGBM 0,916 × RMSE de la RW à h=1 | `results.csv`, `summary.md` |
| 2 | 2026-11-30 | v1, `market_lag 1` | idem | séries de marché décalées sur l'horaire Bundesbank | le gain à h=1 disparaît (0,995, p 0,33) : il venait de l'avance des clôtures new-yorkaises | `results_mlag1.csv` |
| 3 | 2026-11-30 | v1, cible 5y | idem | `--target be_5y` | aucun gain | `results_be_5y.csv` |
| 4 | 2026-11-30 | v2, panel 82 col. | 17 modèles (+ elastic net, RF, extra trees, LightGBM réglé, SVR, MLP, MS-AR, ECM, VECM, moyenne, stacking) | horizons + hebdo, MCS de Hansen | aucun modèle ne bat la RW ; RW dans le MCS partout | `results_v2_panel82.csv` |
| 5 | 2026-12-01 | v2, panel v2 | 17 modèles | contrôles (`*_l1`, nominal DE, EURUSD, VIX) en features ; cible `be_ns_10y` | identique à ±0,001 ; idem sur `be_ns_10y` | `results_v2.csv` (colonne `controls`) |
| 6 | 2026-12-01 | audit indépendant | — | troncature, injection X(t+h), placebo, extrêmes, moitiés | pas de fuite ; classement instable entre moitiés à h = 1/5 | `.team/reports/ml-audit/audit.md` |
| 7 | 2026-12-01 | v2 corrigée | 17 modèles | MLP : arrêt précoce sur validation temporelle ; MS-AR à graine fixe ; Clark-West + Holm | verdict inchangé ; MLP 1,32 → 1,09 à h=5, toujours pire que la RW | `results_v2.csv`, `summary_v2.md` |

Bilan : environ 200 tests DM sur ce hold-out, aucun gain significatif après correction multiple. Sur l'information publique de fin de journée, le point mort 10y se comporte comme une marche aléatoire.
