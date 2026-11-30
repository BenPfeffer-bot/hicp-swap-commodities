# Hypothèses — hicp-swap-commodities

Propriétaire : orchestrator. Les teammates proposent leurs sections via leur résumé ; l'orchestrator les intègre.

## Données
- Pas de swap HICPxT ZC (pas de licence LSEG/Bloomberg) : cible = point mort reconstruit à partir d'indexés € publics.

## Commodités et marché
- Brent de référence = `DCOILBRENTEU` (Dated Brent EIA, sans roll). `BZ=F` sert seulement de contrôle : corrélation des rendements log 0,76 en journalier, 0,91 en hebdo, 0,96 en mensuel (vérifié le 2026-11-29). L'écart journalier vient du roll et de l'heure d'évaluation, pas d'un décalage de dates.
- `TTF=F`, `ZW=F`, `HG=F`, `GC=F` sont des contrats continus Yahoo non ajustés du roll : les jours de roll créent des sauts. Les analyses journalières doivent les traiter (exclusion ou winsorisation) et les comparer aux résultats en hebdo.
- WTI négatif en avril 2020 : valeur réelle, conservée.
- Le TTF quotidien ne commence que le 2017-10-23 : toute analyse qui inclut le gaz démarre à cette date au plus tôt.

## Point mort (breakeven)
- NO-GO L0 le 2026-11-30 : la seule source publique journalière d'indexés € par titre est la Bundesbank (BBSSY, 5 Bund€i depuis 2012-03, rendement réel ISMA sans indexation). L'AFT bloque les accès automatisés (Cloudflare) ; Banque de France, Trésor italien et Borsa Italiana n'ont pas de série journalière exploitable. Pas d'OAT€i ni de BTP€i.
- Cible publique = point mort DE 10y (encadré ~97 % des jours depuis 2015) ; 5y exploratoire (depuis 2018-04). Pas de 1y/2y public : l'Allemagne n'émet plus d'indexés depuis 2024.
- Courbe nominale = Svensson Bundesbank (même émetteur que les Bund€i) ; ECB YC en contrôle.
- Point mort DE ≠ swap HICPxT : il y a une prime de liquidité, le marché Bund€i est peu profond, et la sensibilité aux commodités attendue est plus faible qu'en 1y.
- `be_zc` = spread zéro-coupon contre la courbe Svensson Bundesbank, Fisher exact, corrigé de la saisonnalité (+10 bp en 10y, +20 bp en 5y : tous les Bund€i se réfèrent au creux janvier-février). L'ajustement du lag d'indexation (−0,3 bp en moyenne, jusqu'à 12 bp en 10y et 24 bp en 5y) n'est que dans `be_zc_lag`, parce qu'il crée des marches le 1er du mois.
- Un HICPxT du mois m est réputé connu à partir du 1er jour de m+2.
- Pas d'extrapolation : NaN si la paire de titres encadrante n'est pas cotée. 13 titres-jours aux cotations prix/rendement incohérentes chez la Bundesbank sont exclus.
- Depuis 2023-04, le 10y est interpolé entre le 2033 et le 2046 (13 ans d'écart). Les Δ journaliers sont bruités : corrélation des Δ avec le contrôle construit sur la courbe BCE de 0,53 en journalier (0,43 après 2023-04), 0,86 en hebdo ; en niveau, 0,997 (vérifié le 2026-11-30). Toute conclusion tirée du journalier doit être recoupée en hebdo.
- Cible principale = 10y (σ ΔBE 3,2 bp, 0 saut > 25 bp), 5y exploratoire (σ 4,1 bp, 4 sauts).

## Fixings HICP
- Eurostat `prc_hicp_midx` est gelé à 2025-12 (passage à l'ECOICOP v2) : utiliser `prc_hicp_minr` pour les fixings HICPxT récents.

## Indicateurs macro et surprises
- 17 indicateurs, 5 140 publications de 2000-01 à 2026-11 (`data/processed/releases.parquet`). Surprise = actual − AR(p) choisi par BIC, estimé uniquement sur les publications strictement antérieures ; pas de consensus de marché, donc la surprise contient une part prévisible par les économistes.
- **Flashs (HICP EA et nationaux)** : les valeurs flash ne sont pas archivées publiquement, donc `actual` = valeur finale (`vintage=latest`), connue environ 2 semaines après le flash. En event study, c'est une erreur de mesure à signaler. **En ML, c'est du look-ahead : les features `*_flash` sont interdites.** Décision orchestrator du 2026-11-30.
- Dates exactes : US CPI (ALFRED), décisions BCE (301 réunions, dont le 2008-10-08), HICP EA final depuis 2015. Dates reconstruites par règle, à ±1-2 jours ouvrés : flashs, PPI, enquêtes de la Commission. Un event study [−1,+1] n'absorbe que ±1 jour.
- Eurostat : `prc_hicp_manr` et `prc_hicp_midx` sont gelés à 2025-12, d'où `prc_hicp_minr` (dimension `coicop18`). Enquêtes de la Commission en EA21 (EA20 arrêté à 2025-12), PPI en EA20.
- US CPI octobre 2025 jamais publié : trous ≤ 2 mois comblés par interpolation à l'intérieur de l'information déjà publiée uniquement (vérifié par l'orchestrator, pas de look-ahead).

## Panel et look-ahead
