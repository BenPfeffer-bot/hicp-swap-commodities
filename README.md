# hicp-swap-commodities

Comment l'inflation implicite euro réagit aux commodités et aux publications macro, puis tentative de prévision par machine learning.

La cible visée est le swap HICPxT zéro-coupon 1y. Sans données sous licence, le projet reconstruit un **point mort d'inflation allemand 10y** (5y en exploratoire) à partir de sources publiques : Bund€i de la Bundesbank contre la courbe nominale Svensson. Seul le ML, gelé, accepte une autre cible via `--target`.

Les taux nominaux (courbe Bund et spreads pays, valeur relative Bund, futures, adjudications) sont hors du périmètre de ce dépôt depuis le 2026-12-14. La courbe nominale Bund du point mort reste dans `src/breakeven.py`.

## Résultats (données jusqu'au 2026-11-27)

> Statistiques in-sample, recalculées le 2026-12-23 sur les mêmes données sources, arrêtées au 2026-11-27 (échantillon effectif réduit pour certaines estimations Nelson-Siegel), après la correction de la courbe nominale Bundesbank ; aucune conclusion ne change de sens. La prévision (ML gelé) date d'avant cette correction et n'a pas été refaite. Détail : `docs/assumptions.md`, « Point mort (breakeven) ».

- **Brent** : +1 % ≈ +0,4 bp de point mort 10y, en hebdo comme en journalier avec un retard d'un jour (Dimson, 0,13 → 0,38 bp). Une différence entre l’heure de cotation du Brent et celle du relevé Bundesbank pourrait contribuer à cet écart. Cette hypothèse reste à vérifier. Coefficient hebdo de 0,59 sur le 5y (depuis 2018-04). Ordres de grandeur proches de ceux des points morts américains (US 10y 0,43, US 5y 0,64) dans des régressions séparées ; l'équivalence n'est pas testée.
- **Contrôles** (point mort US de la veille, taux nominal, EURUSD, VIX) : le coefficient est de ≈ 0,2 bp (0,21 en hebdo), conditionnel à ces contrôles, qui peuvent eux-mêmes réagir au choc pétrolier (non testé). Pas de régime 2021-2023 plus fort ni d'asymétrie hausse/baisse robustes.
- **Publications macro** (17 indicateurs, surprise = écart à un AR ; vraie valeur flash pour 113 publications de l'indice global de la zone euro, sans lacune depuis 2018-09, et pour 31 du sous-jacent et de l'énergie depuis 2024-02 ; valeur finale pour tous les autres flashs) : aucun effet significatif à 5 % sur le 10y après correction de Holm (sans elle, un indicateur sur 17 passe juste sous 5 % sur [−1,+1] : flash France, mesuré sur la valeur finale à la date estimée du flash, p 0,04998) ; à 80 % de puissance, l'effet minimal détectable sur [−1,+1] va de 0,58 à 1,90 bp par écart-type de surprise selon l'indicateur (1,35 pour l'énergie, 1,08 pour la France).
- **Prévision** (17 modèles dont ridge, lasso, elastic net, forêts, LightGBM, SVR, MLP, Markov-switching, ECM/VECM, stacking ; walk-forward ; Model Confidence Set) : aucun modèle ne bat la marche aléatoire, à 1, 5, 21 jours ni en hebdo. Audit indépendant : pas de fuite détectée, avec une limite intrajournalière : en v1 et v2, les surprises du CPI américain et de la BCE du jour t entrent dans la prévision qui part du prix de t, alors qu'elles sont publiées après ce prix (`docs/assumptions.md`, « Panel et look-ahead »). Historique des essais : `reports/ml/JOURNAL.md`.

Détails : `reports/stats/summary_v2.md`, `reports/ml/summary_v2.md`, hypothèses dans `docs/assumptions.md`.

## Reproduire

```bash
uv sync
cp .env.example .env              # puis renseigner FRED_API_KEY (clé gratuite sur fred.stlouisfed.org)
scripts/reproduce.sh              # fetch → panel → stats → tests, dans l'ordre
scripts/reproduce.sh --from panel # repart des données déjà en cache
```

Le script s'arrête à la première erreur. Les étapes et leurs commandes sont listées dans `scripts/reproduce.sh`. Les commandes `python -m …` citées plus bas et dans `docs/` se lancent avec `uv run` devant ; `breakeven build` et `data_macro fetch` abrègent `uv run python -m src.breakeven build` et `uv run python -m src.data_macro fetch`. Sans `data/`, `uv run pytest -q` saute les tests qui lisent les sorties du pipeline (marqueur `data`) ; `-m "not slow"` écarte ceux qui reconstruisent le panel.

Les données brutes et traitées (`data/`) ne sont pas versionnées : elles se retéléchargent depuis FRED, la BCE, Eurostat et la Bundesbank, chacun sous ses propres conditions d'utilisation, sauf cinq séries figées.

**Séries figées** : les futures Brent, TTF, blé, cuivre et or (`brent_futures`, `ttf`, `wheat`, `copper`, `gold`) viennent de Yahoo Finance, dont les conditions interdisent la collecte automatique. Depuis le 2026-12-23, le projet ne les télécharge plus : l'étude garde les fichiers déjà collectés, arrêtés au 2026-11-27, et ils ne sont pas redistribués. Un clone neuf ne peut donc pas refaire le panel ni les statistiques à l'identique : `scripts/reproduce.sh` télécharge les autres séries de marché, puis s'arrête en nommant les fichiers absents. Pour aller plus loin, il faut fournir ses propres fichiers `data/raw/market/<série>.parquet` (colonnes `date, series, value, source`) ; les chiffres pourront différer de ceux publiés. Le point mort, lui, se reconstruit sans ces séries ni clé FRED : `uv run python -m src.breakeven fetch && uv run python -m src.breakeven build`. `scripts/reproduce.sh --from macro` le construit aussi, mais demande la clé FRED et lance ensuite la collecte des flashs, soumise au quota d'Eurostat : il s'arrête là si Eurostat refuse l'accès, sinon au plus tard à l'étape `panel`, faute des séries figées.

`breakeven build` écrit aussi `data/snapshots/breakeven_observations.csv`, le `be_zc` en table longue d'observations (colonnes `series_id, ref_period, value, available_at` d'`inflation_model.observations`, plus `source_key`, `vintage` = date du dernier fetch, `sha256` des entrées brutes), et son entrée dans `data/snapshots/SOURCES.toml` (commit, sha256 du CSV). `available_at` est en UTC avec fuseau, comme dans `inflation_model`, dont le lecteur prend ce CSV tel quel. Un repo voisin recopie le CSV et vérifie ce sha256.

