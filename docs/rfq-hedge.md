# Pricer RV par titre et couverture parfaite d'un RFQ en futures Eurex

## Protocol

Écrit le 2026-12-13, recopié avant tout code de boucle. Un point descriptif, sans effet
sur la méthode ni sur le test, n'est pas repris ici. La branche a été
réécrite : les dates de commit ne prouvent plus l'ordre ; la preuve externe est le message
du 2026-12-13.

0. Development futures: if no public history of real futures prices exists, the development future is synthetic
   (CTD forward price / CF on the same BBSSY quote): net basis zero, no CTD switch option; declared limit. Real
   futures history, if any, is a control at H = 2 days only (non-synchronous closes).
1. Event: every quoted bond-day of the BBSSY panel (bonds over 1 year, valid quotes) is a fictitious RFQ: dealer buys
   at mid at t0, sells the futures hedge at mid at t0. Residual P&L at horizon H = change in dirty price + coupon
   received - funding (Svensson 3m rate, as carry_bp) + futures P&L, divided by the bond's DV01 at t0, in bp. Primary
   metric: RMS (not std) of residual P&L at H = 1 quote day, per bucket (1-3.5 / 3.5-7.5 / 7.5-15 / over 15 years =
   Schatz, Bobl, Bund, Buxl), simple mean of the buckets present. Secondary, published not optimized: same at H = 5
   days. Everything the hedge uses at t0 comes from data strictly before t0.
2. Development 2015-01-01 to 2022-12-31 in 7 annual folds (2016 to 2022, each fold estimated on its past only).
   Held-out test 2023-01-01 to 2026-11-30, read once at the end, on one method only (the last kept version, not the
   best on test). The evaluator refuses any date >= 2023-01-01 until a loop-closing commit exists. Folds 2016-2019 do
   not score the Schatz bucket (survivorship); publish that.
3. Baselines fixed now: B1 DV01 ratio on the contract whose CTD maturity is nearest (futures DV01 = CTD DV01 / CF).
   B2 regression ratio on the same contract, beta = OLS of change in bond dirty price on change in futures price over
   the previous 60 quotes. B3 key-rate on the four contracts: partial durations of the bond on the day's Svensson
   curve, triangles centred on the 4 CTD maturities, each covered by its contract. The bar = best baseline on the
   development folds, frozen by commit before iteration 1. A real improvement on the test needs both (i) RMS <= 0.95 x
   bar and (ii) one-sided Diebold-Mariano (HLN) on the daily series of the difference in mean squares, Newey-West 5
   lags, p < 0.05. (ii) without (i) = "real but small"; without (ii) = no improvement.
4. Loop guards: the loop edits one file, the method; evaluator, metric, folds, dates and baselines are frozen files
   whose sha256 is checked every iteration (an iteration touching them is rejected). Keep a change only if it lowers
   the mean fold metric by at least 1% relative AND improves at least 5 of 7 folds. Forbidden: bond- or date-specific
   parameters, calendar dummies, any statistic computed on the whole development set. Architecture choices count as
   iterations. Ledger: one line per iteration (diff, per-fold score, decision); publish the iteration count with the
   test result. Flag any method whose mean hedge ratio falls under 0.9 x B1's.

## Usage

```
uv run python -m src.bund_rv build                        # panneau BBSSY (après breakeven fetch et bund_rv fetch)
uv run python -m src.rfq_hedge price DE0001102473 2020-08-24   # prix et rendement modèle, écart, z, carry/roll, DV01
uv run python -m src.rfq_hedge build                      # événements -> data/processed/rfq_hedge_events.parquet
uv run python -m src.rfq_hedge baselines                  # B1, B2, B3 par pli de développement, barre
uv run python -m src.rfq_hedge metric [--incumbent f.json]  # méthode (src/rfq_hedge_method.py), sha256, règle de garde
uv run python -m src.rfq_hedge test                       # après le commit de clôture de la boucle
```

## Formes de données

