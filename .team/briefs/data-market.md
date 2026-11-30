# Brief — data-market
Modèle: petit (haiku) — Objectif unique: télécharger en journalier, avec cache, les séries commodités et marché de la spec (L2).
Fichiers possédés: `src/data_market.py`, `tests/test_market.py`, `data/raw/market/`, `.team/reports/data-market/` — Lecture seule: `.team/spec.md`, `pyproject.toml`, `.env`

Contexte : projet `uv` (Python 3.12), lancer tout via `uv run`. `FRED_API_KEY` dans `.env` : la charger avec `python-dotenv`, ne jamais l'afficher ni la logger. Dépendances dispo : pandas, requests, pyarrow, yfinance. Besoin d'une autre → demander à l'orchestrator.

Séries (une ligne de config par série dans `src/data_market.py`, format long `date, series, value, source`) :
- FRED : `DCOILBRENTEU` (Brent, daily), `DEXUSEU` (USD par EUR), `T5YIE`, `T10YIE` (points morts US, contrôle), `DCOILWTICO`.
- Yahoo via yfinance (daily, contrat continu) : `TTF=F` (gaz TTF), `ZW=F` (blé), `HG=F` (cuivre), `GC=F` (or), `BZ=F` (Brent futures, recoupement).
- ECB Data Portal : `EXR.D.USD.EUR.SP00.A` (EURUSD de référence BCE).
- Mensuel FRED en complément si le daily manque : `PNGASEUUSDM`, `PWHEAMTUSDM`, `PCOPPUSDM`.

## Étapes
1. Écrire le fetcher avec cache — Commande: `uv run python -m src.data_market fetch` — Vérif: un parquet par série dans `data/raw/market/` ; une 2e exécution affiche « cache hit » et ne refait aucune requête.
2. Rapport de couverture — Commande: `uv run python -m src.data_market coverage` — Vérif: `.team/reports/data-market/coverage.md` liste par série : source, 1re date, dernière date, nb obs, % de jours ouvrés manquants, plus le nom du fichier.
3. Tests — Commande: `uv run pytest tests/test_market.py -q` — Vérif: vert ; tests : pas de doublon de date par série, prix > 0 (hors points morts US), dates triées, au moins 1 série par commodité de la spec (Brent, TTF, blé, cuivre, or, EURUSD).
4. Contrôle de cohérence Brent — Commande: `uv run python -m src.data_market crosscheck` — Vérif: corrélation des rendements log journaliers `DCOILBRENTEU` vs `BZ=F` > 0.8 sur la période commune, écrite dans `coverage.md`.

## Error recovery
| Symptôme | Action |
|---|---|
| FRED renvoie 400 « api_key » ou 403 | vérifier que `load_dotenv()` est appelé avant la requête et que la variable s'appelle `FRED_API_KEY` ; ne jamais imprimer la clé ; si ça persiste, statut blocked à l'orchestrator |
| yfinance renvoie un DataFrame vide ou un historique très court pour un ticker | noter la 1re date réelle dans `coverage.md`, utiliser la série mensuelle FRED correspondante en complément, papercut |
| yfinance renvoie des colonnes MultiIndex | sélectionner la colonne `Close` du ticker via `df["Close"][ticker]` et aplatir avant d'écrire le parquet |
| ECB API 404 | vérifier la clé via `https://data-api.ecb.europa.eu/service/data/EXR/D.USD.EUR.SP00.A?lastNObservations=5&format=csvdata` |

## Retour à l'orchestrator (max 10 lignes)
STATUT: done|blocked|partial
LIVRABLES: <chemins>
VÉRIF: <commandes lancées + résultat pytest>
COUVERTURE: <une ligne : série la plus courte et sa 1re date>
BLOCAGES: <ou "aucun">
PAPERCUTS: <n déposés dans .team/papercuts.md>
