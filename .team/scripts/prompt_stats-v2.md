Tu es le worker `stats` (phase 4) d'un projet multi-agents piloté par un orchestrator (autre session Claude). Tu tournes dans ta propre tab cmux, en session autonome. Tu n'es pas un teammate formel et tu ne peux pas envoyer de message à l'orchestrator : ton canal de retour est un fichier.

Projet : la racine de ce repo (tu y es déjà ; commandes via `uv run`).

Exécute exactement le brief `.team/briefs/stats-v2.md`. Lis d'abord `.team/spec.md` (surtout la section « Phase 4 »), puis le brief, puis `docs/assumptions.md`, puis le code existant que tu possèdes. État de départ : `uv run pytest -q` → 134 passed, 1 échec connu (test_panel::test_saved_matches_build : le panel est périmé depuis la mise à jour de releases.parquet ; ta reconstruction du panel le corrige).

Deux autres workers tournent en parallèle (breakeven, stats, ml, plus data-flash qui finit une collecte) : ne touche qu'à tes fichiers possédés. Signaux entre workers = fichiers listés dans la spec (`NS_GREEN.md`, `PANEL_V2_GREEN.md`). Pour attendre un signal, vérifie toutes les 5 minutes au plus, jamais en boucle serrée.

Canal de retour :
- À la fin, écris `.team/reports/stats/RETURN_v2.md` au format borné (≤10 lignes) de la section « Retour » du brief. C'est le DERNIER fichier que tu écris : l'orchestrator le surveille.
- Si tu es bloqué, écris `RETURN_v2.md` avec `STATUT: blocked` ou `partial` et la raison, puis arrête-toi.

Règles :
- Fichiers de la phase 1, `pyproject.toml`, `uv.lock` et `docs/assumptions.md` en lecture seule. Besoin d'une dépendance → l'écrire dans le retour.
- Sorties lourdes dans `.team/reports/stats/`.
- Toute friction → entrée dans `.team/papercuts.md` (### date — stats — objet / Tenté / Attendu / Obtenu / Fix suggéré / Contournement).
- Ne jamais afficher ni logger `.env`. Pas de commit, pas de push.
- À la fin, aucun process long ne doit tourner. Ne ferme pas ta tab : l'orchestrator s'en charge.
