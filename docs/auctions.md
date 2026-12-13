# Adjudications EGB (v1 : DE, ES) et concession d'adjudication Bund

Module : `src/auctions.py` (`python -m src.auctions fetch|build|concession`). Conception : rapport
`~/Archive/egb/egb_auction_sources-20261213.md` (sources ouvertes le 2026-12-13). Données publiques seulement.

## Sources

| Bureau | Fichier | Historique | Identifiant du titre |
|---|---|---|---|
| DE Finanzagentur | XLSX unique `emissionshistorie_en.xlsx` (« Auction Results since 1999 ») | 1999 → | ISIN |
| ES Tesoro Público | une fiche HTML par adjudication, archive `resultados-subastas-anteriores` (paginée) | 2014-01 → | aucun ISIN : échéance + coupon |

- Conditions : Finanzagentur, reproduction avec mention de la source ; Tesoro, réutilisation fidèle avec mention de la
  « D.G. del Tesoro y Política Financiera ».
- Relevé poli : 1 requête/s (`flash_vintages.Fetcher`, même règle que les flashs). ES : toutes les pages de liste sont
  relues à chaque `fetch`, seules les fiches inconnues sont téléchargées.
- Brut : `data/raw/auctions/de_emissionshistorie_en.xlsx` (octets servis) et `data/raw/auctions/es_entries.parquet`
  (paires étiquette / texte de chaque fiche, avec URL et heure de relevé).

## Forme des données

Lignes d'observation longues, comme `src/egb.py` : `data/processed/auctions.parquet`, une ligne par adjudication,
titre et mesure.
- `series_id = auction_{office}_{label}_{field}` ; `label` = ISIN (DE) ou `AAAAMMJJ_coupon` (ES, `AAAAMMJJ` pour
  les Letras). Clé unique (`series_id`, `date`), vérifiée par `schema.check_frame` avant écriture.
