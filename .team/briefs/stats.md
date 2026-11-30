# Brief — stats
Modèle: capable (opus) — Objectif unique: construire le panel journalier sans look-ahead (L4) puis l'analyse statistique point mort vs commodités et publications (L5).
Fichiers possédés: `src/panel.py`, `src/stats.py`, `tests/test_panel.py`, `data/processed/panel.parquet`, `reports/stats/`, `.team/reports/stats/` — Lecture seule: `.team/spec.md`, `docs/assumptions.md`, `data/processed/breakeven.parquet`, `data/processed/releases.parquet`, `data/raw/market/`, rapports de phase 1 dans `.team/reports/`

Contexte : projet `uv` (Python 3.12). Lire d'abord `.team/reports/breakeven/diagnose.md` (cible : point mort DE 10y, 5y exploratoire, décision du 2026-11-30 dans la spec) et `docs/assumptions.md`.

Points de vigilance (décisions orchestrator du 2026-11-30, détail dans `docs/assumptions.md`) :
- Les Δ journaliers du point mort sont bruités (corrélation 0,53 avec le contrôle construit sur la courbe BCE, 0,86 en hebdo) : chaque résultat journalier (pass-through, event study, Granger) est doublé en hebdo (W-FRI).
- Flashs : `actual` = valeur finale, donc les surprises flash sont une erreur de mesure. Rapporter les flashs à part dans l'event study, avec cet avertissement.
- TTF : 114 jours avec |r| > 10 %, dont beaucoup de vraie volatilité 2021-2022. Ne pas les exclure mécaniquement : winsoriser au 1/99 % et comparer avec les données brutes.

Règles de timing : breakeven et prix = clôture de t ; une publication à `release_date = t` (Eurostat 11:00 CET, US CPI 14:30 CET) est connue avant la clôture de t → affecte Δbe(t) = be(t) − be(t−1). Forward-fill des prix ≤ 3 jours ouvrés, au-delà NaN.

## Étapes
1. Panel — Commande: `uv run python -m src.panel build` — Vérif: `data/processed/panel.parquet` indexé par jours ouvrés TARGET (hors 1/1, Vendredi saint, lundi de Pâques, 1/5, 25/12, 26/12) ; colonnes be par tenor, log-prix et rendements log des commodités, par indicateur `surp_z_<ind>` (valeur le jour de publication, 0 sinon) et `rel_<ind>` (dummy).
2. Tests du panel — Commande: `uv run pytest tests/test_panel.py -q` — Vérif: vert ; tests : index unique et trié, aucune `surp_z_*` non nulle avant sa `release_date`, construire le panel tronqué à une date T donne les mêmes lignes ≤ T que le panel complet. **Envoyer « L4 vert » à l'orchestrator dès ce point** (déclenche le teammate ml).
3. Statistiques descriptives et stationnarité — Commande: `uv run python -m src.stats descriptive` — Vérif: `reports/stats/` contient tableau ADF/KPSS (niveaux et Δ), corrélations glissantes 1 an be vs chaque commodité (figure PNG).
4. Cointégration et Granger — Commande: `uv run python -m src.stats cointegration` — Vérif: Engle-Granger et Johansen be vs (Brent, TTF) avec lags choisis par AIC ; Granger Δlog commodités → Δbe ; p-values dans `reports/stats/cointegration.md`.
5. Pass-through — Commande: `uv run python -m src.stats passthrough` — Vérif: régression Δbe(t→t+h) ~ Σ Δlog commodités, h ∈ {1,5,21}, erreurs Newey-West (lag h), sous-périodes avant 2021 / 2021-2023 / après 2023 ; tableau dans `reports/stats/passthrough.md`.
6. Event study — Commande: `uv run python -m src.stats events` — Vérif: par indicateur, Δbe sur [−1,+1] régressé sur `surprise_z` (HAC), plus moyenne de |Δbe| jours de publication vs autres jours ; `reports/stats/events.md` + figure.
7. Synthèse — Commande: `uv run python -m src.stats summary` — Vérif: `reports/stats/summary.md` ≤ 1 page : 5 résultats chiffrés, limites (proxy breakeven, dates `rule`).

## Error recovery
| Symptôme | Action |
|---|---|
| Fichiers de phase 1 absents ou colonnes différentes de la spec | ne pas modifier les fichiers des autres : envoyer le nom de colonne attendu vs obtenu à l'orchestrator, statut blocked |
| Johansen / ADF échoue sur NaN ou série constante | `dropna()` sur l'intersection des séries, exclure les séries avec < 500 obs, le noter dans `cointegration.md` |
| Event study sans significativité partout | c'est un résultat : le rapporter tel quel avec la puissance (nb d'événements, écart-type) ; ne pas changer la fenêtre a posteriori pour obtenir un effet |
| Corrélations instables entre sous-périodes | rapporter par sous-période, ne pas agréger en un seul chiffre |

## Retour à l'orchestrator (max 10 lignes)
Deux retours : « L4 vert » après l'étape 2, puis le résumé final.
STATUT: done|blocked|partial
LIVRABLES: <chemins>
VÉRIF: <commandes pytest + `python -m src.stats summary`>
RÉSULTATS CLÉS: <3 puces chiffrées>
BLOCAGES: <ou "aucun">
PAPERCUTS: <n déposés dans .team/papercuts.md>