`python -m src.zc_curve build` (après `breakeven build`) écrit une courbe zéro-coupon HICPxT **synthétique** dans le même format : taux par pilier 1y/2y/5y/10y, indices attendus mois par mois, forwards 1y1y/2y3y/5y5y et carry/roll 1 mois (`data/snapshots/hicpxt_zc_synth_*.csv`). Aucune cotation de swap publique n'existe : c'est le point mort cash des Bund€i plus un écart ι (swap − cash, 0 par défaut) plus la saisonnalité estimée sur 10 ans de fixings recopiés d'iice (`vendor/iice/`, sha256 dans `vendor/SOURCES.toml`). Le court terme est le plus souvent extrapolé à plat, ce que signalent les séries `extrap_*`. `python -m src.zc_curve iota` affiche la sensibilité du dernier jour à ι (grille −30 à +30 bp). Les valeurs qui dépendent d'un fixing sans date de publication (avant 2016) portent « date de publication inconnue » dans la colonne `fixings_publication` ; `python -m src.zc_curve strict` affiche l'écart avec les seuls fixings datés. Formules et limites : `docs/assumptions.md`.

`python -m src.linker_rv screen` (après `breakeven build`) affiche l'écran de valeur relative des Bund€i : point mort de chaque titre contre la courbe nominale, écart à la droite en maturité ajustée le jour même sur les Bund€i vivants (bp, > 0 = linker bon marché) et z-score sur 60 cotations, protocole de l'ancien `bund_rv`. Choix et limites : `docs/assumptions.md`, « Valeur relative Bund€i ».

`python -m src.daily_sheet --refresh` télécharge les sources et imprime la fiche inflation du matin : points morts et signal, portage à un mois de chaque Bund€i, saisonnalité, prochains fixings. Chaque ligne porte sa date et sa source, et dit si la source est en retard. `--asof AAAA-MM-JJ[THH:MM]` (heure de Paris) refait la fiche d'une date passée avec ce qui était paru alors. Conventions : `docs/assumptions.md`, « Fiche du matin ».

`python -m src.official_releases fetch [--month AAAA-MM]` lit l'IPCH flash et définitif de DE, ES, FR et IT chez Eurostat, l'INSEE, l'INE et l'Istat, et écrit `data/processed/official_releases.csv` : valeur, stade, source, heure de publication UTC. `python -m src.official_releases compare` (après ce `fetch` et `data_macro fetch`) affiche les écarts au flash et au cache du pipeline, et dit si le mois est dans le CPI US. Sans `--month`, le mois passe au suivant dès que le flash zone euro a pu paraître (un jour ouvré avant la date de règle). Sortie 1 si une source est injoignable ou a changé de format, 2 pour un mois antérieur à 2026-01, 3 si une valeur n'est pas encore publiée. Limites par source : `docs/assumptions.md`, « IPCH officiel par pays ».

## ML gelé (décision D7, 2026-12-11)

Aucun modèle n'a battu la marche aléatoire : le ML sort de la CI et de `scripts/reproduce.sh`. Le code et les tests restent, à la demande :

```bash
uv run pytest -m ml                                   # tests ML (exclus par défaut)
uv run python -m src.ml run && uv run python -m src.ml summary
uv run python -m src.ml_v2 run --target be_10y && uv run python -m src.ml_v2 summary
```

L'état d'avant le gel est marqué par le tag local `research-frozen`.

## Organisation

`src/` contient le code, `tests/` les tests (dont les tests anti look-ahead), `reports/` les résultats, `docs/` les hypothèses.
