# Hypothèses — hicp-swap-commodities

## Données
- Pas de swap HICPxT ZC (pas de licence LSEG/Bloomberg) : cible = point mort reconstruit à partir d'indexés € publics.

## Commodités et marché
- Brent de référence = `DCOILBRENTEU` (Dated Brent EIA, sans roll). `BZ=F` sert seulement de contrôle : corrélation des rendements log 0,76 en journalier, 0,91 en hebdo, 0,96 en mensuel (vérifié le 2026-11-29). Le roll et l'heure d'évaluation sont des causes possibles de l'écart journalier, non testées.
- `TTF=F`, `ZW=F`, `HG=F`, `GC=F` sont des contrats continus Yahoo non ajustés du roll : les jours de roll créent des sauts. Les analyses journalières doivent les traiter (exclusion ou winsorisation) et les comparer aux résultats en hebdo.
- Ces cinq futures (`BZ=F` compris) viennent de Yahoo Finance, dont les conditions interdisent la collecte automatique. Décision du 2026-12-23 : garder les fichiers déjà collectés, figés au 2026-11-27, et supprimer le téléchargement. `data_market fetch` ne les modifie pas ; un fichier absent est une erreur. Aucune source de remplacement : après cette date, le panel n'a plus de valeur pour ces séries (au-delà du report de 3 jours ouvrés), alors que le Brent spot, le WTI et l'EURUSD continuent. Refaire l'étude demande donc ces fichiers, non redistribués, ou des séries équivalentes, avec des chiffres qui pourront différer.
- WTI négatif en avril 2020 : valeur réelle, conservée.
- Le TTF quotidien ne commence que le 2017-10-23 : toute analyse qui inclut le gaz démarre à cette date au plus tôt.