- Colonnes : `date` (jour d'adjudication), `series_id`, `field`, `value`, `available_at` (UTC), `office`,
  `instrument`, `isin` (NaN pour ES), `label`, `coupon` (%), `maturity`, `new_or_reopening` (DE), `procedure` (DE :
  Auc, M-A, OH, Syn), `source_url`, `retrieved_at` (UTC).
- Mesures (`field`) : `offered_eur_m` (DE), `bid_eur_m`, `allotted_eur_m` (ES : 1er tour), `noncomp_eur_m`,
  `retained_eur_m` (DE), `bid_to_cover` (publié), `avg_price` (ES : ex-coupon), `low_price` (DE : prix le plus bas
  accepté ; ES : prix de coupure), `avg_yield`, `stop_yield` (ES), `tail_price = avg_price − low_price`.
- Instruments : DE `bund`, `bobl`, `schatz`, `bubill`, `green`, `ilb` ; ES `bono`, `obligacion`, `bono_ei` (toutes
  les fiches « indexadas »), `letra`. Les 2 lignes `USD-Bond` du XLSX DE sont écartées (montants en USD).
- Instantané `data/snapshots/auction_observations.csv` (forme partagée, `SOURCES.toml`).
- Le Tesoro publie 5 adjudications sous deux fiches identiques (2018-2023) : le doublon identique est retiré, un
  doublon aux chiffres différents ferait échouer `check_frame`. Une fiche (2015-07-16) a un cover ratio publié (1,57)
  différent de demandé / alloué (1,52) : gardé tel que publié, signalé par `build`.
- ES : `es_number` lit le dernier séparateur comme décimale. Dans le brut du 2026-12-13, aucun montant stocké n'a la
  forme ambiguë « 1.500 » : les 66 valeurs à 3 chiffres après le séparateur sont des 2e tours (non stockés, point
  décimal) ou des non-compétitifs à virgule décimale (« 0,002 »), lus correctement.
  `parse_es` refuse désormais un montant stocké de forme « 1.500 » au lieu de le lire 1,5.
- DE : une ligne OH de Bubill (2025-05-13) a un volume de −500 M€ : gardée telle que publiée (hors étude).

### available_at

- Historique DE : jour d'adjudication 12:00 Europe/Berlin, en UTC (clôture 11:30, XLSX vu à 11:40 CET une seule fois).
- Historique ES : jour d'adjudication 13:00 Europe/Madrid, en UTC (le Tesoro dit seulement « le jour même »).
- Ces deux heures sont des `shortcut:` dans le code. **Étape suivante** : relevé en direct toutes les 5 min les jours
  d'adjudication, `available_at` = première heure où la valeur est vue. Pas de relevé en direct en v1.

### Ce qui n'est pas en v1

2e tour ES, ISIN ES (table coupon/échéance → ISIN à trouver), calendriers, IT, NL, FR (Cloudflare), modèle local.

## Étude : concession d'adjudication sur la courbe Bund

Protocole fixé avant tout résultat, commité seul (f3f98ac) avant le code de l'étude (c68ab73). Git ne prouve pas
l'heure du run (commits rebasés puis poussés ensemble) ; la trace externe est la tâche task_2b1356936a2f. Un seul
lancement ; résultats **exploratoires**. Toute variante ultérieure (fenêtres, seuils, échantillon) est étiquetée
comme telle et ne remplace pas ce run.

**Question.** Le titre mis en adjudication se dégrade-t-il contre la courbe avant l'adjudication et se redresse-t-il
après ? Le mouvement dépend-il de la qualité de l'adjudication ?

**Échantillon.**
- Adjudications DE de `instrument` ∈ {bund, bobl, schatz} (sans green, ilb, bubill), `procedure` ∈ {Auc, M-A} :
  réouvertures sur portefeuille propre (OH) et syndications (Syn) exclues.
- Date d'adjudication ≥ 2015-01-02 (début de `bund_rv`) ; ISIN présent dans `data/processed/bund_rv.parquet`.

**Mesures** (bp, sur `resid_bp` de `bund_rv` : rendement coté − courbe Svensson Bundesbank décalée, > 0 = bon marché).
- T = jour d'adjudication ; T±k = k-ième cotation valide (`resid_bp` non NaN) du même ISIN avant ou après T.
  Il faut une cotation valide à T, sinon l'événement n'a pas de mesure.
- Concession = `resid_bp(T−1) − resid_bp(T−5)` du même ISIN (> 0 : le titre se dégrade avant l'adjudication).
- Redressement = `resid_bp(T+5) − resid_bp(T)` (< 0 : le titre se redresse après).
- Une nouvelle émission n'a pas de cotation avant T : pas de concession, redressement seulement si cotée à T.

**Régresseurs** (fixés ici).
- `bid_offer` = offres totales / volume offert (< 1 : techniquement non couverte). Retenu plutôt que le bid-to-cover
  publié : celui-ci est arrondi à 0,1 et son dénominateur (alloué) dépend de la rétention, déjà en régresseur.
- `tail_bp` = (`avg_price − low_price`) / DV01, DV01 = `bund_rv._dv01(coupon, échéance, T, avg_yield)` (points de
  prix pour 1 bp au règlement de T).
- `retained_share` = volume retenu / volume offert.

**Statistiques.**
- Par instrument (bund, bobl, schatz) et toutes ensemble : n, moyenne (bp), t de Newey-West (régression sur une
  constante, covariance HAC à 4 retards, événements triés par date).
- Régressions groupées bund + bobl + schatz : concession puis redressement sur constante + `bid_offer` + `tail_bp` +
  `retained_share`, MCO, HAC à 4 retards ; événements avec une valeur manquante écartés.

**Pièges connus.**
- Survivance : BBSSY ne garde que les titres en vie vers 2022 ; les titres échus avant n'ont pas de cotation, donc
  les adjudications 2015-2021 de Schatz et Bobl déjà échus manquent. L'échantillon penche vers les titres longs et
  récents. Le run donne la couverture par année.
- Les cotations Bundesbank sont relevées après la clôture de 11:30 : la cotation de T est postérieure à
  l'adjudication, ce qui convient au redressement et exclut T de la concession.
- Prix DE publiés à 0,01 : le tail est discret (souvent 0 ou 0,01 point).
- Fenêtres qui se chevauchent entre adjudications rapprochées du même segment : d'où Newey-West, pas un t naïf.

## Résultats du run du 2026-12-13 (exploratoire)

Un seul lancement, sur le protocole ci-dessus (commité avant le code). `bund_rv` reconstruit le même jour (118 titres).

| mesure | instrument | n | moyenne (bp) | t NW |
|---|---|---|---|---|
| concession | bobl | 93 | 0,12 | 0,57 |
| concession | bund | 422 | 0,13 | 1,98 |
| concession | schatz | 67 | 0,01 | 0,05 |
| concession | toutes | 582 | 0,12 | 1,79 |
| redressement | bobl | 112 | −0,27 | −1,84 |
| redressement | bund | 456 | −0,08 | −1,51 |
| redressement | schatz | 91 | −0,43 | −1,59 |
| redressement | toutes | 659 | −0,16 | −2,74 |

- Le signe va dans le sens attendu (dégradation avant, redressement après), pour 0,1 à 0,4 bp : du même ordre que le
  bid-offer bas converti en bp, très sous le haut. Rien de négociable à ce stade ; pour le Bund l'écart au coût bas
  est mince (0,13 contre 0,17 bp).
- Bid-offer en bp (ajout après le run, sur revue ; hors protocole) : `bund_rv.COST_CENTS` par tranche de maturité
  résiduelle, × 0,01 / `_dv01` du titre à T au rendement moyen, médiane des événements mesurés :

  | instrument | bas (bp) | haut (bp) |
  |---|---|---|
  | bund | 0,17 | 3,32 |
  | bobl | 0,34 | 3,68 |
  | schatz | 0,49 | 3,78 |
  | toutes | 0,19 | 3,65 |
- Régressions groupées : aucun régresseur n'a |t| > 2 (concession : `bid_offer` −0,03, `tail_bp` 0,28,
  `retained_share` 0,54 ; redressement : 0,10, −0,98 (t −1,84), 1,38).
- Couverture : 755 adjudications du protocole depuis 2015, 582 avec concession et 659 avec redressement ; 35 % à 41 %
  de couverture en 2015, 89 % à 100 % depuis 2023 (survivance BBSSY).
