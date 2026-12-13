# Pricer RV par titre et couverture parfaite d'un RFQ en futures Eurex

## Protocol

Écrit le 2026-12-13, recopié avant tout code de boucle. Un point descriptif, sans effet
sur la méthode ni sur le test, n'est pas repris ici.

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
uv run python -m src.rfq_hedge test                       # une fois, après le commit de clôture de la boucle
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
  `tests/test_rfq_hedge.py`, `src/bund_rv.py`, `src/bund_futures.py`, `src/breakeven.py`.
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
