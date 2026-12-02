# Brief — stats (v2)
Modèle: capable (opus) — Objectif unique: dire si le pass-through commodités → point mort est sous-estimé par la cible, par les heures de clôture, par l'absence de contrôles ou par le mélange de régimes, et redonner sa chance à l'event study (L9).
Fichiers possédés: `src/data_controls.py`, `data/raw/controls/`, `data/processed/controls.parquet`, `src/panel.py`, `src/stats.py`, `src/stats_v2.py`, `tests/test_controls.py`, `tests/test_panel.py`, `tests/test_stats*.py`, `data/processed/panel.parquet`, `reports/stats/`, `.team/reports/stats/` — Lecture seule: `.team/spec.md` (section Phase 4), `docs/assumptions.md`, `data/processed/breakeven.parquet`, `data/processed/releases.parquet`, `src/data_market.py`, `.env`

Contexte : projet `uv` (Python 3.12), statsmodels, `arch` installé. `FRED_API_KEY` dans `.env` (python-dotenv, ne jamais l'afficher). Résultats v1 dans `reports/stats/summary.md` : Brent +1 % ≈ +0,38 bp de `be_10y` en hebdo (t HAC 6,1), cointégration, aucun effet des publications. Ne modifie pas les sorties v1 : écris en `*_v2`.

Données de contrôle (`src/data_controls.py`, cache dans `data/raw/controls/`, fetch idempotent) :
- FRED : `T5YIE`, `T10YIE` (points morts US, clôture New York), `DEXUSEU` (EURUSD, midi New York), `VIXCLS`, `DCOILWTICO`.
- VSTOXX : seulement si une source gratuite aux conditions claires existe (sinon VIX, le noter).
- Taux nominal 10y : déjà dans les données Bundesbank (lecture seule via `breakeven.parquet` ou `data/raw/nominal/`).
- Toute série clôturant après la Bundesbank (US) entre dans le panel décalée d'un jour ouvré (`*_l1`).

Analyses (`src/stats_v2.py`), chacune en journalier ET hebdo, sur `be_10y` et `be_ns_10y` (dès que `NS_GREEN.md` existe), 5y en annexe :
- (a) Réplication US : ΔT5YIE, ΔT10YIE ~ Δlog Brent/WTI (HAC). Le pass-through est-il plus net qu'en euro ?
- (b) Clôtures : Dimson (Δlog Brent t et t−1, somme des coefficients), Δ sur 2 jours.
- (c) Contrôles : point mort US `_l1`, Δ taux nominal 10y DE, Δlog EURUSD, ΔVIX. Le coefficient Brent est-il stable une fois ces contrôles ajoutés ?
- (d) Régimes : coefficient glissant (fenêtre 2 ans, figure), sous-périodes < 2021 / 2021-2023 / ≥ 2024 avec test de Chow, asymétrie hausses/baisses de Brent.
- (e) Event study v2 : surprise sur la composante énergie des flashs (`vintage=flash` quand disponible ; signaler la part), taille d'effet minimale détectable (puissance 80 %, α 5 %) par indicateur, p-values corrigées par Holm sur les 17 indicateurs.

## Étapes
1. Contrôles — Commande: `uv run python -m src.data_controls fetch` — Vérif: `data/processed/controls.parquet` ; `uv run pytest tests/test_controls.py -q` vert (pas de doublon, séries US décalées d'1 jour ouvré TARGET dans le panel).
2. Panel v2 — Commande: `uv run python -m src.panel build` — Vérif: `panel.parquet` contient les contrôles (`*_l1` pour les séries US) et, si `NS_GREEN.md` existe, `be_ns_10y`, `be_ns_5y` ; `uv run pytest -q` tout vert ; écrire `.team/reports/stats/PANEL_V2_GREEN.md` (colonnes ajoutées, pytest). Si `NS_GREEN.md` arrive plus tard, reconstruire le panel et réécrire ce fichier.
3. Analyses — Commande: `uv run python -m src.stats_v2` — Vérif: `reports/stats/summary_v2.md` (≤ 2 pages) + figures ; chaque résultat journalier a son recoupement hebdo.
4. Synthèse — Commande: `uv run python -m src.stats_v2 summary` — Vérif: `summary_v2.md` répond explicitement : (1) le pass-through change-t-il avec Dimson et les contrôles, (2) est-il plus fort en 2021-2023, (3) le résultat US diffère-t-il, (4) `be_ns` change-t-il les conclusions, (5) MDE de l'event study.

## Error recovery
| Symptôme | Action |
|---|---|
| `NS_GREEN.md` absent à l'étape 3 | lancer les analyses sur `be_10y`, finir, puis attendre le signal jusqu'à 60 min max (vérification toutes les 5 min, sans boucle serrée) ; au-delà, livrer sans `be_ns` et le signaler |
| `releases.parquet` modifié pendant le travail (collecte flash en cours ailleurs) | relancer `panel build` puis l'étape 3 ; indiquer dans le rapport la part `vintage=flash` utilisée |
| Coefficient Brent qui change de signe selon la spécification | rapporter toutes les spécifications dans un tableau, ne pas choisir la plus favorable |
| VSTOXX sans source gratuite claire | utiliser VIX, le noter |

## Retour à l'orchestrator (max 10 lignes)
STATUT: done|blocked|partial
LIVRABLES: <chemins>
VÉRIF: <pytest + résultat>
PASS-THROUGH: <bp par +1 % Brent hebdo : v1 / Dimson / avec contrôles / 2021-2023 ; US 5y>
EVENT STUDY: <MDE flash énergie ; nb d'indicateurs significatifs après Holm>
HYPOTHÈSES À AJOUTER dans docs/assumptions.md: <≤3 puces>
BLOCAGES: <ou "aucun">
PAPERCUTS: <n déposés dans .team/papercuts.md>
