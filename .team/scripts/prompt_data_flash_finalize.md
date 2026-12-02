Consigne orchestrator : arrête la collecte. Eurostat renvoie des 429 en continu depuis 2 h 30 (blocage durable probable) ; ne relance plus de requêtes aujourd'hui. Vérifie qu'aucun process `fetch` ne tourne encore (sinon termine-le proprement).
Finalise avec le cache actuel (~308 réponses, couverture jusqu'à 2018-03) :
1. `uv run python -m src.flash_vintages build` puis `check`.
2. `uv run python -m src.surprise build` puis `uv run python -m src.panel build`.
3. `uv run pytest -q` : tout vert attendu (les 2 échecs test_flash_vintages / test_releases doivent disparaître après la reconstruction ; sinon, corrige dans tes fichiers possédés).
4. Mets à jour `coverage.md` (mois couverts / attendus par année, 1er mois couvert, raison de l'arrêt) et écris `.team/reports/data-flash/RETURN.md` en DERNIER, `STATUT: partial`, avec la commande pour reprendre plus tard (la collecte repart du cache).
