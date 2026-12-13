# Futures Bund Eurex : facteur de conversion, CTD, base, repo implicite

`src/bund_futures.py` couvre Schatz (FGBS), Bobl (FGBM), Bund (FGBL) et Buxl (FGBX).

```
uv run python -m src.bund_futures fetch   # Eurex, BBSSY, €STR -> data/raw/egb/ (ajoute à l'existant)
uv run python -m src.bund_futures check   # facteurs recalculés vs Eurex ; code 1 si un écart ≥ 1e-6
uv run python -m src.bund_futures basis   # data/processed/bund_futures_basis.parquet + table du dernier jour
```

## Sources (publiques, sans clé)

| Donnée | Source | Historique |
|---|---|---|
| Titres livrables et facteurs de conversion | Eurex, page « Notified Bonds / Deliverable Bonds and Conversion Factors », CSV `deliverable-bonds-and-conversion-factors.csv` | contrats cotés seulement (3 échéances) |
| Formule du facteur | Eurex, « Conversion factor calculation for EUR-denominated bonds » (PDF) | — |
| Settlement quotidien | API JSON des pages produit eurex.com : `/api/v1/overallstatistics/{id}?busdate=AAAAMMJJ&filtertype=overview` (`dSettle`), id 34678 / 2655738 / 34656 / 42066 | ≈ 53 séances glissantes |
| Prix des titres | Bundesbank BBSSY, `D.KCP+KDP.EUR...A` (clean, sale), comme `bund_rv` | long |
| Repo | BCE, €STR (`EST/B.EU000A2X2A25.WT`) | long |

Eurex ne garde que ≈ 53 séances de settlements et les paniers des contrats cotés : `fetch` ajoute aux fichiers bruts
au lieu de les remplacer, un fetch régulier accumule l'historique. Les historiques plus longs sont payants
(Eurex DataShop, Databento, Barchart, Portara) et ne sont pas utilisés ici.

## Formules

- Livraison : le 10 du mois, ou le jour ouvré suivant. Le dernier jour de négociation est donné dans le nom du
  contrat (`FGBL SI 20270308 PS`).
- Facteur de conversion : formule Eurex pour les titres EUR à coupon annuel, coupon notionnel de 6 % (4 % pour le
  Buxl). Si le premier coupon n'est pas encore payé à la livraison (premier coupon ≥ prochain coupon après la
  livraison), la date de dernier coupon (LCD) est le début des intérêts ; sinon c'est le coupon d'un an avant le
  prochain. BBSSY ne donne ni le début des intérêts ni le premier coupon : les deux sont déduits du coupon couru publié
  (sale − clean). Quatre titres sont concernés au 2026-12-11, tous à premier coupon long : BU2Z064 (intérêts depuis
  le 2026-01-09, premier coupon le 2027-02-15), BU2Z072 (2026-07-10, 2027-08-15), BU25075 (2026-07-23, 2027-10-08)
  et BU22155 (2026-10-08, 2027-12-13). Un premier coupon court payé avant la livraison donne un facteur régulier
  (testé sur un cas synthétique).
- Base brute = clean − settle × CF (points pour 100), achat au règlement T+2 de la séance.
- Carry = couru à la livraison − couru au règlement + coupon payé avant la livraison (réinvesti jusqu'à la
  livraison) − financement du prix sale au repo. Les taux sont en ACT/360.
- Base nette = base brute − carry.
- Repo implicite = (facture + C − sale) / (sale × j − C × j₂) × 360, avec facture = settle × CF + couru à la
  livraison, C = coupon payé avant la livraison, j = jours jusqu'à la livraison et j₂ = jours entre le coupon et la
  livraison. La base nette est nulle quand le repo est égal au repo implicite (testé).
- CTD : repo implicite le plus haut du contrat et de l'échéance, ce jour-là.

## Preuve

- `check`, sur la table Eurex du 2026-12-13 : 40 facteurs sur 40 identiques à 1e-6 près (écart maximal 4,7e-7 ;
  FGBS 10, FGBM 10, FGBL 5, FGBX 15). Les mêmes formules redonnent aussi les 28 facteurs OAT, OAT moyen terme, Bono
  et EU bonds de la table (`tests/test_bund_futures.py`, 68 lignes au total). Les BTP (coupon semestriel) et le
  CONF (CHF) suivent d'autres formules et ne sont pas couverts.
- Sans le début des intérêts, quatre facteurs (BU2Z072 H27 et M27, BU25075 H27, BU22155 H27) s'écartent de 3e-5 à
  2,4e-4. BU2Z064 n'est pas touché : son premier coupon tombe le 15/02/2027, avant les livraisons de 2027.

## Limites

- Prix non synchrones : BBSSY est un prix Bundesbank du jour, le settlement Eurex est fixé vers 17:15 CET.
  L'écart horaire fait bouger la base nette, d'autant plus que la duration est longue. Sur 53 séances, échéance mars
  2027, pour le CTD du 2026-12-11 tenu fixe, l'écart-type de la base nette est de 0,05 point (Schatz, BU22155), 0,13
  (Bobl, BU25075), 0,19 (Bund, BU2Z064) et 0,31 (Buxl, BU2D004). Les variations quotidiennes sont corrélées entre
  contrats (0,72 à 0,96) et de même signe pour les quatre contrats 35 jours sur 47. Le repo implicite des CTD dépasse
  l'€STR de 0,4 à 1,8 point de % au 2026-12-11 : ce serait un arbitrage si les prix étaient synchrones. Le niveau de
  `net` et `implied_repo` n'est donc pas exécutable (la sortie de `basis` le rappelle). Le classement des titres d'un
  même panier est plus fiable.
- Le repo utilisé est l'€STR, pris comme repo GC. Le GC Bund cote quelques bp sous l'€STR et un titre spécial bien plus
  bas, donc le carry du CTD est approché.
- Pas d'option de livraison (option de qualité, de calendrier, de fin de mois) : la base nette n'est pas décomposée
  en valeur d'option.
- Titre à premier coupon long avant son premier anniversaire (quelques semaines après l'émission) : le coupon
  intermédiaire est mal placé (`shortcut:` dans `_row`).
- Pas de facteur ni de base pour les contrats échus (Z26 et avant) : la table Eurex ne garde que les contrats cotés.
  `conversion_factor` les recalcule à partir d'un panier, mais ce panier n'est reconstruit nulle part ici.
