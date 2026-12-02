Tu es le worker `data-flash` d'un projet multi-agents piloté par un orchestrator (autre session Claude), dans ta propre tab cmux. Ton canal de retour est un fichier.

Reprise après redémarrage de la machine (le 2026-12-01). Ta session précédente a été tuée pendant la collecte. Lis `.team/briefs/data-flash.md`, puis `.team/scripts/prompt_data_flash_round2.md` et `.team/scripts/prompt_data_flash_round2b.md` (consignes en vigueur : quota Eurostat respecté, backoff ≤ 15 min, suffixes -bp/-cp/-dp, périmètre 2012-01 → aujourd'hui, du plus récent au plus ancien, collecte reprenable), puis la fin de `.team/reports/data-flash/fetch.log` et `.team/reports/data-flash/RETURN_round1.md`.

État : `data/raw/eurostat_flash/` contient ~230 réponses en cache (collecte arrivée vers 2020-03). `hicp_flash_vintages.parquet` n'a pas été reconstruit depuis (3 lignes).
1. Lance d'abord `build` et `check` sur le cache actuel, pour avoir un résultat intermédiaire.
2. Relance `fetch` détaché (`nohup … >> fetch.log 2>&1 &`), reprise depuis le cache, jusqu'à 2012-01.
3. À la fin : `build`, `check`, `uv run python -m src.surprise build`, `uv run python -m src.panel build`, `uv run pytest -q` (tout vert attendu ; 199 tests avant ta reprise).
4. Écris `.team/reports/data-flash/RETURN.md` (format du brief, ≤10 lignes) en DERNIER. Si ta session doit s'arrêter avant la fin de la collecte, laisse le fetch détaché tourner et écris RETURN.md avec `STATUT: partial`, le PID et la commande de finalisation.

Règles : fichiers possédés seulement (brief). Ne jamais afficher `.env`. Pas de commit ni de push. Frictions → `.team/papercuts.md`. Ne ferme pas ta tab.
