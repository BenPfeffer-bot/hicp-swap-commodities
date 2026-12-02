# Brief — breakeven (v2)
Modèle: capable (opus) — Objectif unique: ajouter à `breakeven.parquet` un point mort `be_ns` tiré d'une courbe réelle Nelson-Siegel(-Svensson) ajustée chaque jour sur tous les Bund€i cotés, moins bruité que l'interpolation entre deux titres (L8).
Fichiers possédés: `src/breakeven.py`, `tests/test_breakeven*.py`, `data/processed/breakeven.parquet`, `.team/reports/breakeven/` — Lecture seule: `.team/spec.md` (section Phase 4), `docs/assumptions.md`, `data/raw/linkers/`, `data/raw/nominal/`, `src/panel.py`

Contexte : projet `uv` (Python 3.12), `scipy` disponible via statsmodels. Aujourd'hui `be_zc` (tenor 10y, 5y) = spread ZC entre la courbe nominale Svensson Bundesbank et le rendement réel interpolé entre les deux Bund€i qui encadrent la maturité. Depuis 2023-04 le 10y est interpolé entre le 2033 et le 2046 : corrélation des Δ journaliers avec le contrôle BCE (`be_zc_ecb`) = 0,53 sur tout l'échantillon, 0,43 après 2023-04. Ne modifie pas les colonnes existantes (`be_zc`, `be_zc_lag`, `be_zc_ecb` …) : `src/panel.py` et les résultats publiés en dépendent.

Méthode :
- Chaque jour, ajuster un Nelson-Siegel réel (3 facteurs ; Svensson seulement si ≥ 5 titres et gain net) sur les rendements réels ZC des Bund€i cotés ce jour-là, pondérés par l'inverse de la duration ou à poids égaux (choisir et justifier dans le rapport). λ fixé ou lissé dans le temps (éviter les sauts d'un jour à l'autre).
- `be_ns` = nominal Svensson ZC(τ) − réel NS(τ), Fisher exact, même correction de saisonnalité que `be_zc` (+10 bp 10y, +20 bp 5y). `be_ns_ecb` = même chose contre la courbe nominale BCE (contrôle).
- Pas d'extrapolation : NaN si τ sort de [maturité min, maturité max] des titres cotés, ou si < 3 titres.
- Colonnes ajoutées : `be_ns`, `be_ns_ecb`, `ns_n_bonds`, `ns_rmse_bp` (erreur d'ajustement en bp).

## Étapes
1. Ajustement — Commande: `uv run python -m src.breakeven build` — Vérif: `breakeven.parquet` contient les 4 nouvelles colonnes ; colonnes existantes identiques à avant (comparer à une copie sauvegardée dans `.team/reports/breakeven/breakeven_before.parquet`).
2. Diagnostic — Commande: `uv run python -m src.breakeven diagnose-ns` — Vérif: `.team/reports/breakeven/ns.md` : par tenor, corr(Δ`be_ns`, Δ`be_ns_ecb`) et corr(Δ`be_ns`, Δ`be_zc_ecb`) en journalier et hebdo, sur tout l'échantillon et après 2023-04 ; σ des Δ ; nb de sauts > 25 bp ; écart de niveau moyen vs `be_zc` ; `ns_rmse_bp` médian et p95 ; une figure `be_zc` vs `be_ns` 10y.
3. Tests — Commande: `uv run pytest -q` — Vérif: tout vert ; nouveaux tests : (a) l'ajustement d'un jour n'utilise que les cotations de ce jour, (b) NaN hors de l'intervalle des maturités cotées, (c) sur une courbe synthétique NS connue, l'ajustement retrouve les rendements à < 1 bp.
4. Signal — Commande: `test -f .team/reports/breakeven/NS_GREEN.md` — Vérif: fichier écrit dès que les étapes 1 à 3 sont vertes (chemin, colonnes, résultat pytest) ; le worker `stats` l'attend pour intégrer `be_ns_*` au panel.

## Error recovery
| Symptôme | Action |
|---|---|
| Ajustement instable (λ qui saute, `ns_rmse_bp` > 15 bp) certains jours | fixer λ (valeur médiane d'un pré-ajustement libre), sinon NaN ce jour et compter ces jours dans `ns.md` |
| corr(Δ`be_ns`, contrôle) ≤ celle de `be_zc` | rapporter honnêtement (critère L8 non atteint), proposer une pondération alternative, ne pas tordre la méthode pour passer le critère |
| Rendement réel ZC par titre indisponible | utiliser le rendement réel ISMA du titre comme approximation et le documenter (biais de coupon faible pour des coupons < 1 %) |

## Retour à l'orchestrator (max 10 lignes)
STATUT: done|blocked|partial
LIVRABLES: <chemins>
VÉRIF: <pytest + résultat>
QUALITÉ 10y: <corr Δ journalier be_ns vs contrôle (tout / après 2023-04) contre 0,53 / 0,43 pour be_zc ; hebdo>
QUALITÉ 5y: <idem>
HYPOTHÈSES À AJOUTER dans docs/assumptions.md: <≤3 puces>
BLOCAGES: <ou "aucun">
PAPERCUTS: <n déposés dans .team/papercuts.md>
