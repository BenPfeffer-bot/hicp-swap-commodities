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