- RFQ : ts (UTC), isin, side (+1 : le dealer achète), nominal (EUR).
- Titre : isin, coupon, maturity, issue (année d'émission lue dans le libellé BBSSY), green.
- Future : contrat (FGBS, FGBM, FGBL, FGBX), livraison, CTD, facteur de conversion, prix.
- Couverture : w par contrat = nominal de futures vendu par unité de nominal du titre ; lots = w × nominal / 100 000.
- Résultat : résidu à H jours de cotation, en bp de DV01 du titre en t0.

## Choix d'application du protocole (fixés avant l'itération 1)

- Futures de développement : aucun historique public de prix réels avant le 2026-09-30 (l'API Eurex garde ≈ 53
  séances). Future synthétique = forward clean à la livraison du CTD / CF, sur les prix BBSSY du jour, repo = zéro
  Svensson 3 mois (le même taux que le financement du titre). Le CTD est celui de la veille p (forward / CF minimal
  du panier) et il est suivi jusqu'à t0 + H : base nette nulle, pas d'option de switch. Le min du panier pris chaque
  jour sautait quand le CTD manquait une cotation (+7,4 points le 2017-04-26) : écarté.
- Paniers : durée restante à la livraison de 21-27 mois (Schatz), 54-66 (Bobl), 102-126 (Bund), 288-420 (Buxl),
  durée d'origine ≤ 11 ans hors Buxl (une vieille 30 ans n'entre pas dans le Bund), titres verts écartés (jumeau
  conventionnel). Contrôle sur la table Eurex de la livraison 2027-03 (règles seulement, aucun prix lu) : même panier
  aux titres verts et à un Schatz absent du panneau près. Facteurs : formule Eurex de `bund_futures`, sans premier
  coupon irrégulier.
- Contrat actif : la première livraison trimestrielle à plus de 14 jours calendaires de t0.
- « Strictement avant t0 » : tout ce que la couverture utilise vient de la veille de cotation p (DV01, CTD, courbe,
  bêtas) ; la méthode ne voit l'historique de résultats que si end1 < t0 (ou < 1er janvier de l'année de t0 pour un
  ajustement par pli). L'évaluateur le vérifie sur 5 jours tirés par pli en recoupant l'historique.
- P&L du titre : variation du prix sale (clean + couru régulier au règlement T+2) + coupon reçu − sale × (e^{r·dt} − 1),
  r = zéro Svensson 3 mois de t0, dt en jours de règlement / 365,25. Résidu = (P&L − Σ w × ΔF) / DV01 ISMA du titre en t0.
- B2 : régression de « variation du prix sale + coupon reçu » sur ΔF (même livraison), avec constante, sur les 60
  dernières variations à un jour du titre finies en p ou avant ; sans le coupon ajouté, le détachement casse la pente.
- B3 : durées partielles sur le zéro Svensson de p, triangles centrés sur les maturités des CTD des contrats
  disponibles (plats aux extrémités), DV01 partielles d'un future = celles de son CTD / CF ; système carré résolu.
- Contrat indisponible (panier vide dans BBSSY : Schatz avant mi-2020, Bobl avant 2017) : hors des nœuds de B3 et du
  choix du contrat le plus proche. Événement retenu si B1, B2 et B3 sont tous définis (même échantillon pour toutes
  les méthodes).
- Cotations : celles que `bund_rv` garde (prix et rendement publiés cohérents à 1 bp), moins les sauts isolés de
  l'écart à la courbe de plus de 20 bp depuis la dernière cotation retenue (jamais deux rejets de suite). Sur
  75 000 variations de développement, le p99,99 est 11,6 bp ; seul le CTD Bund 0 % 08/2029 du 2020-08-25 (110,247
  au lieu de ≈ 105, −52 bp à la courbe) dépasse 15 bp.
- Barre au test : condition (i) = RMS de la méthode ≤ 0,95 × RMS de la baseline-barre sur le même test ; (ii) DM
  unilatéral HLN, Newey-West 5 retards, sur la série quotidienne d = moyenne sur les tranches du jour de
  (moyenne des e² méthode − moyenne des e² barre).
- Clôture de la boucle : commit dont le message commence par `chore(rfq-hedge): close loop` ; gel : commit qui
  commence par `chore(rfq-hedge): freeze`. Fichiers figés (sha256 comparé à chaque `metric`) : `src/rfq_hedge.py`,
  `tests/test_rfq_hedge.py`, `src/bund_rv.py`, `src/bund_futures.py`, `src/breakeven.py`. Après le commit de
  clôture, un fichier figé modifié (par exemple `bund_rv.py` par une autre PR) ne bloque plus `metric` ni `test` :
  ils signalent les fichiers et le commit de clôture où les résultats publiés se reproduisent. Le gel lui-même se
  vérifie dans l'historique : aucun diff sur ces fichiers entre le commit de gel et celui de clôture.