## Point mort (breakeven)
- NO-GO L0 le 2026-11-30 : la seule source publique journalière d'indexés € par titre est la Bundesbank (BBSSY, 5 Bund€i depuis 2012-03, rendement réel ISMA sans indexation). L'AFT bloque les accès automatisés (Cloudflare) ; Banque de France, Trésor italien et Borsa Italiana n'ont pas de série journalière exploitable. Pas d'OAT€i ni de BTP€i.
- Cible publique = point mort DE 10y (encadré ~97 % des jours depuis 2015) ; 5y exploratoire (depuis 2018-04). Pas de 1y/2y public : l'Allemagne n'émet plus d'indexés depuis 2024.
- Courbe nominale = Svensson Bundesbank (même émetteur que les Bund€i) ; ECB YC en contrôle.
- Composition des taux : la Bundesbank publie un taux **annuel**, δ(m) = (1 + z)^−m ([Schich, Discussion Paper 4/97](https://www.bundesbank.de/resource/blob/622394/ab816caf466eeea7dd2fef26d0fbfc30/472B63F073F071307366337C94F8C870/1997-10-01-dkp-04-data.pdf), note 3, équations 6 et 22) ; la BCE un taux **continu**, disc(T) = exp(−z(T)·T) ([Technical notes](https://www.ecb.europa.eu/stats/financial_markets_and_interest_rates/euro_area_yield_curves/shared/pdf/technical_notes.pdf)). `breakeven.bbk_zero` convertit la première en continu, ln(1 + z), une seule fois ; `b_*` et `de_nom*` restent en % continu, `be_*` et les piliers ZC en % annuel.
- Correction du 2026-12-23 : le taux Bundesbank était lu comme continu, donc tout point mort contre cette courbe était trop haut de z − ln(1 + z). Le 2026-12-22 : −4,5 bp sur le Bund€i 2030, −4,7 sur le 2033, −6,5 sur le 2046, −4,7 et −5,3 bp sur `be_zc` 5y et 10y. Médiane annuelle en 10y : moins de 0,2 bp de 2015 à 2021, 0,7 en 2022, 2,7 à 3,5 de 2023 à 2025, 4,8 en 2026. Contrôle sur les Bunds nominaux cotés (BBSSY, 32 à 38 titres par date) : l'écart médian coté − modèle passe de −5,1 à −0,1 bp le 2026-12-22 et de −2,7 à −0,1 bp le 2024-01-15. `be_zc` 10y moins le contrôle BCE, médiane annuelle : −4,7 → −7,2 bp en 2024, −1,2 → −4,7 en 2025, +1,7 → −2,9 en 2026. Z-scores Bund€i : 0,14 d'écart au plus, 30 signaux sur 10 625 changent, aucun ne s'inverse. λ de `be_ns` et portage des titres ne changent pas : ils ne lisent pas la courbe nominale.
- `reports/stats/` a été recalculé le 2026-12-23 sur les mêmes données sources, arrêtées au 2026-11-27, sans nouveau téléchargement ; l'échantillon effectif est réduit pour certaines estimations Nelson-Siegel (Brent seul, `be_ns_10y` journalier : 2 872 observations depuis le 2015-06-15, contre 2 935 depuis le 2015-03-11) ; `reports/ml/`, gelé, ne l'a pas été et le dit en tête. L'écart avec les anciens rapports mélange la correction Bundesbank et des changements de code déjà fusionnés (à eux seuls : `be_10y`, 66 jours touchés, 1,6 bp au plus ; `be_ns_10y`, 64 jours perdus dans la série, à distinguer des 63 observations de régression en moins ci-dessus, 8,2 bp au plus), dont l'effet n'a pas été isolé commit par commit. Contrôle : le code d'origine, relancé sur ces données, redonne à 1e-9 près les 7 187 valeurs publiées des deux JSON (7 153 nombres et 34 booléens). Aucune conclusion ne change de sens. Deux p-values qui touchent une conclusion passent un seuil : Engle-Granger 10y–TTF en journalier (0,107 → 0,096 ; cointégration pas établie au seuil de 5 %) et le flash France sur [−1,+1] (0,0579 → 0,04998 ; rien après Holm).
- Dernières cotations derrière ces chiffres : dans ces « données arrêtées au 2026-11-27 », le Brent (`DCOILBRENTEU`) et le WTI (`DCOILWTICO`) s'arrêtent au 2026-11-24, valeur reportée jusqu'au 27/11 (report du panel, 3 jours TARGET au plus, `src/panel.py`). Un relevé plus récent contient les cotations des 25, 26 et 27/11 et donne des chiffres un peu différents : trace de Johansen Brent 10y en journalier 23,76 au lieu de 24,23, même rang. C'est une reconstruction : le fichier d'origine n'a pas été retrouvé.
- `reports/stats/summary.md` et `events.md` gardent le jeu de publications d'origine, d'avant les vraies valeurs flash : `python -m src.stats` sur le `releases.parquet` courant ne redonne pas leurs chiffres d'événements, et réécrit `summary.md`, `events.md` et `cointegration.md` sans les mentions ajoutées à la main. `python -m src.stats_v2` efface de même celles de `events_v2.md` et `summary_v2.md`.
- Point mort DE ≠ swap HICPxT : il y a une prime de liquidité, le marché Bund€i est peu profond, et la sensibilité aux commodités attendue est plus faible qu'en 1y.
- `be_zc` = spread zéro-coupon contre la courbe Svensson Bundesbank, Fisher exact, corrigé de la saisonnalité (+10 bp en 10y, +20 bp en 5y : tous les Bund€i se réfèrent au creux janvier-février). L'ajustement du lag d'indexation reste propre à `be_zc_lag`, car il crée des marches le 1er du mois. La cible `be_zc` et `b_sa` ne changent pas.
- L reste le mois de transaction moins deux mois (convention m+2). Si le règlement TARGET tombe après le 1er du mois suivant, Ref(s) interpole I(L) et I(L+1). Dans ce cas, le numérateur I(L) et les deux niveaux de Ref(s) proviennent des premières publications de `vendor/iice/HICPXT_EA.csv` (`final`, révision 0). Leurs dates `published_on` en UTC correspondent aux finales de statut `published` du calendrier Eurostat recopié. Chaque date civile à Berlin doit précéder strictement la transaction. L'heure de relevé des cotations Bundesbank est inconnue, donc la publication du jour est exclue.
- Sans date, sans fixing ou sans base d'origine commune, le lag reste NaN. En fin de février 2026, décembre 2025 est en base 2015 et janvier 2026 en base 2025. Les lignes rebasées ne prouvent pas une première publication commune. Si le règlement tombe le 1er, le poids de L+1 est nul et sa valeur est inutile.
- `lag_first_release` vaut vrai pour les lags récupérés dans `bond_level.parquet` et `breakeven.parquet` (`lag_first_release_5y` et `lag_first_release_10y` dans le panel). Les autres lags disponibles utilisent la série Eurostat révisée. La saisonnalité reste calculée sur la série révisée pour tous les jours, y compris ceux étiquetés. **Dans son ensemble, `be_zc_lag` n'est donc pas « sans information future ».**
- `uv run python -m src.breakeven diagnose-lag` relit les cotations brutes et change uniquement la saisonnalité. Il faut 61 niveaux mensuels consécutifs jusqu'à L dans les deux séries, soit cinq ans de variations logarithmiques mensuelles. Pour la saisonnalité seule, le contrôle utilise le raccord des premières publications datées de `zc_curve.load_fixings`. Il mesure l'écart de `be_zc_lag` en pb après interpolation et conversion en taux annuel, premières publications moins série révisée. Si le maximum absolu quotidien à 10 ans dépasse 1 pb, seuil de convention, **aucun test prédictif ne doit utiliser `be_zc_lag`**, quelle que soit la maturité.
- Sur les cotations publiques jusqu'au 2026-12-23, le contrôle récupère 172 des 271 dates de règlement concernées, soit 690 couples date-titre sur 855. On obtient 2 200 valeurs à 5 ans et 3 012 à 10 ans. Sur 1 477 dates communes du 2021-03-01 au 2026-12-23, le maximum absolu vaut 3,770 pb à 5 ans et **1,843 pb à 10 ans** le 2021-09-01. Le seuil est dépassé.
- Règle du 2026-12-25 pour `be_zc`, fixée avant tout résultat prédictif : la série **reste utilisable dans les tests prédictifs**, bien que sa saisonnalité, calculée sur la série révisée, contienne un peu d'information future. Tout résultat retenu est refait avec la saisonnalité des premières publications, là où elle existe, et les deux versions sont comparées sur les mêmes dates. Avant mars 2021, ce contrôle sur cinq ans complets n'existe pas : un résultat qui couvre cette période doit le dire. Mesure du 2026-12-25 qui motive la règle, avec la méthode de `diagnose-lag` appliquée à `be_zc` 10y : écart absolu maximal de 1,833 pb sur 1 479 dates, du 2021-03-01 au 2026-12-23. Sur les variations entre jours TARGET consécutifs, l'écart-type est de 0,025 pb pour cet effet, contre 3,57 pb pour `be_zc`. Cette mesure a été faite à part : `diagnose-lag` ne porte que sur `be_zc_lag`, et le code ne produit pas encore la variante de `be_zc` sur premières publications.
- Indexation Bund€i recoupée avec l'émetteur (plan C2, `tests/test_bund_indexation.py`) : `breakeven._ref_index` (HICPxT M−3 et M−2, interpolation quotidienne (j−1)/D) appliqué aux premières publications d'iice, arrondi selon les conditions d'émission (`vendor/iice/conventions/DBR_EI.toml` : troncature à 6 décimales puis arrondi à 5, pour l'indice de référence puis le ratio) et divisé par le Basisindex de chaque titre, redonne les 20 329 valeurs publiées par la Finanzagentur (2016-03-01 → 2026-12, indices de référence et ratios des 5 Bund€i) à 1e-6 près : zéro écart. Sans arrondi, l'écart de ratio reste sous 5,1e-6, l'arrondi des conditions. Le test casse si le lag passe à 2 mois. Hors exception du lag ci-dessus, `breakeven` lit la série Eurostat actuelle, révisions comprises ; il ne calcule pas de ratio, seulement des log-ratios de `_ref_index`, où l'arrondi est sans effet.
- Pas d'extrapolation : NaN si la paire de titres encadrante n'est pas cotée. Chaque titre est attendu dès sa première cotation retenue et tant qu’il reste au moins 180 jours entre le règlement et l’échéance contractuelle. Une cotation ultérieure ne change donc pas la paire du jour. 11 titres-jours aux cotations prix/rendement incohérentes chez la Bundesbank sont exclus. Le règlement est T+2 (T+3 avant 2014-10-06) en jours ouvrés TARGET (`panel.target_holidays`), hors Vendredi saint et lundi de Pâques.
- Depuis 2023-04, le 10y est interpolé entre le 2033 et le 2046 (13 ans d'écart). Les Δ journaliers sont bruités : corrélation des Δ avec le contrôle construit sur la courbe BCE de 0,53 en journalier (0,44 après 2023-04), 0,86 en hebdo ; en niveau, 0,998 (vérifié le 2026-12-23). Toute conclusion tirée du journalier doit être recoupée en hebdo.
- Cible principale = 10y (σ ΔBE 3,2 bp, 0 saut > 25 bp), 5y exploratoire (σ 4,1 bp, 4 sauts).

- `be_ns` (L8) = nominal Svensson Bundesbank − courbe réelle Nelson-Siegel ajustée chaque jour sur tous les Bund€i (poids 1/duration ; λ et λ2 calés sur le passé seul, voir ci-dessous ; Svensson les jours à 5 titres si la variance résiduelle baisse). Test de robustesse de `be_zc` (corr Δ 0,982), pas un remplaçant : il n'améliore pas la corrélation avec le contrôle BCE (0,50 contre 0,52). `be_ns` 10y manque jusqu'au 2015-06-11 (< 3 titres, puis λ pas encore défini ; couverture 96,1 %) ; marches de ±4 bp quand un titre entre dans l'ajustement ou en sort.
- λ de `be_ns` : à chaque date, médiane des pré-ajustements libres faits jusqu'à cette date incluse (un jour sur 5 parmi ceux à ≥ 4 titres). λ2 : minimum de la SSE cumulée jusqu'à cette date incluse sur les jours à 5 titres. Ajouter des dates futures ne change donc aucune valeur passée (`tests/test_breakeven_ns.py::test_ns_prefix_stable`), à données d'entrée inchangées (Eurostat peut réviser l'HICPxT). Départ minimal : le premier jour à ≥ 4 titres, 2015-06-12, donc un seul pré-ajustement. Avant, λ n'existe pas et `be_ns` est NaN : 64 jours de 10y perdus (2015-03-10 → 2015-06-11), aucun en 5y. λ est bruité au début (0,67 le premier jour, 1,03 un mois après) et continue de dériver : 0,77 en mai 2019, 1,86 fin 2026.
- Écart absolu de `be_ns` avec l'ancien calage sur tout l'échantillon (λ = 1,86, λ2 = 14), mesuré le 2026-12-22 : 10y, médiane 0,6 bp, 95e centile 2,4, maximum 8,2 (2015-06-15) ; 5y, médiane 0,9 bp, 95e centile 7,9, maximum 10,8 (2019-05-24). Le 5y est le plus sensible en 2018-2019, quand λ passé est loin de sa valeur finale (médiane 7,3 bp en 2019).
- Sur la période étudiée, les variations du point mort 10y `be_zc` et de son contrôle `be_zc_ecb` ont une corrélation de 0,53 sur un jour et de 0,72 sur deux jours. Un décalage entre les heures de relevé Bundesbank et BCE pourrait y contribuer. Ces corrélations ne permettent ni de vérifier cette hypothèse ni de déterminer l’ordre des relevés. Pour le Brent et les séries américaines, la correction de Dimson (t, t−1) et les variations sur deux jours servent de contrôles de robustesse. L’hebdomadaire reste la référence.

### Corrélations décalées dans `diagnose-ns`

Le seuil de ±0,10 est une convention. Il sert à décrire la synchronisation des courbes. Un usage prédictif ou de trading demanderait un autre seuil.

Pour les Bund€i 2033 et 2046, on calcule les variations sur les dates de cotation communes depuis mars 2021. On associe la variation du rendement réel à celle du nominal Bundesbank du jour de cotation suivant (k = −1) ou précédent (k = +1).

Après décalage, on retire les paires incomplètes sans imputation. On compte les paires restantes séparément pour chaque titre et chaque décalage. En dessous de 100 paires, le verdict est « non évaluable ». Sur un échantillon très court, le bootstrap produit des intervalles trop étroits.

Ce minimum vise à limiter à 5 % le risque de conclure à tort à une « corrélation présente ». Pour 100 paires simulées sans corrélation entre les deux séries, ce taux atteint environ 2 % en bruit indépendant et 4 % avec une autocorrélation de 0,5. À cette taille, le verdict habituel est « non tranché ». Avec une autocorrélation d’ordre 1 de 0,8 dans chaque série simulée, le plus petit échantillon testé où ce taux passe sous 5 % compte 200 paires. Les simulations ne couvrent pas la volatilité par grappes.

Pour chaque décalage, le bootstrap tire avec remise des blocs mobiles de 10 paires consécutives, sans boucler de la fin au début. Les deux variations restent ensemble. On tronque le dernier bloc à la taille de l’échantillon initial. Les 5ᵉ et 95ᵉ centiles de 2 000 corrélations de Pearson donnent l’intervalle à 90 % (graine 0 pour chaque série). Une série constante ou une corrélation non finie, y compris dans un tirage, donnent « non évaluable ».

Le test d’équivalence à 5 % compare les bornes avant arrondi. Un intervalle strictement intérieur à (−0,10, +0,10) donne « pas de corrélation au-delà de ±0,10 ». Un intervalle entièrement au-dessus de +0,10 ou au-dessous de −0,10 donne « corrélation présente ». S’il touche ou franchit une limite, le résultat est « non tranché ». La conclusion commune d’équivalence exige quatre équivalences individuelles, sans autre correction de multiplicité.

## Fixings HICP
- Eurostat `prc_hicp_midx` est gelé à 2025-12 (passage à l'ECOICOP v2) : utiliser `prc_hicp_minr` pour les fixings HICPxT récents.

## Indicateurs macro et surprises
- 17 indicateurs, 5 140 publications de 2000-01 à 2026-11 (`data/processed/releases.parquet`). Surprise = actual − AR(p) choisi par BIC, estimé uniquement sur les publications strictement antérieures ; pas de consensus de marché, donc la surprise contient une part prévisible par les économistes.
- **Flashs (HICP EA et nationaux)** : faute d'archive structurée des valeurs flash (base temps réel BCE : 21 flashs capturés en 25 ans), `actual` valait la valeur finale (`vintage=latest`), connue environ 2 semaines après le flash : erreur de mesure en event study, look-ahead en ML (décision du 2026-11-30). Depuis L3-bis, les flashs EA retrouvés dans les communiqués Eurostat portent leur vraie valeur (voir plus bas) ; les flashs nationaux restent en valeur finale.
- Dates exactes : US CPI (ALFRED), décisions BCE (301 réunions, dont le 2008-10-08), HICP EA final depuis 2015 (calendrier Eurostat depuis 2016-01, ALFRED avant). Dates reconstruites par règle, à ±1-2 jours ouvrés : flashs, PPI, enquêtes de la Commission. Un event study [−1,+1] n'absorbe que ±1 jour.
- Un HICP EA final n'entre dans le calendrier que s'il n'est pas marqué « e » (estimé) par Eurostat et s'il a été téléchargé après sa publication. Date et heure : calendrier Eurostat (`vendor/iice/HICPXT_EA_calendar.csv`, 2016-01 → 2027-11), sinon date ALFRED à 11 h (Bruxelles). Sans date connue, la valeur attend que le mois suivant soit dans la série, et garde la date de règle. Avec un cache plus ancien, le mois manque jusqu'à `python -m src.data_macro fetch --refresh`.
- Eurostat : `prc_hicp_manr` et `prc_hicp_midx` sont gelés à 2025-12, d'où `prc_hicp_minr` (dimension `coicop18`). Enquêtes de la Commission en EA21 (EA20 arrêté à 2025-12), PPI en EA20.
- US CPI octobre 2025 jamais publié : trous ≤ 2 mois comblés par interpolation à l'intérieur de l'information déjà publiée uniquement (vérifié, pas de look-ahead).

- **Valeurs flash réelles (L3-bis)** : récupérées dans les communiqués « Euro indicators » d'Eurostat (réutilisation autorisée, décision 2011/833/UE ; collecte au débit autorisé par Eurostat, arrêtée le 2026-12-02 sur blocage 429, reprenable depuis le cache). Couverture : headline 114 mois (complet de 2018-09 à 2026-10, partiel avant, 1er mois 2012-11), core et énergie 31 mois (depuis 2024-02, sauf 2025-01 et 2026-02 ; les pages anciennes ne donnent que le titre, donc le headline seul). `vintage=flash` + date exacte du communiqué quand trouvé, sinon valeur finale. Flash = final dans 77 % des mois (headline), écart max 0,1 pt. Les dates exactes s'écartent de la règle d'un jour pour ~37 % des mois ; sur les pages avec colonne « Weights », le taux annuel est l'avant-dernière valeur de la ligne.
- **IPCH officiel par pays** (`src/official_releases.py`, DE, ES, FR, IT, depuis 2026-01) : flash lu dans le tableau par pays du communiqué Eurostat ; définitif lu à l'INSEE, à l'INE, à l'Istat et dans l'API Eurostat. Limites : Destatis non couvert (compte obligatoire) ; l'INSEE ne met pas le flash dans sa BDM ; l'Istat ne dit pas si sa valeur est un flash ou un définitif (`unspecified`) et ne donne pas d'heure ; Eurostat et l'INE ne datent que le dernier mois ; l'heure de l'API Eurostat est celle du dernier chargement du jeu, pas forcément celle de la première publication.
- En ML, une feature flash n'est admise que si la part `vintage=flash` de l'indicateur atteint 95 % sur l'échantillon utilisé ; sur le panel public (depuis 2015) aucun flash n'atteint ce seuil, l'interdiction reste en vigueur. La feature « jours jusqu'au prochain flash » est calculée par règle (sans donnée, donc sans look-ahead) et peut avoir un jour d'avance.

## Panel et look-ahead
- Heures de relevé (vérifiées les 2026-12-25 et 26). Seul endroit qui porte les sources ; elles décrivent la pratique actuelle, celle des années passées n'est pas vérifiée. L'heure locale fait foi ; l'heure de Paris vaut quand l'Europe et les États-Unis sont tous deux à l'heure d'hiver ou d'été, et se lit une heure plus tôt pendant les quelques semaines par an où un seul des deux y est (CPI du 2025-03-12 : 13 h 30 à Paris).

| Série | Heure | Statut | Source |
|---|---|---|---|
| Prix Bundesbank par titre (BBSSY), dont Bund€i | « um die Mittagszeit » (vers midi) : prix de référence Bundesbank à Francfort depuis le 2011-05-23, heure exacte non donnée | documenté | [page des cours](https://www.bundesbank.de/action/de/810554/bbksearch) ; [lien entre les séries par ISIN et ce prix](https://www.bundesbank.de/en/statistics/money-and-capital-markets/interest-rates-and-yields/prices-and-yields-of-listed-federal-securities) |
| Les mêmes, contrôle | prix du 2026-12-23 datés de 12:20:04 (+01:00) par l'API (`validFromDate`) pour DE0001030559 et DE0001030583, rendements de 12:20:20 : heure de mise à disposition, donc au plus tard | mesuré, un seul jour | API Bundesbank, [prix](https://api.statistiken.bundesbank.de/rest/data/BBSSY/D.KCP.EUR.A630.DE0001030559.A?startPeriod=2026-12-23&endPeriod=2026-12-23) et [rendement](https://api.statistiken.bundesbank.de/rest/data/BBSSY/D.REN.EUR.A630.DE0001030559.A?startPeriod=2026-12-23&endPeriod=2026-12-23) ; mêmes clés avec `DE0001030583` |
| Courbe Svensson Bundesbank (BBSIS) | même heure que les Bund€i ; compatible avec les paramètres du 2026-12-23, datés de 12:20:00 | hypothèse : heure des prix d'entrée non documentée | même API, [paramètre B0](https://api.statistiken.bundesbank.de/rest/data/BBSIS/D.I.ZST.B0.EUR.S1311.B.A604._Z.R.A.A._Z._Z.A?startPeriod=2026-12-23&endPeriod=2026-12-23) |
| `T5YIE`, `T10YIE` | cotations vers 15 h 30 à New York (21 h 30 à Paris) | documenté, courbes nominale et réelle (TIPS) | [Treasury](https://home.treasury.gov/policy-issues/financing-the-government/interest-rate-statistics) |
| `DEXUSEU` | midi à New York (18 h à Paris) | documenté | [Fed H.10](https://www.federalreserve.gov/releases/h10/about.htm) |
| `VIXCLS` | calcul en séance jusqu'à 16 h 15 à New York (22 h 15 à Paris) | documenté | [Cboe](https://cdn.cboe.com/resources/indices/governance/Volatility_Index_Methodology_Cboe_Volatility_Index.pdf) |
| EURUSD BCE | concertation vers 14 h 10 à Francfort (même heure à Paris) | documenté | [BCE, taux de référence](https://www.ecb.europa.eu/stats/policy_and_exchange_rates/euro_reference_exchange_rates/html/index.en.html) |
| `DCOILWTICO`, `DCOILBRENTEU` | après la Bundesbank ; heure non trouvée | hypothèse | aucune |
| Futures Yahoo (`BZ=F`, `TTF=F`, `ZW=F`, `HG=F`, `GC=F`) | après la Bundesbank ; heure du « close » non trouvée | hypothèse | aucune |
| Décision BCE | communiqué à 14 h 15 à Francfort (même heure à Paris) | documenté pour aujourd'hui | [BCE, décisions](https://www.ecb.europa.eu/press/govcdec/mopo) |
| CPI américain | publication à 8 h 30 à New York (14 h 30 à Paris) | documenté | [BLS, communiqué du 2025-03-12](https://www.bls.gov/news.release/archives/cpi_03122025.htm) |
| IPCH (Eurostat) | publication à 11 h à Luxembourg (même heure à Paris) | documenté | [manuel IPCH, p. 344](https://ec.europa.eu/eurostat/documents/3859598/18594110/KS-GQ-24-003-EN-N.pdf#page=344) |

- L'ordre « relevé après la Bundesbank » est donc sourcé pour `T5YIE`, `T10YIE`, `DEXUSEU`, `VIXCLS` et l'EURUSD BCE ; il reste une hypothèse pour le pétrole EIA et les futures Yahoo.
- Calculs concernés, laissés inchangés :
  - `after_bbk`, colonnes `*_l1` et `--market-lag 1` (défaut de la v2) : décalage d'un jour, prudent même si l'ordre supposé est faux. `--market-lag` ne décale pas les surprises `surp_*`.
  - ML v1 et v2 : les surprises du CPI américain (`surp_us_cpi_*`, 8 h 30 à New York) et de la BCE (`surp_ecb_dfr_decision`) du jour t entrent dans la prévision qui part de be(t), prix fixé avant ces publications ; une prévision faite au prix de t ne pouvait pas les connaître. La conclusion publiée, aucun modèle v2 ne bat la marche aléatoire, ne repose pas sur un gain venu de là. Règle pour tout test prédictif futur (2026-12-25) : ces deux surprises, publiées le jour t, n'entrent qu'à partir de la prévision qui part de la ligne suivante du panel ; le décalage porte sur la colonne finale, `_ewm` compris. Les rapports publiés ne sont pas refaits et gardent cette limite.
  - Event study [−1,+1] : la fenêtre va jusqu'à be(t+1) et contient la réaction. Pour le CPI américain et la BCE, le « |Δbe| moyen les jours de publication » et la fenêtre hebdo d'une publication du vendredi ne la contiennent pas.
  - Régressions journalières contemporaines : l'EURUSD BCE est relevé environ deux heures après le prix Bundesbank. L'hebdo reste la référence.
- Séries relevées à New York (points morts US `T5YIE`/`T10YIE`, VIX, `DEXUSEU` ; WTI par hypothèse) : entrent dans le panel décalées d'un jour ouvré TARGET (`*_l1`). VSTOXX sans source gratuite aux conditions claires : remplacé par le VIX.
- Brent journalier rapporté avec et sans winsorisation 1/99 % (le 2020-04-21, Dated Brent −64 %, est très influent).
- Les coefficients « avec contrôles » (point mort US, nominal DE) sont conditionnels à ces contrôles, qui peuvent eux-mêmes réagir au choc pétrolier (canal possible, non testé).

## Courbe ZC HICPxT synthétique (étape 2)

Aucune cotation publique de swap HICPxT zéro-coupon : la courbe est **synthétique**, tirée du point mort cash des Bund€i, et ne doit pas être lue comme un prix de marché. Toutes ses séries portent `synth` dans leur nom. Code : `src/zc_curve.py`, commande `python -m src.zc_curve build` après `breakeven build`.

Entrées :
- `data/work/breakeven/bond_level.parquet` (écrit par `breakeven build`) : par (date, isin), `resid_y` et `b_sa`, point mort cash continu (%) corrigé de la saisonnalité.
- `vendor/iice/HICPXT_EA.csv` : copie des fixings d'inflation-index-conventions-engine (commit et sha256 dans `vendor/SOURCES.toml`, vérifiés par un test). Seules les lignes `vintage = final`, `revision = 0` servent, en base 2015=100 jusqu'à 2025-12 et en base 2025=100 ensuite : avant 2026, les lignes « révision 0 » de la base 2025 sont la série actuelle rebasée, révisions comprises (−56,6 bp en novembre 2018 contre −19,2 bp publiés). La partie 2015 est remise en base 2025 par un facteur constant (100 / moyenne 2025), sans effet sur les variations ni les ratios. Pas de dépendance au package iice. `published_on` date la première publication de 2016-01 à 2026-11 ; avant 2016 elle est inconnue. Ces mois restent dans le calcul, et les valeurs qui en dépendent portent l'étiquette `fixings_publication` (voir Sorties).

Notations, pour une date d'observation d : B = mois(d) − 3 (mois de base du swap) ; L = mois(d) − 2 = B + 1, dernier HICPxT connu (règle m+2) ; I_m le fixing du mois m ; ln S(c) le facteur saisonnier du mois calendaire c, moyenne centrée des Δln m/m sur les 10 ans connus à L (`breakeven.seasonal_logs(..., years=10)`). Les douze mois calendaires sont exigés : s'il en manque un, `seasonal_logs` lève une erreur et la courbe n'a pas de valeur ce jour-là. Un mois absent de la série ne produit aucune variation, ni pour lui ni pour le suivant.

1. Piliers p ∈ {1, 2, 5, 10} ans. Point mort cash au pilier : interpolation linéaire de `b_sa` en durée résiduelle entre les titres cotés ce jour-là, valeur plate au-delà du titre le plus court ou le plus long (série `extrap_synth_hicpxt_{p}y` = 1). Pas de valeur si un titre en vie (même règle des 180 jours au règlement que pour la paire encadrante) manque ce jour-là, ou s'il reste moins de 2 titres.
2. Taux continu corrigé : z_p = ln(1 + expm1(b_sa,p) + ι_p). ι_p (`IOTA_BP`) est l'écart swap − cash par pilier, constante documentée, 0 par défaut : aucune donnée n'est inventée.
3. Courbe z(t), t en années depuis B : linéaire entre piliers, plate au-delà.
4. Indice attendu : ln Î(B+k) = ln I_B + z(k/12)·k/12 + ln S(B+k) − ln S(B).
5. Taux ZC (annuel) : zc_p = (Î(B+12p) / I_B)^(1/p) − 1. Pour un pilier en années entières, base et fixing final tombent le même mois calendaire : le terme saisonnier s'annule et zc_p = point mort cash + ι_p.
6. Forward a → b : (Î(B+12b) / Î(B+12a))^(1/(b−a)) − 1, entre piliers consécutifs : 1y1y, 2y3y, 5y5y.
7. Carry/roll 1 mois du pilier p, courbe inchangée : zc_p depuis la base du mois suivant moins zc_p d'aujourd'hui, avec zc_p(B+1) = (Î(B+1+12p) / I_{B+1})^(1/p) − 1 et I_{B+1} = I_L, le fixing publié. La saisonnalité y entre : le mois B+1 réalisé sort de la fenêtre, le mois B+1+12p attendu (même mois calendaire, saisonnalité estimée) y entre.

Sorties dans `data/snapshots/`, même forme que l'étape 1 (`series_id, ref_period, value, available_at, source_key, vintage, sha256`, `ref_period` = date d'observation, `available_at` en UTC = minuit Berlin du lendemain), chacune avec son entrée dans `SOURCES.toml` :
- `hicpxt_zc_synth_curve.csv` : `zc_synth_hicpxt_{p}y` (%), `extrap_synth_hicpxt_{p}y` (1 si le pilier est hors des titres cotés, 0 sinon) et `index_synth_hicpxt_{k}m`, indice attendu du mois B+k (base 2025=100), k = 2 à 24 puis 60 et 120 (B+1 = L est déjà publié).
- `hicpxt_zc_synth_forwards.csv` : `fwd_synth_hicpxt_1y1y`, `_2y3y`, `_5y5y` (%).
- `hicpxt_zc_synth_carry.csv` : `carry1m_synth_hicpxt_{p}y` (bp).

Ces trois fichiers ont une colonne de plus, `fixings_publication` : « date de publication inconnue » quand un fixing d'iice sans `published_on` entre dans la valeur, vide sinon. Elle concerne les `carry1m_*` et les `index_*` jusqu'au 2026-02-27 (fenêtre de 10 ans). À 12, 24, 60 et 120 mois la saisonnalité s'annule et l'indice ne dépend que de I_B : l'étiquette s'y arrête au 2016-03-31 (B = décembre 2015). Les taux et forwards entre années entières ne lisent pas ces fixings ; vide n'y veut pas dire que tout est daté, car leur `b_sa` vient de la série Eurostat courante, sans dates de publication (voir le contrôle strict).

Limites :
- Le court terme est surtout extrapolé (mesuré le 2026-12-11 sur 3 205 dates, 2014-04 → 2026-12) : pilier 1y plat 92 % des jours, 2y 76 %, 5y 32 %, 10y jamais. Depuis le 2025-10-16 le titre le plus court est le 2030 (3,3 ans fin 2026) : 1y et 2y valent le point mort de ce titre et le 1y1y égale le 1y. Un forward n'est informatif que si ses deux piliers ont `extrap` = 0.
- t est compté depuis B, la durée résiduelle du titre depuis la date de négociation : écart de 2 à 3 mois sur la position du pilier.
- `b_sa` est désaisonnalisé avec 5 ans d'Eurostat (`breakeven build`), la courbe re-saisonnalise avec 10 ans d'iice : à pilier entier l'écart s'annule, sur les mois intermédiaires il reste de l'ordre du bp.
- L'écart entre Î(B+1), valeur du modèle, et I_{B+1} publié fait l'essentiel du carry 1y (−13,0 bp le 2026-12-10, octobre 2026 publié 0,12 % au-dessus de l'attendu).
- Avant 2016-01, la base 2015=100 est elle-même une série rebasée par Eurostat, pas les premières publications.
- Le facteur de rebasage utilise la moyenne 2025, connue seulement en 2026 : il ne touche que le niveau des `index_*`, pas les taux, forwards ni carry. Au raccord, la variation de janvier 2026 vaut −58,5 bp contre −59,8 bp dans la série actuelle (arrondis du changement de base).
- Prime de liquidité cash contre swap, convexité et indexation quotidienne des Bund€i ne sont pas modélisées au-delà de ι.

### Contrôle strict : fixings à date de publication connue

Le contrôle recalcule les deux courbes à partir d'une seule lecture du cache brut, avec les mêmes cotations Bundesbank. Il refuse la comparaison si l'historique Eurostat nécessaire à la saisonnalité de la courbe normale est incomplet. Pour actualiser le cache, lancer `python -m src.breakeven fetch --refresh`.

`python -m src.zc_curve strict` (n'écrit rien) refait la courbe avec les seuls fixings d'iice datés, dans la saisonnalité de la courbe et dans celle de `b_sa`, où ils remplacent la série Eurostat courante (révisée, sans dates). Tous ces fixings étaient parus avant le 1er du mois m+2 où la règle les utilise (un test le vérifie). La courbe stricte commence le 2017-03-01, quand douze variations sont connues ; sa fenêtre s'allonge ensuite jusqu'à 5 ans (`b_sa`) et 10 ans (courbe). Ses `index_*` sont en rapport à I_B, sans niveau : la moyenne 2025 du rebasage n'y entre pas, et aucune valeur ne dépend d'un fixing publié après sa date (un test le vérifie).

Écart strict − normal, mesuré le 2026-12-23 sur 2 482 dates (2017-03-01 → 2026-12-22), en bp :

| Série | moyenne | médiane abs. | 95e centile abs. | max abs. |
|---|---|---|---|---|
| ZC 1y | −4,14 | 1,46 | 13,63 | 19,20 |
| ZC 2y | −3,94 | 1,42 | 13,47 | 14,43 |
| ZC 5y | −2,80 | 0,85 | 10,99 | 12,38 |
| ZC 10y | −1,41 | 0,39 | 5,71 | 6,85 |
| carry 1y | −0,47 | 3,23 | 15,23 | 26,31 |
| carry 2y | −0,20 | 1,63 | 7,60 | 13,07 |
| carry 5y | −0,05 | 0,67 | 3,04 | 5,14 |
| carry 10y | −0,03 | 0,33 | 1,52 | 2,56 |

L'écart mêle deux effets : des fenêtres plus courtes, et des premières publications au lieu de la série révisée. Filtrer les seuls fixings de la courbe, sans toucher à `b_sa`, laisse les taux ZC inchangés aux piliers.

### Sensibilité à ι (plan C3)

ι vaut 0 faute de cotation de swap : rien ne le calibre. Pour voir ce qui en dépend, la grille est fixée avant tout calcul : ι ∈ {−30, −20, −10, 0, +10, +20, +30} bp, la même valeur à chaque pilier. Symétrique parce que ni le signe ni la taille de l'écart swap − cash ne sont observés ici ; ±30 bp couvre une prime de liquidité de quelques dizaines de bp ; le pas de 10 bp montre si l'effet est linéaire. ι s'ajoute au point mort cash (étape 2) : ι > 0, un swap au-dessus du cash (prime de liquidité des Bund€i), monte la courbe.

Commande : `python -m src.zc_curve iota` (dernier jour de `bond_level.parquet`, n'écrit rien ; `build` est inchangé). Le 2026-12-10, niveau à ι = 0 (%) puis écart à ι = 0 (bp) :

| ι (bp) | 1y | 2y | 5y | 10y | 1y1y | 5y5y |
|---|---|---|---|---|---|---|
| −30 | −30,00 | −30,00 | −30,00 | −30,00 | −30,00 | −30,00 |
| −20 | −20,00 | −20,00 | −20,00 | −20,00 | −20,00 | −20,00 |
| −10 | −10,00 | −10,00 | −10,00 | −10,00 | −10,00 | −10,00 |
| 0 | 2,053 | 2,053 | 2,026 | 2,019 | 2,053 | 2,012 |
| +10 | +10,00 | +10,00 | +10,00 | +10,00 | +10,00 | +10,00 |
| +20 | +20,00 | +20,00 | +20,00 | +20,00 | +20,00 | +20,00 |
| +30 | +30,00 | +30,00 | +30,00 | +30,00 | +30,00 | +30,00 |

Lecture : ι passe un pour un dans les piliers, exactement par construction (zc_p = point mort cash + ι_p à pilier entier), et dans les forwards à l'ordre 1 : sur les 3 205 dates de 2014-04 à 2026-12, à ι = ±30 bp, l'écart à +ι reste sous 0,013 bp pour le 1y1y et 0,002 bp pour le 5y5y. Un ι parallèle ne change donc pas la pente et déplace tout le niveau. Le carry 1 mois, lui, bouge d'environ +ι/(12·p) : le mois qui entre dans la fenêtre court au taux déplacé (au plus 2,7 bp sur le 1y, 1,4 sur le 2y, 0,5 sur le 5y et 0,3 sur le 10y à ι = ±30 bp sur l'historique). Toute lecture d'un niveau de la courbe synthétique porte cette incertitude de ±ι ; les variations dans le temps n'en dépendent pas tant que ι est constant.

## Taux nominaux (étapes 3 et suivantes)

Les taux nominaux (courbe Bund et spreads pays, valeur relative Bund, futures, adjudications) sont hors du périmètre de ce dépôt depuis le 2026-12-14. La courbe nominale Bund qu'utilise le point mort reste dans `src/breakeven.py`.

## Valeur relative Bund€i

Code : `src/linker_rv.py`, commande `python -m src.linker_rv screen` après `breakeven build`. Choix de module : `docs/adr/0001-linker-rv-module.md`.

- Point mort par titre = `b_sa` de `breakeven.bond_level` : flux réels actualisés sur la courbe nominale Svensson Bundesbank du jour, point mort plat sur la vie du titre, saisonnalité retirée avec les seuls HICPxT publiés à t. Chaque flux est comparé au nominal de même date (courbe interpolée), pas à un Bund voisin. Cotations incohérentes (`quote_consistency`) et titres à moins de 6 mois déjà exclus.
- Vivant à t : déjà coté à t et à plus d'un an de l'échéance (comme `bund_rv`). Rien de futur.
- resid_bp = 100·(droite du jour − `b_sa` du titre), la droite étant celle des moindres carrés de `b_sa` en maturité résiduelle (années) sur les titres vivants du jour : > 0 = point mort sous la droite = linker bon marché contre le nominal. Comme `bund_rv`, qui prenait l'écart à la courbe ajustée du jour, le résidu retire niveau et pente ; écart au protocole `bund_rv`, qui décalait ensuite de la médiane des écarts : ici pas de décalage, la droite a déjà sa constante. Une pente pure du point mort donne un résidu nul (`tests/test_linker_rv.py::test_pure_slope_gives_zero_resid`).
- Il faut 3 titres vivants : à 2, la droite passe par les deux points. Avec 3 titres (depuis le 2025-04-15 : 2030, 2033, 2046), le résidu n'a qu'1 degré de liberté : c'est un papillon pondéré par la maturité, les trois z ont la même valeur absolue (2030 et 2046 d'un côté, 2033 de l'autre), par construction : les poids ne dépendent que des écarts de maturité, fixes dans un panier. L'écran l'imprime en une ligne « papillon 2030/2033/2046 ». L'écran dit alors seulement si le 2033 est cher ou bon marché contre ses deux voisins.
- Un titre vivant sans cotation ce jour-là : résidu NaN pour tous (la droite ne change pas de panier), jour sauté par le z. Moins de 3 vivants : NaN (2012-03 → 2015-03).
- z : protocole `bund_rv` (`b62b1a2`), 60 dernières observations valides, celle du jour comprise ; écran |z| > 2. Le z repart à chaque changement de panier (émission, passage sous un an), sinon le saut de la droite passe dans tous les z.
- |z| > 2 est un classement, pas un test à 5 % : le résidu est très persistant (autocorrélation d'ordre 1 médiane 0,985 sur les 19 segments titre × panier de plus de 60 observations), et |z| > 2 touche 13,8 % des 10 625 titre-jours où z est défini, contre 4,6 % sous une loi normale indépendante.
- Données au 2026-12-22 : résidu défini sur 11 746 titre-jours depuis le 2015-03-10. Pas de backtest, de coûts ni de snapshot : un écran, pas une stratégie testée.

## Fiche du matin

Code : `src/daily_sheet.py`, commande `python -m src.daily_sheet --refresh`. Choix de module : `docs/adr/0004-daily-sheet-module.md`.

- Date de référence : un instant avec fuseau, heure de Paris. Une date seule va jusqu'à minuit, exclu : les prix de ce jour, réputés parus à minuit, n'y sont pas.
- Donnée du jour d connue : prix et courbe Bundesbank, à minuit le lendemain (mesuré le 2026-12-23 à 00 h 08 : prix de la veille déjà servis) ; €STR, à 8 h le jour TARGET suivant ; courbe BCE, vers 12 h le jour TARGET suivant ; fixing HICPxT, à `published_on`, ou le 1er de m+2 si cette date manque.
- En retard : dernière donnée antérieure au dernier jour TARGET clos. L'€STR et la courbe BCE le sont chaque matin par construction ; la mention dit alors « délai normal ».
- Prix (KCP) reçu sans son rendement publié (REN) : la valeur reste affichée, mais le contrôle prix-rendement n'a pas pu se faire. La mention « prix non contrôlé » le dit sur le titre, son portage, les courbes ajustées du même jour et les piliers que ce prix sert à interpoler, sauf si leur valeur est vide.
- Fixings : premières publications de `vendor/iice`, dans `b_sa` et `be_ns` aussi. S'il manque le dernier mois réputé connu, les titres gardent une valeur, dont la mention dit que la saisonnalité est estimée sans lui ; les piliers sont vides.
- Dernier mois connu pour un prix du jour d, sur la fiche seulement : un fixing compte à partir du jour TARGET suivant sa parution (`published_on`), jamais pour un prix du jour même, car l'heure de relevé des cotations Bundesbank n'est connue qu'à « vers midi » près et le fixing sort à 11 h. Sans `published_on`, ou si le mois manque dans la copie, règle du 1er de m+2.
- Cette règle ne vaut que pour les jours affichés : titres, courbes ajustées, piliers, saisonnalité. L'historique, les études et les rapports gardent la règle du 1er de m+2. Sur la fiche, le z-score, le signal et les λ de la courbe ajustée la gardent aussi, le jour même compris, sinon l'écart entre les deux règles passerait pour un signal ; si un fixing paraît après le 1er de m+2, ils l'attendent jusqu'au jour TARGET suivant sa parution. Quand le niveau et le signal d'un titre lisent deux mois différents, sa ligne donne les deux. Le portage lit tous les fixings parus à la date de référence.
- Un mois manquant au milieu de l'historique des fixings est une erreur : la commande s'arrête et nomme le mois.
- Limites : les sources de prix ne gardent pas leurs versions, donc une cotation corrigée après coup entre dans une fiche passée ; le calendrier est la copie actuelle, pas celle de la date de référence.
- Facteur du mois : 100·ln S du mois civil de la date de référence (`seasonal_logs`, 5 ans), et sa variation sur un mois. Effet sur un titre : `b_sa` − `b_raw`, en bp.

Portage à un mois d'un Bund€i :
- s = règlement de la négociation, h = s + 1 mois, reporté au jour TARGET suivant. P = prix clean réel pour 100 de nominal, AI = coupon couru réel, R(d) = Ref(d) / Ref(s), r = dernier €STR paru, act/360, constant jusqu'à h.
- Portage en prix = (P + AI(h))·R(h) + coupons payés dans ]s, h], indexés et replacés à r jusqu'à h, − (P + AI(s))·(1 + r·(h − s)/360).
- Prix à terme réel = [(P + AI(s))·(1 + r·(h − s)/360) − coupons] / R(h) − AI(h). Portage en bp = rendement réel ISMA à terme (règlement h) − rendement réel ISMA au comptant (règlement s). Positif : le titre rapporte plus qu'il ne coûte à financer.
- R(h) lit les fixings M−3 et M−2 du mois de h, donc le mois M−1 du mois de s, publié vers le 17 de ce mois : en première moitié de mois le portage est vide, avec la raison. Rien n'est prévu à la place.
- L'indexation est celle réalisée, saisonnalité comprise : un portage fort peut n'être que saisonnier.
- L'€STR est une approximation du repo : un Bund€i recherché (« spécial ») se finance moins cher, et son portage est alors sous-estimé. Ni coûts de transaction, ni marge, ni roulement sur la courbe.
