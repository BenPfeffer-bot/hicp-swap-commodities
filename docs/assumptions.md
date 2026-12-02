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

- `be_ns` (L8) = nominal Svensson Bundesbank − courbe réelle Nelson-Siegel ajustée chaque jour sur tous les Bund€i (λ fixé à 1,86 an, médiane d'un pré-ajustement libre ; poids 1/duration ; Svensson λ2 = 14 ans les jours à 5 titres si la variance résiduelle baisse). Test de robustesse de `be_zc` (corr Δ 0,985), pas un remplaçant : il n'améliore pas la corrélation avec le contrôle BCE (0,50 contre 0,51). `be_ns` 10y manque début 2015 (< 3 titres, couverture 98,2 %) ; marches de ±4 bp quand un titre entre dans l'ajustement ou en sort.
- Les cotations Bundesbank sont relevées en cours de journée, la courbe BCE en fin de journée : le « bruit » journalier de `be_zc` contre le contrôle BCE est surtout un décalage horaire (autocorrélation des Δ ≈ 0, corrélation 0,50 en journalier contre 0,69 sur 2 jours). Contre des prix de clôture (Brent, séries américaines), le journalier exige une correction de Dimson (t, t−1) ou des Δ sur 2 jours ; l'hebdo reste la référence.

## Fixings HICP
- Eurostat `prc_hicp_midx` est gelé à 2025-12 (passage à l'ECOICOP v2) : utiliser `prc_hicp_minr` pour les fixings HICPxT récents.

## Indicateurs macro et surprises
- 17 indicateurs, 5 140 publications de 2000-01 à 2026-11 (`data/processed/releases.parquet`). Surprise = actual − AR(p) choisi par BIC, estimé uniquement sur les publications strictement antérieures ; pas de consensus de marché, donc la surprise contient une part prévisible par les économistes.
- **Flashs (HICP EA et nationaux)** : faute d'archive structurée des valeurs flash (base temps réel BCE : 21 flashs capturés en 25 ans), `actual` valait la valeur finale (`vintage=latest`), connue environ 2 semaines après le flash : erreur de mesure en event study, look-ahead en ML (décision orchestrator du 2026-11-30). Depuis L3-bis, les flashs EA retrouvés dans les communiqués Eurostat portent leur vraie valeur (voir plus bas) ; les flashs nationaux restent en valeur finale.
- Dates exactes : US CPI (ALFRED), décisions BCE (301 réunions, dont le 2008-10-08), HICP EA final depuis 2015. Dates reconstruites par règle, à ±1-2 jours ouvrés : flashs, PPI, enquêtes de la Commission. Un event study [−1,+1] n'absorbe que ±1 jour.
- Eurostat : `prc_hicp_manr` et `prc_hicp_midx` sont gelés à 2025-12, d'où `prc_hicp_minr` (dimension `coicop18`). Enquêtes de la Commission en EA21 (EA20 arrêté à 2025-12), PPI en EA20.
- US CPI octobre 2025 jamais publié : trous ≤ 2 mois comblés par interpolation à l'intérieur de l'information déjà publiée uniquement (vérifié par l'orchestrator, pas de look-ahead).

- **Valeurs flash réelles (L3-bis)** : récupérées dans les communiqués « Euro indicators » d'Eurostat (réutilisation autorisée, décision 2011/833/UE ; collecte au débit autorisé par Eurostat, arrêtée le 2026-12-02 sur blocage 429, reprenable depuis le cache). Couverture : headline 114 mois (complet de 2018-03 à 2026-10, partiel avant, 1er mois 2012-11), core et énergie 31 mois (depuis 2024-02 ; les pages anciennes ne donnent que le titre, donc le headline seul). `vintage=flash` + date exacte du communiqué quand trouvé, sinon valeur finale. Flash = final dans 77 % des mois (headline), écart max 0,1 pt. Les dates exactes s'écartent de la règle d'un jour pour ~37 % des mois ; sur les pages avec colonne « Weights », le taux annuel est l'avant-dernière valeur de la ligne.
- En ML, une feature flash n'est admise que si la part `vintage=flash` de l'indicateur atteint 95 % sur l'échantillon utilisé ; sur le panel public (depuis 2015) aucun flash n'atteint ce seuil, l'interdiction reste en vigueur. La feature « jours jusqu'au prochain flash » est calculée par règle (sans donnée, donc sans look-ahead) et peut avoir un jour d'avance.

## Panel et look-ahead
- Séries clôturant à New York (points morts US `T5YIE`/`T10YIE`, VIX, `DEXUSEU`, WTI) : entrent dans le panel décalées d'un jour ouvré TARGET (`*_l1`). VSTOXX sans source gratuite aux conditions claires : remplacé par le VIX.
- Brent journalier rapporté avec et sans winsorisation 1/99 % (le 2020-04-21, Dated Brent −64 %, est très influent).
- Les coefficients « avec contrôles » (point mort US, nominal DE) sont des effets partiels : ces contrôles portent en partie le même choc pétrolier, d'où des bornes basses du pass-through total.
