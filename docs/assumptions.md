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

## Courbe ZC HICPxT synthétique (étape 2)

Aucune cotation publique de swap HICPxT zéro-coupon : la courbe est **synthétique**, tirée du point mort cash des Bund€i, et ne doit pas être lue comme un prix de marché. Toutes ses séries portent `synth` dans leur nom. Code : `src/zc_curve.py`, commande `python -m src.zc_curve build` après `breakeven build`.

Entrées :
- `.team/reports/breakeven/bond_level.parquet` (écrit par `breakeven build`) : par (date, isin), `resid_y` et `b_sa`, point mort cash continu (%) corrigé de la saisonnalité.
- `vendor/iice/HICPXT_EA.csv` : copie des fixings d'inflation-index-conventions-engine (commit et sha256 dans `vendor/SOURCES.toml`, vérifiés par un test). Seules les lignes `vintage = final`, `revision = 0` servent, en base 2015=100 jusqu'à 2025-12 et en base 2025=100 ensuite : avant 2026, les lignes « révision 0 » de la base 2025 sont la série actuelle rebasée, révisions comprises (−56,6 bp en novembre 2018 contre −19,2 bp publiés). La partie 2015 est remise en base 2025 par un facteur constant (100 / moyenne 2025), sans effet sur les variations ni les ratios. Pas de dépendance au package iice.

Notations, pour une date d'observation d : B = mois(d) − 3 (mois de base du swap) ; L = mois(d) − 2 = B + 1, dernier HICPxT connu (règle m+2) ; I_m le fixing du mois m ; ln S(c) le facteur saisonnier du mois calendaire c, moyenne centrée des Δln m/m sur les 10 ans connus à L (`breakeven.seasonal_logs(..., years=10)`).

1. Piliers p ∈ {1, 2, 5, 10} ans. Point mort cash au pilier : interpolation linéaire de `b_sa` en durée résiduelle entre les titres cotés ce jour-là, valeur plate au-delà du titre le plus court ou le plus long (série `extrap_synth_hicpxt_{p}y` = 1). Pas de valeur si un titre en vie (entre sa première et sa dernière cotation retenue) manque ce jour-là, ou s'il reste moins de 2 titres.
2. Taux continu corrigé : z_p = ln(1 + expm1(b_sa,p) − ι_p). ι_p (`IOTA_BP`) est l'écart swap − cash par pilier, constante documentée, 0 par défaut : aucune donnée n'est inventée.
3. Courbe z(t), t en années depuis B : linéaire entre piliers, plate au-delà.
4. Indice attendu : ln Î(B+k) = ln I_B + z(k/12)·k/12 + ln S(B+k) − ln S(B).
5. Taux ZC (annuel) : zc_p = (Î(B+12p) / I_B)^(1/p) − 1. Pour un pilier en années entières, base et fixing final tombent le même mois calendaire : le terme saisonnier s'annule et zc_p = point mort cash − ι_p.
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

### Comparaison à des cotations de titres
`python -m src.egb compare <cotations.csv> [<sortie.csv>]` (fonctions `compare_quotes`, `error_table`) mesure l'écart de la courbe à des cotations quelconques.
- Entrée : CSV `date, bond_id, maturity, coupon` et `price` (clean) ou `yield` (ISMA annuel, %). Émetteur = deux premières lettres de l'ISIN. Coupon annuel, règlement `breakeven._settle` (T+2 jours ouvrés), coupon couru act/act.
- Modèle : flux actualisés sur la courbe Svensson Bundesbank de la date même (estimation de fin de journée, pas de courbe : NaN), convertis en rendement ISMA ; hors DE, plus le dernier `spread_{pays}_de_10y*` mensuel BCE disponible avant minuit UTC de la date (sinon NaN). Le spread 10 ans est appliqué à toutes les maturités : sur la partie courte, l'erreur hors DE mesure surtout cette approximation.
- error_bp = 100·(rendement coté − rendement modèle) ; un prix est converti par le même calcul ISMA que le modèle. Table : par date, émetteur et segment de durée résiduelle (1-3,5 / 3,5-7,5 / 7,5-15 / 15-50 ans → 2y, 5y, 10y, 30y), nombre de cotations et de titres, médiane signée, p95 de l'écart absolu ; moins d'un an exclu.
- Titres nominaux seulement : un indexé (prix réel) donne un écart de l'ordre du point mort.
- Une ligne sans courbe, sans spread ou dont le prix ne se convertit pas en rendement donne NaN ; le CLI en affiche le nombre. `<sortie.csv>` reprend les cotations : des cotations confidentielles s'écrivent hors du repo ou sous `data/` (ignoré par git).

### Points morts par pays
Les seuls indexés présents dans les données du repo sont les Bund€i (`data/raw/linkers/bbssy_linkers.parquet`) : le point mort DE existe déjà (`be_zc`, étape 1). Aucune OAT€i ni BTP€i (NO-GO L0, voir « Point mort ») : pas de point mort FR ni IT.
