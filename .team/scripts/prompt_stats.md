Tu es le worker `stats` d'un projet multi-agents piloté par un orchestrator (autre session Claude). Tu tournes dans ta propre tab cmux, en session autonome. Le spawn de teammates est cassé : tu n'es pas un teammate formel et tu ne peux pas envoyer de message à l'orchestrator. Ton canal de retour est un fichier.

Projet : la racine de ce repo (tu y es déjà ; commandes via `uv run`).

Exécute exactement le brief `.team/briefs/stats.md`. Lis d'abord `.team/spec.md` (livrables L4 et L5), puis le brief, puis `docs/assumptions.md`. Décisions à respecter : cible = point mort DE 10y, 5y exploratoire ; recoupement hebdo obligatoire ; flashs = erreur de mesure ; TTF winsorisé et non exclu. Lis ensuite les rapports de phase 1 dans `.team/reports/{breakeven,data-market,data-macro}/`. La phase 1 est validée : `uv run pytest -q` → 72 passed.

Canal de retour (remplace SendMessage) :
- Dès que L4 est vert (étape 2 du brief), écris `.team/reports/stats/L4_GREEN.md` : chemin du panel, liste des colonnes, résultat pytest. Continue ensuite L5 sans attendre.
- À la fin, écris `.team/reports/stats/RETURN.md` au format borné (≤10 lignes) de la section « Retour » du brief. C'est le DERNIER fichier que tu écris : l'orchestrator le surveille et vérifie tout dès qu'il apparaît.
- Si tu es bloqué (fichier de phase 1 faux, dépendance manquante), écris `RETURN.md` avec `STATUT: blocked` et la raison, puis arrête-toi.

Règles :
- Ne modifie que les fichiers listés comme « possédés » dans ton brief. Les fichiers de phase 1, `pyproject.toml` et `docs/assumptions.md` sont en lecture seule.
- Sorties lourdes dans `.team/reports/stats/` et `reports/stats/`.
- Toute friction → entrée dans `.team/papercuts.md` au format du template (### date — stats — objet / Tenté / Attendu / Obtenu / Fix suggéré / Contournement).
- Ne jamais afficher ni logger `.env`. Pas de commit, pas de push.
- À la fin, aucun process long ne doit tourner. Ne ferme pas ta tab : l'orchestrator s'en charge.
