# Hypothèses — hicp-swap-commodities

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
- Indexation Bund€i recoupée avec l'émetteur (plan C2, `tests/test_bund_indexation.py`) : `breakeven._ref_index` (HICPxT M−3 et M−2, interpolation quotidienne (j−1)/D) appliqué aux premières publications d'iice, arrondi selon les conditions d'émission (`vendor/iice/conventions/DBR_EI.toml` : troncature à 6 décimales puis arrondi à 5, pour l'indice de référence puis le ratio) et divisé par le Basisindex de chaque titre, redonne les 20 329 valeurs publiées par la Finanzagentur (2016-03-01 → 2026-12, indices de référence et ratios des 5 Bund€i) à 1e-6 près : zéro écart. Sans arrondi, l'écart de ratio reste sous 5,1e-6, l'arrondi des conditions. Le test casse si le lag passe à 2 mois. `breakeven` lit la série Eurostat actuelle, révisions comprises, et non les premières publications ; il ne calcule pas de ratio, seulement des log-ratios de `_ref_index`, où l'arrondi est sans effet.
- Pas d'extrapolation : NaN si la paire de titres encadrante n'est pas cotée. 13 titres-jours aux cotations prix/rendement incohérentes chez la Bundesbank sont exclus.
- Depuis 2023-04, le 10y est interpolé entre le 2033 et le 2046 (13 ans d'écart). Les Δ journaliers sont bruités : corrélation des Δ avec le contrôle construit sur la courbe BCE de 0,53 en journalier (0,43 après 2023-04), 0,86 en hebdo ; en niveau, 0,997 (vérifié le 2026-11-30). Toute conclusion tirée du journalier doit être recoupée en hebdo.
- Cible principale = 10y (σ ΔBE 3,2 bp, 0 saut > 25 bp), 5y exploratoire (σ 4,1 bp, 4 sauts).

- `be_ns` (L8) = nominal Svensson Bundesbank − courbe réelle Nelson-Siegel ajustée chaque jour sur tous les Bund€i (λ fixé à 1,86 an, médiane d'un pré-ajustement libre ; poids 1/duration ; Svensson λ2 = 14 ans les jours à 5 titres si la variance résiduelle baisse). Test de robustesse de `be_zc` (corr Δ 0,985), pas un remplaçant : il n'améliore pas la corrélation avec le contrôle BCE (0,50 contre 0,51). `be_ns` 10y manque début 2015 (< 3 titres, couverture 98,2 %) ; marches de ±4 bp quand un titre entre dans l'ajustement ou en sort.
- Les cotations Bundesbank sont relevées en cours de journée, la courbe BCE en fin de journée : le « bruit » journalier de `be_zc` contre le contrôle BCE est surtout un décalage horaire (autocorrélation des Δ ≈ 0, corrélation 0,50 en journalier contre 0,69 sur 2 jours). Contre des prix de clôture (Brent, séries américaines), le journalier exige une correction de Dimson (t, t−1) ou des Δ sur 2 jours ; l'hebdo reste la référence.

## Fixings HICP
- Eurostat `prc_hicp_midx` est gelé à 2025-12 (passage à l'ECOICOP v2) : utiliser `prc_hicp_minr` pour les fixings HICPxT récents.

## Indicateurs macro et surprises
- 17 indicateurs, 5 140 publications de 2000-01 à 2026-11 (`data/processed/releases.parquet`). Surprise = actual − AR(p) choisi par BIC, estimé uniquement sur les publications strictement antérieures ; pas de consensus de marché, donc la surprise contient une part prévisible par les économistes.
- **Flashs (HICP EA et nationaux)** : faute d'archive structurée des valeurs flash (base temps réel BCE : 21 flashs capturés en 25 ans), `actual` valait la valeur finale (`vintage=latest`), connue environ 2 semaines après le flash : erreur de mesure en event study, look-ahead en ML (décision du 2026-11-30). Depuis L3-bis, les flashs EA retrouvés dans les communiqués Eurostat portent leur vraie valeur (voir plus bas) ; les flashs nationaux restent en valeur finale.
- Dates exactes : US CPI (ALFRED), décisions BCE (301 réunions, dont le 2008-10-08), HICP EA final depuis 2015. Dates reconstruites par règle, à ±1-2 jours ouvrés : flashs, PPI, enquêtes de la Commission. Un event study [−1,+1] n'absorbe que ±1 jour.
- Eurostat : `prc_hicp_manr` et `prc_hicp_midx` sont gelés à 2025-12, d'où `prc_hicp_minr` (dimension `coicop18`). Enquêtes de la Commission en EA21 (EA20 arrêté à 2025-12), PPI en EA20.
- US CPI octobre 2025 jamais publié : trous ≤ 2 mois comblés par interpolation à l'intérieur de l'information déjà publiée uniquement (vérifié, pas de look-ahead).

- **Valeurs flash réelles (L3-bis)** : récupérées dans les communiqués « Euro indicators » d'Eurostat (réutilisation autorisée, décision 2011/833/UE ; collecte au débit autorisé par Eurostat, arrêtée le 2026-12-02 sur blocage 429, reprenable depuis le cache). Couverture : headline 114 mois (complet de 2018-03 à 2026-10, partiel avant, 1er mois 2012-11), core et énergie 31 mois (depuis 2024-02 ; les pages anciennes ne donnent que le titre, donc le headline seul). `vintage=flash` + date exacte du communiqué quand trouvé, sinon valeur finale. Flash = final dans 77 % des mois (headline), écart max 0,1 pt. Les dates exactes s'écartent de la règle d'un jour pour ~37 % des mois ; sur les pages avec colonne « Weights », le taux annuel est l'avant-dernière valeur de la ligne.
- En ML, une feature flash n'est admise que si la part `vintage=flash` de l'indicateur atteint 95 % sur l'échantillon utilisé ; sur le panel public (depuis 2015) aucun flash n'atteint ce seuil, l'interdiction reste en vigueur. La feature « jours jusqu'au prochain flash » est calculée par règle (sans donnée, donc sans look-ahead) et peut avoir un jour d'avance.

## Panel et look-ahead
- Séries clôturant à New York (points morts US `T5YIE`/`T10YIE`, VIX, `DEXUSEU`, WTI) : entrent dans le panel décalées d'un jour ouvré TARGET (`*_l1`). VSTOXX sans source gratuite aux conditions claires : remplacé par le VIX.
- Brent journalier rapporté avec et sans winsorisation 1/99 % (le 2020-04-21, Dated Brent −64 %, est très influent).
- Les coefficients « avec contrôles » (point mort US, nominal DE) sont des effets partiels : ces contrôles portent en partie le même choc pétrolier, d'où des bornes basses du pass-through total.

## Courbe ZC HICPxT synthétique (étape 2)

Aucune cotation publique de swap HICPxT zéro-coupon : la courbe est **synthétique**, tirée du point mort cash des Bund€i, et ne doit pas être lue comme un prix de marché. Toutes ses séries portent `synth` dans leur nom. Code : `src/zc_curve.py`, commande `python -m src.zc_curve build` après `breakeven build`.

Entrées :
- `data/work/breakeven/bond_level.parquet` (écrit par `breakeven build`) : par (date, isin), `resid_y` et `b_sa`, point mort cash continu (%) corrigé de la saisonnalité.
- `vendor/iice/HICPXT_EA.csv` : copie des fixings d'inflation-index-conventions-engine (commit et sha256 dans `vendor/SOURCES.toml`, vérifiés par un test). Seules les lignes `vintage = final`, `revision = 0` servent, en base 2015=100 jusqu'à 2025-12 et en base 2025=100 ensuite : avant 2026, les lignes « révision 0 » de la base 2025 sont la série actuelle rebasée, révisions comprises (−56,6 bp en novembre 2018 contre −19,2 bp publiés). La partie 2015 est remise en base 2025 par un facteur constant (100 / moyenne 2025), sans effet sur les variations ni les ratios. Pas de dépendance au package iice.

Notations, pour une date d'observation d : B = mois(d) − 3 (mois de base du swap) ; L = mois(d) − 2 = B + 1, dernier HICPxT connu (règle m+2) ; I_m le fixing du mois m ; ln S(c) le facteur saisonnier du mois calendaire c, moyenne centrée des Δln m/m sur les 10 ans connus à L (`breakeven.seasonal_logs(..., years=10)`).

1. Piliers p ∈ {1, 2, 5, 10} ans. Point mort cash au pilier : interpolation linéaire de `b_sa` en durée résiduelle entre les titres cotés ce jour-là, valeur plate au-delà du titre le plus court ou le plus long (série `extrap_synth_hicpxt_{p}y` = 1). Pas de valeur si un titre en vie (entre sa première et sa dernière cotation retenue) manque ce jour-là, ou s'il reste moins de 2 titres.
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

Limites :
- Le court terme est surtout extrapolé (mesuré le 2026-12-11 sur 3 205 dates, 2014-04 → 2026-12) : pilier 1y plat 92 % des jours, 2y 76 %, 5y 32 %, 10y jamais. Depuis le 2025-10-16 le titre le plus court est le 2030 (3,3 ans fin 2026) : 1y et 2y valent le point mort de ce titre et le 1y1y égale le 1y. Un forward n'est informatif que si ses deux piliers ont `extrap` = 0.
- t est compté depuis B, la durée résiduelle du titre depuis la date de négociation : écart de 2 à 3 mois sur la position du pilier.
- `b_sa` est désaisonnalisé avec 5 ans d'Eurostat (`breakeven build`), la courbe re-saisonnalise avec 10 ans d'iice : à pilier entier l'écart s'annule, sur les mois intermédiaires il reste de l'ordre du bp.
- L'écart entre Î(B+1), valeur du modèle, et I_{B+1} publié fait l'essentiel du carry 1y (−12,6 bp le 2026-12-10, octobre 2026 publié 0,12 % au-dessus de l'attendu).
- Avant 2016-01, la base 2015=100 est elle-même une série rebasée par Eurostat, pas les premières publications.
- Le facteur de rebasage utilise la moyenne 2025, connue seulement en 2026 : il ne touche que le niveau des `index_*`, pas les taux, forwards ni carry. Au raccord, la variation de janvier 2026 vaut −58,5 bp contre −59,8 bp dans la série actuelle (arrondis du changement de base).
- Prime de liquidité cash contre swap, convexité et indexation quotidienne des Bund€i ne sont pas modélisées au-delà de ι.

### Sensibilité à ι (plan C3)

ι vaut 0 faute de cotation de swap : rien ne le calibre. Pour voir ce qui en dépend, la grille est fixée avant tout calcul : ι ∈ {−30, −20, −10, 0, +10, +20, +30} bp, la même valeur à chaque pilier. Symétrique parce que ni le signe ni la taille de l'écart swap − cash ne sont observés ici ; ±30 bp couvre une prime de liquidité de quelques dizaines de bp ; le pas de 10 bp montre si l'effet est linéaire. ι s'ajoute au point mort cash (étape 2) : ι > 0, un swap au-dessus du cash (prime de liquidité des Bund€i), monte la courbe.

Commande : `python -m src.zc_curve iota` (dernier jour de `bond_level.parquet`, n'écrit rien ; `build` est inchangé). Le 2026-12-10, niveau à ι = 0 (%) puis écart à ι = 0 (bp) :

| ι (bp) | 1y | 2y | 5y | 10y | 1y1y | 5y5y |
|---|---|---|---|---|---|---|
| −30 | −30,00 | −30,00 | −30,00 | −30,00 | −30,00 | −30,00 |
| −20 | −20,00 | −20,00 | −20,00 | −20,00 | −20,00 | −20,00 |
| −10 | −10,00 | −10,00 | −10,00 | −10,00 | −10,00 | −10,00 |
| 0 | 2,098 | 2,098 | 2,072 | 2,070 | 2,098 | 2,069 |
| +10 | +10,00 | +10,00 | +10,00 | +10,00 | +10,00 | +10,00 |
| +20 | +20,00 | +20,00 | +20,00 | +20,00 | +20,00 | +20,00 |
| +30 | +30,00 | +30,00 | +30,00 | +30,00 | +30,00 | +30,00 |

Lecture : ι passe un pour un dans les piliers, exactement par construction (zc_p = point mort cash + ι_p à pilier entier), et dans les forwards à l'ordre 1 : sur les 3 205 dates de 2014-04 à 2026-12, à ι = ±30 bp, l'écart à +ι reste sous 0,013 bp pour le 1y1y et 0,002 bp pour le 5y5y. Un ι parallèle ne change donc pas la pente et déplace tout le niveau. Le carry 1 mois, lui, bouge d'environ +ι/(12·p) : le mois qui entre dans la fenêtre court au taux déplacé (au plus 2,7 bp sur le 1y, 1,4 sur le 2y, 0,5 sur le 5y et 0,3 sur le 10y à ι = ±30 bp sur l'historique). Toute lecture d'un niveau de la courbe synthétique porte cette incertitude de ±ι ; les variations dans le temps n'en dépendent pas tant que ι est constant.

## Nominaux EGB (étape 3)

Code : `src/egb.py`, commandes `python -m src.egb fetch` puis `python -m src.egb build` (après `breakeven fetch`, qui télécharge déjà les paramètres Svensson de la Bundesbank).

### Courbe Bund
- Entrée : `data/raw/nominal/bbk_svensson.parquet` (paramètres B0..B3, T1, T2 de la Bundesbank, quotidiens).
- Piliers T ∈ {1, 2, 3, 5, 7, 10, 15, 20, 30} ans. z(T) = `breakeven.svensson` (taux zéro-coupon continu, %, convention de la Bundesbank) ; D(t) = exp(−z(t)·t/100).
- Taux de rendement au pair, coupon annuel : par(T) = 100·(1 − D(T)) / Σ_{i=1..T} D(i).
- Snapshot `data/snapshots/bund_curve_observations.csv` (clé `bund_nominal_de`) : `bund_zc_{T}y` (% continu) et `bund_par_{T}y` (% annuel), `ref_period` = date, `available_at` = minuit Berlin du lendemain en UTC (même règle que `be_zc`).

### Spreads pays contre Bund : sources examinées (2026-12-11)
| Pays | Source | Maturités | Fréquence, heure | Conditions | Retenu |
|---|---|---|---|---|---|
| FR | Banque de France Webstat, TEC (`FM.D.FR.EUR.FR2.BB.FRMOYTEC{1,2,3,5,7,10,15,20,25,30}.HSTA`, source Euronext), depuis 2004-11 | maturité constante 1 à 30 ans | quotidien, mis à jour le jour même vers 12:30 UTC (observé le 2026-12-09) | accès libre et gratuit, mais l'API des observations exige une clé liée à un compte (`open_with_account` sur data.gouv.fr, 10 000 appels/jour) ; licence de réutilisation non trouvée dans les pages lisibles sans navigateur | **non** : pas de clé dans le repo. À brancher si Ben crée un compte et vérifie la licence |
| IT | Banca d'Italia, table BMK0200 (rendements des titres de référence, quotidien) | 3, 10, 30 ans selon le bulletin | quotidien | consultable seulement par l'interface web Infostat ; aucune API publique documentée | **non** : pas de source quotidienne propre |
| ES | Banco de España, tableau `ti_1_3.csv` (marché secondaire, « bonos y obligaciones del Estado no segregados ») | 3, 5, 10, 15 ans (pas de 2 ni 30 ans propres ; « 1 à 2 ans » est un panier) | quotidien, publié vers 09:10 UTC avec 2 jours ouvrés de retard (fichier du 2026-12-10 arrêté au 2026-12-08) ; jours sans transaction = trou | réutilisation autorisée si fidèle et en citant le Banco de España comme source, calculs dérivés compris (aviso legal) | **oui**, 5 et 10 ans |
| FR, IT, ES, DE | BCE, `IRS` (rendements 10 ans du critère de convergence, `IRS.M.{pays}.L.L40.CI.0000.EUR.N.Z`) | 10 ans | mensuel (moyenne du mois) | données BCE réutilisables en citant la source | **oui**, au mieux mensuel |
| — | Eurostat `irt_lt_mcby_d` (rendements de convergence quotidiens) | 10 ans | — | — | n'existe plus (`ERR_NOT_FOUND_2`, 2026-12-11) |

Le 10 ans du Banco de España est le rendement de référence : sa moyenne mensuelle redonne la série BCE de convergence de l'Espagne à 1 bp près (2025-11 → 2026-11).

### Formules et sorties
- Spread quotidien ES (bp) = 100·(rendement ES(T) − par Bund(T)), T ∈ {5, 10}, les jours où les deux existent. Approché : le titre de référence espagnol n'a pas exactement T ans de durée résiduelle, et le rendement BdE est une moyenne des transactions du jour, la courbe Bundesbank une estimation de fin de journée. La jambe espagnole est la même que dans la série BCE ; l'écart vient du côté allemand : le pair Svensson est au-dessus du Bund de référence, d'où un spread quotidien inférieur de 5 bp en moyenne au spread BCE en moyenne mensuelle (écart-type 3 bp sur 2020-2026, −10,7 bp en novembre 2026).
- Spread mensuel (bp) = 100·(IRS pays − IRS DE) au 10 ans, pour FR, IT, ES : même méthode des deux côtés.
- Snapshot `data/snapshots/egb_spreads_observations.csv` (clé `egb_spreads`) : `spread_es_de_{5,10}y` (quotidien, `available_at` = date + 2 jours de publication à 10:00 UTC, hors week-ends, fériés TARGET, fériés nationaux espagnols à date fixe et Jeudi saint ; une cotation d'un jour férié espagnol compte depuis la veille, comme le 2026-12-08 publié le 10) et `spread_{fr,it,es}_de_10y_m` (`ref_period` = 1er du mois, `available_at` = le 15 du mois suivant, minuit Berlin, en UTC). Pas de 2 ni 30 ans : aucune source publique propre.

### Courbe zone euro toutes notations (BCE)
- Source : BCE, jeu `YC`, paramètres Svensson de la courbe « all euro area central government bonds » `B.U2.EUR.4F.G_N_C.SV_C_YM.{BETA0..BETA3,TAU1,TAU2}` (API `data-api.ecb.europa.eu`, sans clé), téléchargés par `egb fetch` dans `data/raw/egb/ecb_yc_all_svensson.parquet`. Vérifié le 2026-12-14 : quotidienne du 2004-09-06 au 2026-12-11 (5 694 jours, même historique que la courbe AAA `G_N_A` déjà utilisée par `breakeven`) ; les taux `SR_{1,10,30}Y` publiés sont reproduits par `breakeven.svensson` à 1e-8 près.
- Contenu (page BCE « Euro area yield curves ») : obligations en euro des administrations centrales de la zone euro (S.1311), toutes notations Fitch, AAA compris ; coupon fixe ou zéro seulement (indexés, variables, perpétuels et titres à dispositif spécial exclus), durée résiduelle de 3 mois à 30 ans ; rendements à plus de deux écarts-types de la moyenne de leur tranche de maturité retirés.
- Publication : « updated every TARGET business day at noon (12:00 CET) », pour la veille ; une mise à jour peut glisser au jour TARGET suivant. Observé le 2026-12-14 : `Last-Modified` 11:00 UTC, dernière date le vendredi 11. `available_at` = midi Berlin du jour TARGET suivant la date, en UTC (`ecb_available_at`).
- Conditions : données publiées « for public information purposes only », pas destinées au calcul de cotations ni à la recherche d'opportunités de trading ; usage ici : référence de recherche, source citée.
- Limites : courbe **moyenne** de la zone (composition variable ; l'estimation minimise l'écart de rendement des titres retenus, la page ne publie pas de pondération par émetteur, donc un émetteur à nombreuses lignes pèse a priori plus), **pas une courbe pays** : un spread contre elle mélange le risque du pays et le changement de composition du panier. Estimation de fin de journée sur un panier filtré, comme la Bundesbank, mais pas sur les mêmes titres.
- Snapshot `data/snapshots/ea_curve_observations.csv` (clé `ecb_nominal_ea`) : `ea_zc_{T}y` (% continu) et `ea_par_{T}y` (% annuel), mêmes piliers et formules que la courbe Bund.
- Spreads quotidiens (bp, sur les taux au pair, jours communs), ajoutés à `egb_spreads` : `spread_ea_aaa_{T}y` = toutes notations − AAA BCE, `spread_ea_de_{T}y` = toutes notations − Bund Bundesbank (T ∈ PILLARS), `spread_es_ea_{5,10}y` = rendement ES Banco de España − toutes notations. `available_at` = la plus tardive des publications d'entrée (BCE, ou BdE pour l'Espagne).

### Comparaison à des cotations de titres
`python -m src.egb compare <cotations.csv> [<sortie.csv>]` (fonctions `compare_quotes`, `error_table`) mesure l'écart de la courbe à des cotations quelconques.
- Entrée : CSV `date, bond_id, maturity, coupon` et `price` (clean) ou `yield` (ISMA annuel, %). Émetteur = deux premières lettres de l'ISIN. Coupon annuel, règlement `breakeven._settle` (T+2 jours ouvrés), coupon couru act/act.
- Modèle : flux actualisés sur la courbe Svensson Bundesbank de la date même (estimation de fin de journée, pas de courbe : NaN), convertis en rendement ISMA ; hors DE, plus le dernier `spread_{pays}_de_10y*` mensuel BCE disponible avant minuit UTC de la date (sinon NaN). Le spread 10 ans est appliqué à toutes les maturités : sur la partie courte, l'erreur hors DE mesure surtout cette approximation.
- error_bp = 100·(rendement coté − rendement modèle) ; un prix est converti par le même calcul ISMA que le modèle. Table : par date, émetteur et segment de durée résiduelle (1-3,5 / 3,5-7,5 / 7,5-15 / 15-50 ans → 2y, 5y, 10y, 30y), nombre de cotations et de titres, médiane signée, p95 de l'écart absolu ; moins d'un an exclu.
- Titres nominaux seulement : un indexé (prix réel) donne un écart de l'ordre du point mort.
- Une ligne sans courbe, sans spread ou dont le prix ne se convertit pas en rendement donne NaN ; le CLI en affiche le nombre. `<sortie.csv>` reprend les cotations : des cotations confidentielles s'écrivent hors du repo ou sous `data/` (ignoré par git).

### Points morts par pays
Les seuls indexés présents dans les données du repo sont les Bund€i (`data/raw/linkers/bbssy_linkers.parquet`) : le point mort DE existe déjà (`be_zc`, étape 1). Aucune OAT€i ni BTP€i (NO-GO L0, voir « Point mort ») : pas de point mort FR ni IT.

## Valeur relative Bund (étape 4)

Code : `src/bund_rv.py`, commandes `python -m src.bund_rv fetch`, `build`, `screen`, `backtest` (après `breakeven fetch`).

### Source par titre (examinée le 2026-12-12)
- **DE, retenu** : Bundesbank, flux `BBSSY` (« Kurse und Renditen börsennotierter Bundeswertpapiere »), API publique sans clé, `https://api.statistiken.bundesbank.de/rest/data/BBSSY/D.KCP+KDP+REN.EUR...A`. Par ISIN et par jour : prix clean (`KCP`), prix avec coupon couru (`KDP`, depuis 2022-06 seulement), rendement ISMA (`REN`), libellé avec coupon et année d'échéance (pas la date exacte). Bunds, Bobls, Schätze, Bund€i ; 130 ISIN de 1993 à la veille, mais seuls les titres échus depuis 2022 environ y restent : 23 titres en 2015, 76 en 2026 (biais de survie, la partie courte manque avant 2020). Pas de Bubills.
- FR : AFT derrière Cloudflare (accès automatisé refusé), Banque de France Webstat ne publie que des TEC à maturité constante, avec clé. Pas de série par OAT publique et gratuite.
- IT : MEF (résultats d'adjudication, coefficients d'indexation), Borsa Italiana MOT en pages HTML seulement. Pas d'API par BTP.
- ES : Banco de España, rendements de référence par maturité (`ti_1_3`) ; par ISIN, seulement le bulletin quotidien BME en PDF. Non exploitable proprement.
- NL : DSTA, fichier « Yields on DSLs from 2010 onwards » (tableur ODS par DSL, mis à jour chaque mois) : candidat le plus sérieux hors DE, non construit.

### Titres
- Écartés : séries « jüngste » (ISIN `000000WT…`) et indexés. Titres verts gardés, repérés par « grün » dans le libellé (le vert 0 % 2030 `DE0001030708` n'est pas repéré : libellé sans la mention).
- Échéance déduite, l'API ne donnant que l'année : pour un titre à coupon, le jour qui redonne le coupon couru publié (`KDP − KCP`, règlement T+2, act/act) sur les 15 dernières cotations de l'année précédant l'échéance, prises après le premier détachement de coupon vu ; pour un zéro-coupon (ou sans `KDP`), le jour qui redonne le rendement publié depuis le prix, à plus d'un an de l'échéance. Vérifié sur 19 titres d'échéance connue. Un titre à coupon échu avant 2023 (sans `KDP`) n'a sa date qu'à quelques jours près, ce qui déplace son rendement de moins de 1 bp (au-delà, le contrôle le rejetterait). Non résolu : le nouveau 7 ans `DE000BU27022` (émis en octobre 2026, encore dans sa première période de coupon), rejeté par le contrôle ci-dessous.
- Première période de coupon irrégulière : le premier flux est corrigé de l'écart entre couru publié et couru régulier.
- Contrôle : rendement ISMA recalculé depuis le prix à plus de 1 bp du rendement publié → cotation rejetée (0,3 % des cotations depuis 2015).

### Courbe : Svensson Bundesbank, décalée chaque jour
- Modèle = rendement ISMA des flux actualisés sur la courbe Svensson Bundesbank du jour (estimée sur ces mêmes titres fédéraux cotés), plus un décalage parallèle par date égal à la médiane des écarts du jour (titres à plus d'un an).
- Pourquoi pas une courbe propre : jusqu'en 2021 la courbe Bundesbank colle aux cotations BBSSY (écart médian du jour −0,1 à −0,8 bp, écart absolu médian 1 à 2 bp). Depuis 2022, elle passe 3 à 5 bp au-dessus de presque tous les titres ; le décalage du jour ramène l'écart absolu médian à 2 bp et le biais par segment à 2 bp au plus. Ce qui reste est surtout un effet coupon (zéro-coupons 2 bp plus chers que la médiane, coupons > 2,5 % 1,6 bp moins chers, 2024-2026) qu'une Svensson réestimée ne retirerait pas non plus ; le z-score, centré sur l'historique du titre, le neutralise.
- resid_bp = 100·(rendement coté − modèle) : > 0 = bon marché.

### z-score, carry, roll, trades de courbe
- z = (x − moyenne) / écart-type sur les 60 dernières cotations valides du titre, celle du jour comprise ; rien après la date. Une cotation rejetée compte comme absente (ni z, ni trou dans les jours suivants).
- Carry 3 mois (bp de rendement) = rendement à terme − rendement comptant, prix à terme = prix sale · exp(r·h) − coupons reçus capitalisés, r = taux zéro Svensson 3 mois (proxy du repo GC ; pas de spécialités). Roll 3 mois = rendement modèle aujourd'hui − rendement modèle du même titre vieilli de 3 mois sur la même courbe. Positifs = gain d'un titre détenu.
- Trades sur taux zéro Svensson : 2s10s = z10 − z2, 5s30s = z30 − z5, 2s5s10s = 2·z5 − z2 − z10 (bp). Carry et roll de la position qui gagne si la valeur monte, sensibilités égalisées : −Σ poids·(roll + carry) des points, roll(T) = z(T) − z(T − h), carry(T) = (z(T) − z(h))·h/(T − h), h = 0,25.
- Sorties : `data/processed/bund_rv.parquet` (titre × date), `data/processed/bund_rv_trades.parquet`, snapshot `data/snapshots/bund_rv_observations.csv` (clé `bund_rv`) : `bund_rv_{isin}_{resid_bp,z,carry3m_bp,roll3m_bp}` et `bund_{2s10s,5s30s,2s5s10s}_{zc_bp,z,carry3m_bp,roll3m_bp}`, `available_at` = minuit Berlin du lendemain (heure de publication BBSSY non mesurée). Environ 100 Mo.

### Backtest
- Règle fixée avant tout résultat (commit `7300b16`) : |z| > 2 à la date t → position −signe(z) exécutée à la cotation suivante ; sortie à la cotation qui suit le premier changement de signe de z, ou 20 cotations après l'entrée. Un trade à la fois par série ; un trade ouvert en fin d'échantillon est écarté. Une cotation rejetée pendant un trade est sautée : le trade continue à la cotation valide suivante, comptée dans les 20.
- Univers choisi d'après l'avenir : BBSSY ne garde que les titres échus depuis 2022 environ (voir Source). Avant 2020, le backtest ne voit donc que les titres qui ont survécu, surtout des longs.
- Gain = variation de l'écart (titres) ou du spread (trades) en bp, sans coûts de transaction ni carry. Aucun paramètre estimé : tout l'échantillon est hors échantillon pour la règle ; la table par année d'entrée en montre la stabilité. Le t affiché suppose des trades indépendants, ce qu'ils ne sont pas (titres corrélés un même jour).
- Les prix BBSSY sont des cours de bourse quotidiens, pas des prix exécutables : un gain moyen inférieur à la fourchette n'est pas un gain (voir « Backtest après coûts »).

### Backtest après coûts
Commande : `python -m src.bund_rv backtest --costs`. Même règle, mêmes trades ; titres seulement (les trades de courbe n'ont pas de maturité).
- Tranches de maturité résiduelle à l'entrée (`years` du panneau) : 1-2 (le panneau exclut les titres à moins d'un an), 2-5, 5-10, 10-15 ans et 15 ans et plus (les 30 ans neufs ont jusqu'à 31,6 ans). Périodes d'entrée : avant 2022, 2022 et après.
- Coût = un bid-offer complet par aller-retour (moitié à l'entrée, moitié à la sortie). Bid-offer en centimes de prix pour 100 de nominal, converti en bp de rendement par la DV01 du titre à l'entrée : bp = centimes × 0,01 / DV01, DV01 = −dP/dy du prix sale ISMA pour 1 bp. Point mort par tranche : en bp, le gain brut moyen ; en centimes, Σ gains / Σ (bp par centime).
- Cas bas (centimes) : 0,5 / 1 / 1,8 / 1,8 / 2. Écart d'un échelon du future le plus proche, Eurex, « Price quotation and minimum price change » (https://www.eurex.com/ex-en/markets/int/long-term-interest-rates/fix/government-bonds/Euro-Schatz-Futures-34678, lu le 2026-12-12) : Schatz 0,005, Bobl 0,01, Bund 0,01, Buxl 0,02 point de pourcentage ; plancher, le comptant n'est pas plus serré que le future. Pour 5-10 et 10-15 ans, la médiane mesurée du comptant 10 ans de référence, Finanzagentur, BUND Market Fact Sheet (https://www.deutsche-finanzagentur.de/fileadmin/user_upload/Institutionelle-investoren/auktionen/bund_fact_sheet.pdf, version de novembre 2026) : « median of 1,8 € cents within 10-year benchmark bonds in 2025 ».
- Cas haut (centimes) : 6,57 / 7,78 / 19,39 / 65,99 / 65,99. Fourchette cotée moyenne sur MTS des Bunds achetés par le PSPP, 9 mars 2015 au 31 octobre 2016 : Schlepper, Riordan, Hofer, Schrimpf, « Scarcity effects of QE: a transaction-level analysis in the Bund market », Bundesbank Discussion Paper 06/2017, table 5 (https://www.bundesbank.de/resource/blob/704090/c97d449cae0181a86b247006f511ad0d/472B63F073F071307366337C94F8C870/2017-03-30-dkp-06-data.pdf). Tranches du papier : 0-3,5 (6,57), 3,5-7,5 (7,78), 7,5-12,5 (19,39), plus de 12,5 ans (65,99) ; chaque tranche d'ici prend la plus large des tranches du papier qu'elle chevauche. La colonne, « bid-ask spread in basis points » dans le papier, est en bp du nominal, donc en centimes pour 100, pas en bp de rendement : rapportée à la fourchette relative (6,13 / 6,91 / 13,53 / 41,05 bp du milieu), elle redonne des prix de 107 à 161, ceux des titres à coupon de l'époque. Période de rareté sous QE, titres hors référence compris : cas pessimiste.
- Contexte, non utilisé dans les chiffres : Bundesbank, Monthly Report octobre 2022, « Market conditions for Bunds in the context of monetary policy purchases and heightened uncertainty » (https://www.bundesbank.de/resource/blob/900054/ba4dfe548a3193d833d7ade4dc7434e3/mL/2022-10-marktverfassung-bundeswertpapieren-data.pdf) : la fourchette relative s'élargit d'environ 5 bp (annonce PSPP) et 7,5 bp (annonce PEPP) le jour de l'annonce.
- Non compté : la couverture. La règle porte sur l'écart à la courbe ; un vrai trade couvre la duration (future ou titres voisins), dont le coût s'ajoute. Ni carry, ni repo spécial, ni taille : des fourchettes à l'écran, pas pour une taille de bloc.
- Résultat (BBSSY au 2026-12-11, 3530 trades) : gain brut moyen 0,34 bp (5-10 ans) à 1,54 bp (1-2 ans). Cas bas : net positif partout, de +0,08 bp (5-10 ans, point mort 2,4 centimes, à peine au-dessus de la médiane 10 ans mesurée) à +1,18 bp (1-2 ans). Cas haut : net négatif partout (−1,8 à −4,6 bp). Points morts : 2,2 / 1,9 / 2,4 / 7,7 / 14,3 centimes.

### Backtest couvert (protocole H1)
Écrit et commité le 2026-12-13 (c6245c4), avant le code qui calcule un chiffre couvert (bd1baad). Les dates de commit sont locales et les quatre commits ont été poussés ensemble : git seul ne prouve pas l'ordre ; la preuve externe est le protocole déposé dans la tâche `task_f7a2fdb27f1b`, antérieure au code (registre des essais : `docs/specs-tried.md`, lignes H1 et F1). Commande : `python -m src.bund_rv backtest --hedged`. Le signal ne change pas (|z| > 2 sur 60 cotations, exécution à la cotation suivante, sortie au changement de signe de z ou après 20 cotations) ; seule la mesure du gain change.

**Issue la plus probable, écrite avant le calcul : « non démontré » ou « ne paie pas ».** Le gain brut non couvert (R4) est de 0,3 à 1,5 bp par trade ; la couverture ajoute deux jambes de coût et le bruit des voisins.

Couverture :
- Jour d'entrée a : S = titre à la maturité résiduelle la plus proche strictement sous celle de la cible i, L = la plus proche strictement au-dessus, tous deux avec une cotation valide en a, cible exclue. Valide = cotation retenue par le contrôle prix/rendement (`yield` non NaN) ; les titres à moins d'un an ne sont pas dans le panneau. Un jumeau de même échéance (titre vert) n'est ni sous ni au-dessus : jamais retenu.
- Poids en unités de DV01, fixes jusqu'à la sortie : w_L = (T_i − T_S)/(T_L − T_S), w_S = 1 − w_L, T = `years` en a. Sans S : L seul, w_L = 1. Sans L (cible la plus longue, choix pris par symétrie) : S seul, w_S = 1. Ces trades sont marqués `couv_1_jambe` ; leur part est publiée par tranche.
- Spread s = y_i − w_S·y_S − w_L·y_L sur les rendements cotés (bp). Gain couvert, en bp par unité de DV01 de la cible : side × (s_e − s_a), même signe que `pnl_bp` (side = −signe(z)). Une jambe sans cotation valide en e prend sa cotation valide suivante ; une jambe qui n'en a plus (sortie du panneau à moins d'un an, ou fin des données) fait écarter le trade, et le nombre de trades écartés est publié par tranche.
- Coût : un bid-offer complet par jambe et par aller-retour, Σ sur i, S, L de |w| × centimes(tranche de la jambe) × bp_par_centime(jambe), w_i = 1, bp_par_centime = 0,01 / DV01 de la jambe en a ; tables `COST_CENTS` bas et haut inchangées (« Backtest après coûts »). Net bas et net haut.
- Carry au zéro Bund 3 mois (proxy du repo GC, comme le carry du panneau), colonne secondaire hors décision : −side × (carry_i − w_S·carry_S − w_L·carry_L) × cotations tenues / 63, carry 3 mois du panneau en a, cotations tenues = cotations valides de la cible de a (exclue) à e (incluse).

Échantillons :
- Confirmatoire : entrées (date a) du 2021-07-01 au 2026-11-30 (panneau complet à partir du 2021-06-10).
- Entrées antérieures : même table publiée à part, étiquette « exploratoire, univers de survivants ». Entrées du 2026-12-01 au 2026-12-12 : dans aucune des deux.
- La tranche (1-2, 2-5, 5-10, 10-15, 15 ans et plus) est celle de la cible en a. Le 1-2 ans n'a aucun statut à part dans l'historique : une tranche parmi cinq sous Holm ; « la meilleure » est exploratoire.

Test (trades non indépendants, jamais de t naïf par trade) :
- Par tranche, série mensuelle = moyenne du gain net par trade de chaque mois d'entrée ; un mois sans trade est absent (retards comptés en positions de la série, pas en mois calendaires).
- Test t unilatéral sur la moyenne de cette série, variance de Newey-West à 2 retards (noyau de Bartlett, `src.ml.nw_variance`), p de Student à n − 1 degrés de liberté.
- Deux familles de conclusions, Holm à 5 % sur les 5 tranches dans chacune : « paie » (H1 : moyenne nette du coût haut > 0) et « ne paie pas » (H1 : moyenne nette du coût bas < 0).
- Conclusion par tranche : « paie » si moyenne nette haut > 0 avec p Holm < 0,05 ; « ne paie pas » si moyenne nette bas < 0 avec p Holm < 0,05 ; sinon « non démontré, dépend du coût réel ». Le screen paie seulement si au moins une tranche paie.
- Point mort couvert en centimes par jambe (même nombre de centimes sur chaque jambe) : c tel que la moyenne mensuelle de (brut − c × Σ|w|·bp_par_centime) soit nulle, soit c = moyenne(brut mensuel) / moyenne(Σ|w|·bp_par_centime mensuel) ; intervalle à 95 % par la méthode delta, variance Newey-West à 2 retards du résidu mensuel, quantile de Student à n − 1 degrés de liberté.
- Les moyennes publiées sont celles de la série mensuelle (ce qui est testé), pas la moyenne par trade.

Diagnostics hors décision : mêmes tables avec entrée retardée de 1 puis 2 cotations (signal en t, entrée à la 2e ou 3e cotation valide suivante, sortie selon la même règle comptée depuis l'entrée retardée) ; gain couvert, net bas et net haut par année d'entrée sur tout l'historique.

Suivi en avant (F1), seul test qui peut confirmer :
- Entrées à partir du 2026-12-13 (date du commit du protocole) sur les nouvelles cotations BBSSY ; un trade ouvert avant cette date n'en fait pas partie.
- Test primaire unique : 1-2 ans couvert, net du coût bas, t unilatéral à 5 % (Newey-West 2 retards sur la série mensuelle, sans Holm).
- Durée n_mois = (2,49 × σ_m / μ)² mois (puissance 80 % à 5 % unilatéral), μ et σ_m = moyenne et écart-type de la série mensuelle du 1-2 ans couvert net bas sur l'échantillon confirmatoire, fixée par commit avant le premier trade suivi. Si μ ≤ 0, aucune durée n'a de puissance : le suivi est sans objet.
- Lancer : `python -m src.bund_rv fetch && python -m src.bund_rv build && python -m src.bund_rv backtest --hedged --track`. Rien n'est planifié ; la décision se lit seulement quand n_mois mois se sont écoulés.

Hors de portée (rien de tout cela n'est mesuré) : prix exécutables (BBSSY = cours de bourse quotidiens), vrai bid-offer des titres hors référence, repo spécial (le carry est financé au zéro Bund 3 mois, proxy du GC), couverture par futures, taille et impact de marché, partie courte avant 2020 et univers complet avant mi-2021 (biais de survie de l'API).

Résultat H1 (BBSSY au 2026-12-11, premier calcul couvert, tête bd1baad ; sortie complète dans la PR) :

| Tranche | Trades / mois | Brut couvert (bp) | Net bas | Net haut | Verdict | Point mort, centimes par jambe [IC 95 %] | couv_1_jambe | Écartés |
|---|---|---|---|---|---|---|---|---|
| 1-2 ans | 297 / 59 | 0,65 | −0,07 | −8,70 | non démontré (p Holm « ne paie pas » 0,38) | 0,46 [0,16 ; 0,76] | 8,1 % | 18 |
| 2-5 ans | 626 / 64 | 0,08 | −0,56 | −5,00 | ne paie pas | 0,13 [−0,00 ; 0,26] | 0 % | 0 |
| 5-10 ans | 630 / 64 | 0,02 | −0,54 | −6,13 | ne paie pas | 0,06 [−0,38 ; 0,51] | 0 % | 1 |
| 10-15 ans | 154 / 47 | 0,05 | −0,30 | −12,21 | ne paie pas | 0,24 [−0,44 ; 0,92] | 0 % | 0 |
| 15 ans et plus | 354 / 60 | 0,06 | −0,20 | −8,48 | ne paie pas | 0,46 [−0,07 ; 0,98] | 9,3 % | 0 |

- **Le screen ne paie pas sur l'historique** : aucune tranche ne paie ; quatre sur cinq « ne paient pas » même au coût bas (p Holm < 0,001). Le 1-2 ans reste « non démontré » : son point mort (0,46 centime par jambe) est sous le coût bas de ses jambes (0,5 centime en 1-2 ans, 1 centime en 2-5 ans).
- La couverture retire l'essentiel du gain : brut moyen 0,02 à 0,65 bp contre 0,34 à 1,54 bp sans couverture (R4), corrélation 0,36 par trade entre les deux (ligne « Corrélation » de `backtest --hedged`). Le retour à la moyenne mesuré en R1-R4 était surtout celui d'un segment entier de la courbe contre la Svensson, que les voisins portent aussi, pas celui d'un titre contre ses voisins.
- Carry du barbell (zéro Bund 3 mois, proxy GC) : −0,005 à +0,03 bp, sans effet.
- Suivi F1 : μ = −0,07 bp par mois sur le 1-2 ans net bas, donc n_mois sans objet (`N_MOIS = nan`) ; `--track` le dit et ne conclura jamais.
- Diagnostics : entrée retardée de 1 ou 2 cotations, mêmes verdicts (1-2 ans net bas +0,02 et +0,03 bp, non démontré ; les quatre autres ne paient pas). Par année, net bas négatif chaque année de 2015 à 2026 (−0,21 à −0,53 bp par trade). Exploratoire (entrées avant 2021-07-01) : les cinq tranches « ne paient pas ».
- Trades écartés (colonne `dropped`) : 18 du 1-2 ans (6 %) et 1 en 5-10 ans. Raison, vérifiée par un calcul ponctuel hors commande (dernière cotation valide de chaque jambe avant la sortie) : pour les 18, la jambe S est à 0,93-1,00 an de son échéance à la sortie, donc hors panneau ; le 5-10 ans est le 2022-06-16, jour sans autre cotation valide. Tous dans la seule tranche « non démontré ». Choisir S parmi les titres encore à plus d'un an à a + 20 cotations les garderait : ce serait un nouvel essai, à inscrire d'abord dans `docs/specs-tried.md`.

## Futures Bund Eurex

Hypothèses détaillées dans `docs/bund-futures.md` (« Formules », « Limites ») : facteur de conversion selon la formule Eurex à coupon annuel, début des intérêts déduit du couru BBSSY ; repo = €STR pris comme GC ; prix BBSSY et settlement Eurex non synchrones, donc base nette et repo implicite non exécutables ; pas d'option de livraison ; historique limité aux ≈ 53 séances qu'Eurex garde.

## Adjudications EGB

Hypothèses détaillées dans `docs/auctions.md` (« available_at », « Ce qui n'est pas en v1 », « Pièges connus ») : `available_at` fixé par règle (DE 12:00 Berlin, ES 13:00 Madrid) faute de relevé en direct ; ES sans ISIN (échéance + coupon) ; doublons et ratios publiés gardés tels que publiés ; étude de concession exploratoire, sous biais de survie BBSSY.

## Couverture RFQ en futures

Hypothèses détaillées dans `docs/rfq-hedge.md` (« Choix d'application du protocole », « Limites ») : futures de développement synthétiques (CTD / facteur, base nette nulle, pas d'option de switch) ; financement et repo au zéro Svensson 3 mois ; cotations filtrées comme `bund_rv` ; biais de survie BBSSY ; ni coût d'exécution ni appels de marge ; test 2023-2026 lu une seule fois.
