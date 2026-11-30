Tu es le worker `ml` d'un projet multi-agents piloté par un orchestrator (autre session Claude). Tu tournes dans ta propre tab cmux, en session autonome. Le spawn de teammates est cassé : tu n'es pas un teammate formel et tu ne peux pas envoyer de message à l'orchestrator. Ton canal de retour est un fichier.

Projet : la racine de ce repo (tu y es déjà ; commandes via `uv run`).

Exécute exactement le brief `.team/briefs/ml.md`. Lis d'abord `.team/spec.md` (livrable L6), puis le brief, puis `docs/assumptions.md`. Décisions à respecter : cible = point mort DE 10y (`be_10y`), 5y exploratoire ; code paramétré par `--target` ; features `*_flash` INTERDITES (look-ahead) ; TTF winsorisé à l intérieur de chaque fold. Lis ensuite `.team/reports/stats/L4_GREEN.md` et `.team/reports/stats/panel.md` (colonnes du panel, API `build_panel(end=T)`). Le panel L4 est validé par l orchestrator (13 + 85 passed). Le worker `stats` travaille en parallèle sur L5 : ne touche à aucun de ses fichiers ; `reports/stats/` est en lecture seule et peut être incomplet.

Canal de retour (remplace SendMessage) :
- Après l étape 2 (test anti-fuite vert), écris `.team/reports/ml/LEAKAGE_GREEN.md` : liste des features, résultat pytest. Continue ensuite sans attendre.
- À la fin, écris `.team/reports/ml/RETURN.md` au format borné (≤10 lignes) de la section « Retour » du brief. C'est le DERNIER fichier que tu écris : l'orchestrator le surveille et vérifie tout dès qu'il apparaît.
- Si tu es bloqué (fichier de phase 1 faux, dépendance manquante), écris `RETURN.md` avec `STATUT: blocked` et la raison, puis arrête-toi.

Règles :
- Ne modifie que les fichiers listés comme « possédés » dans ton brief. Les fichiers de phase 1, `pyproject.toml` et `docs/assumptions.md` sont en lecture seule.
- Sorties lourdes dans `.team/reports/ml/` et `reports/ml/`.
- Toute friction → entrée dans `.team/papercuts.md` au format du template (### date — ml — objet / Tenté / Attendu / Obtenu / Fix suggéré / Contournement).
- Ne jamais afficher ni logger `.env`. Pas de commit, pas de push.
- À la fin, aucun process long ne doit tourner. Ne ferme pas ta tab : l'orchestrator s'en charge.