- Survivance : BBSSY ne garde que les titres vivants à mi-2022. Aucun titre de 1 à 3,5 ans avant 2019 (tranche
  Schatz non notée en 2016-2019, comme prévu) et paniers incomplets dans les premières années.

## Baselines et barre (gel)

RMS du résidu à H = 1 jour de cotation, bp, moyenne simple des tranches ; 68 893 événements 2015-04-01 → 2022-12-29
(2015 sert d'historique seulement).

| pli | B1 | B2 | B3 |
|---|---|---|---|
| 2016 | 0,6601 | 0,5518 | 0,5717 |
| 2017 | 0,4513 | 0,4506 | 0,3114 |
| 2018 | 0,3771 | 0,3926 | 0,2754 |
| 2019 | 0,3969 | 0,3704 | 0,2852 |
| 2020 | 0,6482 | 0,6239 | 0,5322 |
| 2021 | 0,4401 | 0,4274 | 0,3324 |
| 2022 | 1,5287 | 1,4653 | 1,2337 |
| moyenne H = 1 | 0,6432 | 0,6117 | **0,5060** |
| moyenne H = 5 (secondaire) | 1,2107 | 1,1965 | 0,9563 |
| ratio de couverture moyen | 1,000 | 0,994 | 0,999 |

Barre = B3 (0,5060 bp). La méthode de départ de la boucle est B3.

## Boucle d'amélioration (ledger)

Boucle automatique sans branches parallèles, 25 itérations, seul `src/rfq_hedge_method.py` modifié (sha256 des fichiers figés vérifié à chaque
`metric`). Décision = règle du protocole : moyenne des plis −1 % au moins ET au moins 5 plis sur 7 meilleurs, contre
la dernière version gardée. Chaque expérience est un commit `experiment(n)`, chaque rejet un `Revert`. Le journal
brut de l'outil reste hors git.

RMS du résidu à 1 jour, bp, moyenne des tranches ; plis 2016 → 2022. Départ : B3 = 0,5060.

| n | décision | moyenne | 2016 | 2017 | 2018 | 2019 | 2020 | 2021 | 2022 | changement |
|---|---|---|---|---|---|---|---|---|---|---|
| 1 | discard | 0.5238 | 0.4500 | 0.3738 | 0.3104 | 0.3024 | 0.5772 | 0.3565 | 1.2964 | B3 + per-bucket OLS overlay of B3 residual on futures bp moves, expanding past |
| 2 | keep | 0.4938 | 0.4722 | 0.3585 | 0.2760 | 0.2812 | 0.5318 | 0.3290 | 1.2079 | B3 x per-bucket scalar lambda (no-intercept slope of bond P&L on B3 hedge P&L), trailing 12m, monthly refit |
| 3 | discard | 0.4839 | 0.4698 | 0.3123 | 0.2760 | 0.2812 | 0.5108 | 0.3290 | 1.2080 | lambda estimated only on past rows with the same set of available contracts |
| 4 | keep | 0.4888 | 0.4868 | 0.3504 | 0.2757 | 0.2753 | 0.5292 | 0.3238 | 1.1801 | lambda per fine residual-maturity bin (1y steps to 10y, then 12/15/20/25/30/35) instead of 4 buckets |
| 5 | keep | 0.4833 | 0.4824 | 0.3301 | 0.2746 | 0.2738 | 0.5201 | 0.3243 | 1.1775 | EWMA weights (half-life 3 months) over 24 months instead of flat 12 months |
| 6 | discard | 0.4802 | 0.4819 | 0.3156 | 0.2719 | 0.2735 | 0.5145 | 0.3257 | 1.1786 | EWMA half-life 1 month instead of 3 |
| 7 | crash | NA | - | - | - | - | - | - | - | daily refit of lambda (end1 < t0) instead of monthly |
| 8 | discard | 0.4808 | 0.4766 | 0.3269 | 0.2731 | 0.2735 | 0.5147 | 0.3240 | 1.1768 | daily refit of lambda (end1 < t0) instead of monthly (iteration 7 fixed) |
| 9 | keep | 0.4728 | 0.4735 | 0.3149 | 0.2670 | 0.2691 | 0.5179 | 0.3194 | 1.1476 | ridge overlay: residual of lambda*B3 on 4 futures bp moves per bin (alpha = mean diag) |
| 10 | keep | 0.4630 | 0.4646 | 0.3009 | 0.2602 | 0.2644 | 0.5183 | 0.3155 | 1.1176 | weaker ridge: alpha = 0.25 x mean diag |
| 11 | keep | 0.4537 | 0.4581 | 0.2944 | 0.2533 | 0.2601 | 0.5197 | 0.3125 | 1.0778 | weaker ridge: alpha = 0.05 x mean diag |
| 12 | discard | 0.4505 | 0.4584 | 0.2962 | 0.2499 | 0.2580 | 0.5250 | 0.3121 | 1.0542 | weaker ridge: alpha = 0.01 x mean diag |
| 13 | keep | 0.4491 | 0.4519 | 0.2932 | 0.2511 | 0.2592 | 0.5040 | 0.3103 | 1.0739 | daily refit (end1 < t0) of lambda and overlay from weighted daily sums |
| 14 | discard | 0.4475 | 0.4530 | 0.2811 | 0.2496 | 0.2596 | 0.5026 | 0.3100 | 1.0763 | EWMA half-life 45 days instead of 91 |
| 15 | discard | 0.4492 | 0.4518 | 0.2932 | 0.2511 | 0.2592 | 0.5037 | 0.3103 | 1.0753 | robust fit: past rows' B3 residual winsorised at +-5 bp in the regression sums |
| 16 | discard | 0.4491 | 0.4802 | 0.2922 | 0.2511 | 0.2564 | 0.5079 | 0.3081 | 1.0478 | finer maturity bins: 0.5y steps from 1 to 10y |
| 17 | discard | 0.4472 | 0.4187 | 0.2971 | 0.2496 | 0.2615 | 0.5043 | 0.3130 | 1.0861 | smooth regression sums across neighbouring maturity bins (+0.5 each neighbour) |
| 18 | keep | 0.4443 | 0.4236 | 0.2968 | 0.2465 | 0.2591 | 0.5031 | 0.3102 | 1.0707 | minimum rows per bin 250 -> 60 |
| 19 | discard | 0.4404 | 0.4259 | 0.2952 | 0.2455 | 0.2563 | 0.5075 | 0.3077 | 1.0446 | finer maturity bins (0.5y to 10y), retried with MIN_N = 60 |
| 20 | keep | 0.4362 | 0.4214 | 0.3002 | 0.2448 | 0.2555 | 0.5017 | 0.3076 | 1.0225 | overlay coefficients linear in maturity within each bin (z and z x years-above-bin-edge) |
| 21 | discard | 0.4366 | 0.4223 | 0.2995 | 0.2451 | 0.2554 | 0.5020 | 0.3074 | 1.0244 | lambda linear in maturity within each bin (lambda + lambda' x years-above-bin-edge) |
| 22 | discard | 0.4398 | 0.4222 | 0.3002 | 0.2477 | 0.2577 | 0.5015 | 0.3091 | 1.0402 | ridge 0.05 -> 0.10 with 8 overlay regressors |
| 23 | discard | 0.4333 | 0.4212 | 0.3001 | 0.2419 | 0.2534 | 0.5032 | 0.3063 | 1.0073 | ridge 0.05 -> 0.02 with 8 overlay regressors |
| 24 | discard | 0.4349 | 0.4219 | 0.2922 | 0.2427 | 0.2556 | 0.5007 | 0.3073 | 1.0238 | EWMA half-life 91 -> 60 days |
| 25 | crash | NA | - | - | - | - | - | - | - | standardised ridge: alpha_j = RIDGE x (Z'KZ)_jj per column instead of mean diagonal |

9 gardées, 14 rejetées, 2 plantages (7 : bug de type de date, refait en 8 ; 25 : matrice singulière quand un contrat
est absent). Développement : 0,5060 → 0,4362 (−13,8 %), H = 5 jours : 0,9563 → 0,8426. Ratio de couverture moyen
0,977 (B1 : 1,000) : pas d'alerte (seuil 0,9 × B1).

Méthode finale (itération 20) : B3 × λ par classe de maturité restante (1 an jusqu'à 10 ans, puis 12, 15, 20, 25,
30, 35), plus une surcouche ridge (α = 0,05 × moyenne de la diagonale) sur les mouvements des 4 futures en bp et ces
mouvements × années au-delà de la borne de la classe. Estimation chaque jour sur les 24 mois précédents (end1 < t0),
poids de demi-vie 91 jours, au moins 60 lignes par classe (sinon B3).

Reproduction : ces chiffres viennent du fichier d'événements construit avant la clôture (dates ≤ 2022-12-31). Après
la clôture, `build` couvre toute la période et les derniers jours de 2022, dont le résultat à 1 jour tombe en
janvier 2023, entrent dans le pli 2022 : `metric` donne alors 0,4369 (même méthode) et `baselines` 0,6435 (B1),
0,6121 (B2), 0,5064 (B3).

## Test (après la clôture)

Ce qui est établi sur la lecture du test : git ne peut pas prouver une lecture unique, et la branche a été réécrite.
Mais aucune décision n'a pu dépendre du test : l'évaluateur refuse les dates ≥ 2023-01-01 sans le commit de
clôture (`guard_dates`, `cutoff`), le fichier d'événements de la boucle s'arrêtait au 2022-12-31 (dernier
événement 2022-12-29), et `src/rfq_hedge_method.py` n'a pas changé entre le commit de clôture et la lecture du test.
Seule modification ultérieure : un titre à moins d'un an (classe 0) garde B3 au lieu d'un poids NaN dès 60 lignes ;
sans effet sur les chiffres publiés, la classe 0 n'a que 40 événements en tout dans le fichier de `build` (`years` < 1, voir plus bas).

`uv run python -m src.rfq_hedge test`, 2023-01-02 → 2026-11-27, 60 847 événements, méthode = dernière version gardée
(itération 20), après 25 itérations de boucle. RMS du résidu, bp, moyenne simple des 4 tranches.

| | H = 1 (métrique) | H = 5 (secondaire) | ratio de couverture | Bund | Bobl | Schatz | Buxl |
|---|---|---|---|---|---|---|---|
| méthode | **0,5665** | 0,9207 | 0,976 | 0,3306 | 0,5541 | 0,9471 | 0,4342 |
| B1 | 0,7973 | 1,3693 | 1,000 | 0,4978 | 0,8083 | 1,2199 | 0,6630 |
| B2 | 0,7840 | 1,3747 | 0,992 | 0,4808 | 0,8303 | 1,1846 | 0,6404 |
| B3 (barre) | 0,6390 | 1,0073 | 0,999 | 0,3697 | 0,6088 | 1,1182 | 0,4591 |

- (i) RMS méthode / barre = 0,8866 ≤ 0,95 ; (ii) DM unilatéral HLN, Newey-West 5 retards, sur la série quotidienne :
  stat −4,006, p < 0,0001. Verdict du protocole : amélioration réelle, sur des futures synthétiques.
- Contrôle futures réels, H = 2 jours, 2 715 événements entre le 2026-09-30 et le 2026-11-27 (seules séances Eurex
  publiques) : RMS 3,335 (méthode), 3,354 (B3), 3,360 (B2), 3,395 (B1) avec les settlements Eurex, contre 0,51 à
  0,82 avec les futures synthétiques sur les mêmes événements. Le résidu réel est dominé par l'écart horaire entre la
  clôture BBSSY et le settlement Eurex (17:15) ; même ordre des méthodes, écarts minimes devant ce bruit.
- 40 événements (0,994 à 1 an au sens 365,25 jours, 7 en développement, 33 au test) n'ont pas de tranche et ne
  comptent pour aucune méthode.

## Limites

- Portée exacte : le future synthétique est le CTD BBSSY divisé par son facteur de conversion. La méthode a appris
  une meilleure couverture par des CTD cotés de façon synchrone, dans un monde à base nette nulle et sans option de
  livraison (CTD fixé la veille). Le gain ne se transmet aux futures réels que si le future suit CTD / CF au jour le
  jour : plausible, non testé. Statut : « non démontré sur futures réels », pas « réfuté ». Le contrôle réel ne
  couvre que 2 mois et il est noyé dans le décalage horaire.
- Taille du gain : environ 0,07 bp de RMS du résidu par jour et par unité de DV01 (0,6390 → 0,5665), de l'ordre
  d'une fraction de bid-offer, sans coûts d'exécution ni de marge. Statistiquement réel, valeur économique non
  mesurée.
- BBSSY ne garde que les titres vivants à mi-2022 : paniers et tranches incomplets avant 2020.
- Pas de coût d'exécution ni de financement des appels de marge des futures ; repo = zéro Svensson 3 mois, pas de
  titres spéciaux.
- La méthode s'estime sur les titres du panneau (même source que le résultat) ; un RFQ réel sur un titre non allemand
  porterait en plus le risque de spread pays.
