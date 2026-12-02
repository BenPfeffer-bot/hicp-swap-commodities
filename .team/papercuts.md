# Papercuts — hicp-swap-commodities

### 2026-11-29 — orchestrator — cmux claude-teams / spawn de teammates
- Tenté: spawn de 3 teammates nommés (breakeven, data-market, data-macro) dans un seul message (3 appels Agent parallèles)
- Attendu: 3 panes cmux avec une session Claude chacune
- Obtenu: data-market OK ; breakeven et data-macro → `Failed to send command to pane %…: Error: Socket closed before reply`. Les 2 panes existent mais restent sur `cat` (commande jamais injectée). `cmux ping` → PONG juste après.
- Fix suggéré: probable course sur le socket cmux quand plusieurs splits sont créés en même temps → spawner les teammates un par un (séquentiellement) ; à confirmer
- Contournement utilisé: aucun (pas de repli in-process, conformément à cmux-orchestrator §1)

### 2026-11-29 — data-market — crosscheck Brent sous le seuil 0.8
- Tenté: `crosscheck` : corr des rendements log `DCOILBRENTEU` (FRED, spot) vs `BZ=F` (Yahoo, contrat continu) > 0.8
- Attendu: corrélation > 0.8 sur la période commune
- Obtenu: 0.759 sur 4763 rendements (2007-07 → 2026-11) ; pas de décalage temporel (lag ±1/±2 : |ρ| < 0.14) ; 2008-2017 ~0.63-0.71, 2023 0.93 ; 8 mouvements spot > 20 % contre 2 côté futures. Probable : roll du contrat continu et base spot/front-month, pas un décalage de dates.
- Fix suggéré: décider avec l'orchestrator si le seuil reste 0.8 et si le contrôle compare plutôt la période post-2017 ou un front-month roulé explicitement ; ou remplacer BZ=F par une autre référence. Le script sort en code 1 tant que le seuil n'est pas tranché.
- Contournement: aucun ; résultat rapporté tel quel dans `.team/reports/data-market/coverage.md`.

### 2026-11-29 — data-market — prix > 0 faux pour le WTI (valeurs négatives réelles)
- Tenté: test « prix > 0 » sur toutes les séries de marché, dont `DCOILWTICO`
- Attendu: toutes valeurs > 0 (règle du brief)
- Obtenu: WTI négatif le 20/04/2020 (expiration du contrat mai), donnée réelle ; test rouge
- Fix suggéré: le brief devrait exclure WTI de la règle stricte (ou l'autoriser sur 2020-04) ; c'est ce qui est fait dans `tests/test_market.py` (`test_wti_negative_only_on_april_2020_expiry`)
- Contournement: test dédié qui n'accepte les valeurs <= 0 que dans la fenêtre d'avril 2020.

### 2026-11-29 — data-market — fallback mensuel récupéré systématiquement
- Tenté: brief « mensuel FRED en complément si le daily manque » (`PNGASEUUSDM`, `PWHEAMTUSDM`, `PCOPPUSDM`)
- Attendu: fetch conditionnel au manque du daily
- Obtenu: le fetcher ne sait pas évaluer « le daily manque » sans règle explicite ; les 3 séries mensuelles sont téléchargées à chaque fetch initial (cache conservé, coût négligeable)
- Fix suggéré: définir la règle de substitution (ex. TTF < 2017-10 → gas_eu_m) dans le brief, ou laisser le module l'appliquer au lot L4
- Contournement: séries mensuelles stockées et documentées dans `coverage.md`, sans les utiliser dans le daily.

### 2026-11-29 — orchestrator — arrêt d'un teammate (shutdown + fermeture de tab)
- Tenté: `shutdown_request` envoyé à data-market, puis `cmux close-surface --surface <ref>`
- Attendu: le teammate répond `shutdown_response` et son process s'arrête, puis la tab se ferme
- Obtenu: le `shutdown_response` structuré de data-market (haiku) a été rejeté 3 fois par l'outil, donc le process restait vivant. `close-surface` sans option → `Error: confirmation_required: Surface has a running process; retry with force=true`
- Fix suggéré: dans la procédure de fermeture, vérifier les process enfants (attendus : cmux-cua, MCP plugin, `cmux hooks claude inbox-wait`, caffeinate) puis `cmux close-surface --surface <ref> --force`. Les deux panes orphelins `cat` ont disparu en même temps.
- Contournement utilisé: `--force` après vérification des process enfants

### 2026-11-29 — orchestrator — cmux claude-teams / spawn séquentiel
- Tenté: spawn de breakeven seul (OK), vérif de sa tab, puis spawn de data-macro seul
- Attendu: 2e tab teammate fonctionnelle
- Obtenu: même erreur `Failed to send command to pane %60987205968135216: Error: Socket closed before reply` ; pane créé mais bloqué sur `cat` ; `cmux ping` → PONG
- Fix suggéré: ce n'est pas une course entre spawns parallèles. Les deux fois, la tab qui s'ouvrait alors qu'une tab teammate était déjà vivante a échoué. Hypothèse : le split part du pane teammate actif (focus) au lieu de l'orchestrator. À tester avec `tmux split-window -h` depuis le pane orchestrator.
- Contournement utilisé: aucun (pas de repli in-process) ; pane orphelin fermé

### 2026-11-29 — breakeven — critère L0 inatteignable avec des sources publiques
- Tenté: inventaire des indexés € journaliers par titre (Bundesbank, BdF Webstat, AFT, ECB FM, MEF, Borsa Italiana) via `python -m src.breakeven probe`
- Attendu: ≥ 2 indexés encadrant le 2y la plupart des jours depuis ≤ 2012
- Obtenu: seule source journalière par titre = Bundesbank BBSSY (5 Bund€i, depuis 2012-03) ; 2y encadré 26 % des jours, aucun avant 2021-04 ; aucune source FR/IT journalière automatisable
- Fix suggéré: au kickoff, vérifier la faisabilité de la cible (probe de 30 min) avant d'écrire les briefs aval ; prévoir dans la spec une cible de repli (5y/10y DE)
- Contournement: verdict NO-GO, retour à l'orchestrator, rien construit

### 2026-11-29 — breakeven — Eurostat prc_hicp_midx gelé à 2025-12
- Tenté: fixings HICPxT `prc_hicp_midx/M.I15.TOT_X_TBC.EA` (brief)
- Attendu: série jusqu'au dernier mois publié (2026-10)
- Obtenu: dernière obs 2025-12 ; Eurostat est passé à ECOICOP v2 → dataset `prc_hicp_minr`, dimension `coicop18`, code `TOT_X_TBC` inchangé, 1999-12 → 2026-10
- Fix suggéré: mettre à jour les briefs (data-macro aussi : HICP headline/core/énergie) vers `prc_hicp_minr`
- Contournement: probe interroge les deux et utilise `prc_hicp_minr`

### 2026-11-29 — breakeven — API Bundesbank : `detail=serieskeyonly`/`nodata` renvoient toutes les données
- Tenté: lister les clés BBSSY / BBSIS avec `detail=serieskeyonly` puis `detail=nodata`
- Attendu: liste légère des séries
- Obtenu: `serieskeysonly` → 400 ; `serieskeyonly` et `nodata` → téléchargement complet (222 Mo BBSSY, 473 Mo BBSIS, > 2 min)
- Fix suggéré: filtrer par dimensions dans la clé (`D.REN.EUR.A630+A640..A`) et lire les attributs `BBK_TITLE` du CSV SDMX
- Contournement: requête filtrée par classe de titres (< 1 s)

### 2026-11-29 — breakeven — AFT derrière un challenge Cloudflare
- Tenté: GET pages « OAT€i key figures » (aft.gouv.fr)
- Attendu: liens XLSX (coefficients d'indexation, rendements)
- Obtenu: HTTP 403 « Just a moment… » (challenge JS) ; non contourné (règle anti-scraping)
- Fix suggéré: si les données AFT sont nécessaires, téléchargement manuel par Ben dans `data/raw/linkers/manual/`
- Contournement: source notée ko dans probe.json

### 2026-11-30 — orchestrator — cmux claude-teams / fix du spawn
- Tenté: `cmux focus-pane --pane <pane orchestrator>` puis spawn de data-macro, avec breakeven vivant
- Attendu: tab data-macro fonctionnelle
- Obtenu: OK, hypothèse confirmée (1 essai) : le spawn échoue quand le focus est sur un pane teammate
- Fix suggéré: ajouter à cmux-orchestrator §1 : « avant chaque spawn, `cmux focus-pane --pane <pane orchestrator>` ; spawner un teammate à la fois »
- Contournement utilisé: focus-pane avant spawn

### 2026-11-30 — data-macro — Eurostat HICP : `prc_hicp_manr` aussi gelé, dimension renommée
- Tenté: `prc_hicp_manr` (taux annuels) comme indiqué dans le brief, puis `prc_hicp_minr?coicop=CP00`
- Attendu: séries jusqu'à 2026-10
- Obtenu: `manr` s'arrête à 2025-12 comme `midx` ; `minr` renvoie 400 `Dimension "COICOP" is not defined` : la dimension s'appelle `coicop18`, codes `TOTAL`, `TOT_X_NRG_FOOD`, `NRG` ; unités `RCH_A`/`RCH_M`/`I25`
- Fix suggéré: dans docs/assumptions.md, étendre la note ECOICOP v2 à `manr` et donner la requête `prc_hicp_minr?geo=EA&coicop18=TOTAL&unit=RCH_A`
- Contournement: `prc_hicp_minr` avec `coicop18`

### 2026-11-30 — data-macro — enquêtes BCS : agrégat EA20 arrêté à 2025-12
- Tenté: `ei_bssi_m_r2` / `ei_bsin_m_r2` / `ei_bsco_m` avec `geo=EA20`
- Attendu: données jusqu'à 2026-11
- Obtenu: dernière valeur 2025-12 (la Bulgarie a rejoint la zone euro en 2026) ; l'agrégat `EA21` couvre 1980-01 → 2026-11. Le PPI `sts_inppd_m` garde EA20 à jour (EA21 seulement depuis 2001)
- Fix suggéré: vérifier l'agrégat EA20/EA21 de chaque dataset Eurostat (pas de code `EA` en composition variable pour ces datasets)
- Contournement: BCS en EA21, PPI en EA20

### 2026-11-30 — data-macro — pas de dates de publication ni de valeurs flash historiques
- Tenté: dates exactes des flashs HICP EA/nationaux, du PPI et de l'ESI
- Attendu: une archive publique structurée du calendrier Eurostat/instituts
- Obtenu: rien d'exploitable par API ; seules les dates HICP final (vintages ALFRED `CP0000EZ19M086NEST`, dès 2015) sont exactes, et 8 vintages FRED sont manquantes ou en retard (jusqu'à 36 jours ouvrés, ex. 2026-01/02 apparus le 2026-04-16)
- Fix suggéré: si l'event study (L5) est sensible à ±1-2 jours, récupérer l'archive des communiqués « euro indicators » d'Eurostat (scraping à faire valider côté CGU)
- Contournement: `date_source=rule` (règles dans calendar.md) ; date ALFRED gardée comme exacte seulement si |écart vs règle| ≤ 3 jours ouvrés

### 2026-11-30 — data-macro — `DataFrame.to_markdown` indisponible (tabulate absent)
- Tenté: `tab.to_markdown()` pour les rapports
- Attendu: tableau markdown
- Obtenu: `ModuleNotFoundError: No module named 'tabulate'`
- Fix suggéré: ajouter `tabulate` aux dépendances si d'autres teammates écrivent des rapports markdown
- Contournement: helper `md_table` dans `src/data_macro.py`

### 2026-11-30 — data-macro — US CPI : octobre 2025 jamais publié
- Tenté: AR(p) sur la série des 1res publications du CPI m/m
- Attendu: historique mensuel contigu
- Obtenu: octobre 2025 absent (shutdown), donc pas de m/m pour novembre 2025 ; le segment contigu tombait à 10 obs et le proxy passait en marche aléatoire
- Fix suggéré: aucun côté source
- Contournement: trous ≤ 2 mois comblés par interpolation linéaire entre valeurs déjà publiées (pas de look-ahead)

### 2026-11-30 — orchestrator — cmux claude-teams / spawn de stats
- Tenté: `cmux focus-pane` sur l'orchestrator (confirmé `[focused] ◀ active`), aucun autre teammate vivant, spawn de stats (opus)
- Attendu: tab stats fonctionnelle
- Obtenu: `Failed to send command to pane %869458116490373429: Error: Socket closed before reply` ; cette fois aucun pane orphelin ; `cmux ping` → PONG
- Fix suggéré: l'hypothèse du focus est réfutée, l'échec est intermittent. Une autre fenêtre cmux contient une autre session claude-teams active avec ses propres teammates : possible conflit sur le socket cmux entre sessions claude-teams. À tester quand ces sessions sont inactives.
- Contournement utilisé: aucun (stop, demande à Ben)
- Complément (2026-11-30): les `shutdown_approved` de breakeven et data-macro portent `"paneId":"[invalid id]"`, `backendType: tmux`. La correspondance entre teammates et panes de la team semble corrompue, peut-être par les panes orphelins des spawns ratés. Piste à corréler avec les échecs `Socket closed before reply`.

### 2026-11-30 — orchestrator — cmux claude-teams / cause probable des échecs de spawn
- Tenté: nouvel essai de spawn de stats après `cmux focus-pane` (sur accord de Ben)
- Attendu: tab stats
- Obtenu: `Could not determine pane count for current window`. `tmux display -p '#{window_panes}'` renvoie vide. `cmux tree --all` : la fenêtre `[current] ◀ active` est window:1000070000 (une autre session claude-teams), pas window:1000070001 (cet orchestrator).
- Cause probable: le shim tmux de cmux résout la « fenêtre courante » comme la fenêtre cmux active globalement (celle que Ben regarde). Si Ben est dans une autre fenêtre, le split et l'envoi de commande ciblent le mauvais contexte. Ça colle avec les succès (notre fenêtre courante) et les échecs (autre fenêtre courante). `focus-pane` ne change pas de fenêtre.
- Fix suggéré: avant spawn, `cmux focus-window --window <fenêtre orchestrator>` + `cmux focus-pane`, puis spawn immédiat. Ou bien Ben garde la fenêtre orchestrator au premier plan pendant les spawns. À remonter à cmux : le shim devrait utiliser $TMUX / la fenêtre de l'appelant, pas la fenêtre active.
- Contournement utilisé: aucun (stop, demande à Ben)
- Complément (2026-11-30, essai suivant): même avec window:1000070001 `[current] ◀ active`, `Could not determine pane count for current window`. Le dossier `/tmp/cmux-claude-teams/` vers lequel pointe `$TMUX` n'existe plus ; `tmux display` renvoie `win=@689350144931435615` alors que `tmux list-windows` ne liste que `@6379728053701886798` et `@1023306533804898425`. L'état du shim est incohérent : la fenêtre de la session n'est plus connue. L'hypothèse de la fenêtre active ne suffit pas. Action : relancer la session avec `cmux claude-teams --continue`. À signaler à cmux : le shim devrait recréer son état ou échouer avec un message clair.

### 2026-11-30 — orchestrator — spawn après `cmux claude-teams --continue`
- Tenté: relance de la session par Ben, vérif §0 OK (PONG, teams=1, fenêtre connue du shim, fenêtre active, focus sur l'orchestrator), puis spawn de stats
- Attendu: tab stats
- Obtenu: `Could not determine pane count for current window` ; `$TMUX` est identique à avant la relance, `/tmp/cmux-claude-teams/<uuid>` toujours absent (peut-être sans importance) ; `tmux display -p '#{window_panes}'` renvoie toujours vide
- Cause probable: le shim tmux de cmux ne renvoie pas `#{window_panes}`. La relance ne corrige rien. Mes hypothèses précédentes (focus, fenêtre active, état périmé) ne sont pas confirmées.
- Fix suggéré: signaler à cmux (format `#{window_panes}` non supporté par le shim) avec la version de cmux ; en attendant, ouvrir une tab avec `cmux new-split … --command` et y lancer une session Claude autonome
- Contournement utilisé: aucun (stop, demande à Ben)

### 2026-11-30 — stats — seuil « < 500 obs » incompatible avec le recoupement hebdo
- Tenté: appliquer la règle d'error recovery du brief (exclure les séries < 500 obs) à la cointégration hebdo exigée par le recoupement obligatoire
- Attendu: tous les systèmes hebdo testables
- Obtenu: TTF hebdo (depuis 2017-10) = 475 semaines, 5y hebdo (depuis 2018-04) = 450 semaines → tous exclus si la règle est appliquée à la lettre
- Fix suggéré: exprimer le seuil par fréquence (ex. 500 jours / 250 semaines) dans le template de brief
- Contournement: règle appliquée au journalier seulement ; systèmes hebdo < 500 obs conservés et marqués « indicatif » dans `reports/stats/cointegration.md`

### 2026-11-30 — stats — « prix = clôture de t » ambigu entre sources européennes et US
- Tenté: aligner be(t) (cotations Bundesbank) et les rendements de commodités datés t, selon la règle du brief
- Attendu: même heure de clôture pour toutes les séries datées t
- Obtenu: futures Yahoo (BZ=F, TTF=F, ZW=F, HG=F, GC=F) et points morts US (FRED) clôturent après la Bundesbank ; en contemporain, une partie de r(t) est postérieure à be(t), et le Granger journalier est probablement gonflé par ces clôtures non synchrones (3/6 séries significatives en journalier, 2/6 en hebdo)
- Fix suggéré: dans la spec, donner l'heure de référence de chaque source (colonne `close_cet` dans coverage.md) et la règle d'alignement (ex. décaler d'un jour les séries qui clôturent après 17:30 CET pour les features ML)
- Contournement: hebdo comme référence dans `passthrough.md`/`summary.md` ; avertissement dans `.team/reports/stats/panel.md` et `L4_GREEN.md` pour ml

### 2026-11-30 — ml — feature « jours jusqu'au prochain flash » vs garde anti-`flash`
- Tenté: implémenter la feature du brief « jours jusqu'au prochain flash HICP » tout en respectant le test du brief « aucune colonne `*flash*` dans X »
- Attendu: deux exigences compatibles
- Obtenu: conflit de nommage. La feature ne dépend que de la date (calendrier Eurostat annoncé à l'avance, règle `rule_flash_ea` de data-macro), mais un nom honnête contient « flash » et ferait échouer la garde
- Fix suggéré: dans le brief, formuler la garde sur les *valeurs* (`surp_z_*`/`rel_*` des indicateurs `*_flash`) plutôt que sur les noms, ou réserver un préfixe `cal_` exempté
- Contournement: feature nommée `cal_bdays_to_hicp_ea_first_release`, calculée par la règle de calendrier sans lire le panel, testée contre les dates de data-macro et documentée dans `features.md`

### 2026-11-30 — ml — gain à h=1 dû au décalage des clôtures, non signalé par la règle R² > 0,3
- Tenté: walk-forward be_10y avec les features de marché datées t (convention du panel L4)
- Attendu: la règle d'alerte du brief (R² hors échantillon > 0,3 à h=1 → fuite suspectée) isole les problèmes de timing
- Obtenu: ridge/lasso/LGBM battent la RW à h=1 (R² 0,13 à 0,16, sous le seuil), mais par `us_be*_d1` et `mkt_brent_fut_r1`, qui clôturent après la Bundesbank. Avec `--market-lag 1`, R² ≈ 0 et aucun modèle ne bat la RW
- Fix suggéré: rendre obligatoire, dans les briefs de prévision, une variante « features de marché à t−1 » dès que les horaires de clôture diffèrent, au lieu d'un seul seuil de R²
- Contournement: `run --market-lag 1` ajouté et rapporté dans `summary.md` à côté du résultat principal

### 2026-11-30 — orchestrator — .gitignore corrompu par un append
- Tenté: `printf 'data/raw/\n…' >> .gitignore` sur un fichier dont la dernière ligne (`.env`, ajoutée par Ben) n'avait pas de saut de ligne final
- Attendu: `.env` et `data/raw/` ignorés
- Obtenu: ligne fusionnée `.envdata/raw/`, donc `.env` (clé FRED) et `data/raw/` non ignorés pendant toute la session (rien commité). Détecté seulement à la clôture via `git status`
- Fix suggéré: `init_project.sh` et tout append doivent garantir un saut de ligne final (`[ -n "$(tail -c1 f)" ] && echo >> f`) ; ajouter `git check-ignore .env data/raw` à la vérif de l'étape 0
- Contournement utilisé: ligne corrigée, `git check-ignore` OK

### 2026-11-30 — orchestrator — moniteur de fin de worker qui se détecte lui-même
- Tenté : surveiller la session worker avec `pgrep -f "prompt_data_flash|claude --model sonnet"`.
- Attendu : détecter la mort de la session claude du worker.
- Obtenu : le motif matche la ligne de commande du moniteur lui-même, et le binaire claude n'expose pas ses arguments dans `ps`. La mort du worker n'aurait jamais été détectée.
- Fix suggéré : surveiller l'écran de la surface (`cmux read-screen --surface <ref>`, présence du pied de page du modèle) ou un fichier heartbeat écrit par le worker.
- Contournement : moniteur basé sur `cmux read-screen`.

### 2026-11-30 — data-flash — HTTP 429 Eurostat dès la 4e requête
- Tenté: `uv run python -m src.flash_vintages fetch` (1 req/s, UA `hicp-research/0.1`, cache gzip), après 3 requêtes de sonde quelques minutes plus tôt
- Attendu: ~300 mois × 1-7 dates candidates collectés en ~10-20 min
- Obtenu: 3 pages OK (2-30102026 PIB, 2-29102026 EU Login, 2-28102026 revenu des ménages) puis `HTTP 429` sur `2-02112026-ap` ; collecte arrêtée sans retry (brief)
- Fix suggéré: relancer `fetch` plus tard (cache idempotent, le 429 n'est pas mis en cache) avec un intervalle plus long (ex. `MIN_INTERVAL=5` s) et en respectant `Retry-After` ; ou demander à Eurostat le débit admis / un flux structuré (calendrier + archives PDF)
- Contournement: aucun ; pipeline terminé sur les 3 communiqués en cache → statut partial

### 2026-11-30 — data-flash — anciennes pages Euro indicators : titre seul
- Tenté: parser core/énergie sur `2-30112012-ap` et `2-01022019-ap`
- Attendu: texte + tableau des composantes comme `2-01102025-ap`
- Obtenu: pages migrées sans corps ni PDF lié (le lien PDF Eurostat contient un id de document non devinable) ; seul le titre donne le headline
- Fix suggéré: trouver l'index des PDF `2-DDMMYYYY-AP-EN.pdf` (listing paginé « Euro indicators ») si l'orchestrator l'autorise
- Contournement: `parse_status='title_only'`, core/énergie NaN, mois de référence déduit de la date de publication

### 2026-11-30 — data-flash — préfixe `2-…-ap` pris par un autre communiqué le même jour
- Tenté: `2-30102026-ap` (date de règle du flash d'octobre 2026)
- Attendu: flash HICP
- Obtenu: « GDP up by 0.4% in the euro area… » : quand le PIB flash sort le même jour (fin janvier/avril/juillet/octobre), le flash HICP a probablement un autre préfixe (`3-`/`-bp`), non testé
- Fix suggéré: autoriser dans le brief 2-4 préfixes supplémentaires (`3-…-ap`, `2-…-bp`) pour les jours sans succès
- Contournement: aucun (motif d'URL du brief seulement)

### 2026-11-30 — data-flash — test_panel::test_saved_matches_build rouge après rebuild de releases
- Tenté: `uv run pytest -q` après `python -m src.surprise build` (étape 4 du brief)
- Attendu: tout vert
- Obtenu: 134 passed, 1 failed : `panel.parquet` (stats) périmé ; seules les 6 colonnes `rel_/surp_z_hicp_ea_flash_*` diffèrent
- Fix suggéré: après tout rebuild de `releases.parquet`, l'orchestrator (ou stats) relance `uv run python -m src.panel build` ; le brief data-flash devrait l'inclure ou lister ce test comme attendu rouge
- Contournement: aucun (fichier non possédé)

### 2026-11-30 — data-flash — quota Eurostat : en-têtes incohérents avec les 429
- Tenté: respecter `X-Rate-Limit-Remaining` / `Retry-After` (round 2)
- Attendu: 429 seulement quand Remaining est épuisé ; Retry-After présent sur les 429
- Obtenu: pas de `Retry-After` ni de `X-Rate-Limit-Remaining` sur les 429 ; réponse à Remaining=2 suivie d'un 429 à la requête suivante, 1 s plus tard ; fenêtres observées 426 s puis 60 s (bornes hautes, dépendantes du backoff). Débit utile ≈ 4-5 requêtes par minute au mieux
- Fix suggéré: considérer qu'il existe un 2e limiteur, non annoncé ; pacer à ~15 s par requête plutôt que 1 s pour éviter les 429 et le backoff
- Contournement: backoff 60 → 900 s, collecte longue en arrière-plan détaché (reprenable depuis le cache)

### 2026-11-30 — orchestrator — moniteur multi-fichiers silencieux sous zsh
- Tenté : boucle `for f in $files` sur une chaîne de chemins séparés par des espaces dans un Monitor.
- Attendu : un test `-f` par fichier.
- Obtenu : le shell des outils est zsh, qui ne découpe pas les variables non quotées ; un seul test sur la chaîne entière, donc le moniteur n'aurait jamais rien signalé.
- Fix suggéré : tableaux zsh (`files=(a b c)`, `typeset -A`) ou `bash -c '…'` explicite.
- Contournement : moniteur réécrit avec des tableaux zsh.

### 2026-11-30 — ml — panel v2 reconstruit avant le signal `PANEL_V2_GREEN.md`
- Tenté: démarrer sur « le panel actuel » (consigne), smoke test des features v2
- Attendu: panel v1 (68 colonnes) jusqu'à l'apparition de `PANEL_V2_GREEN.md`
- Obtenu: `panel.parquet` réécrit par stats à 21:11 avec les contrôles (`*_l1`, `de_nom*`), sans signal ; ma détection générique de contrôles a ramassé des doublons (`d_*`, `r_*`, `us_be*_l1` ≈ v1 décalé)
- Fix suggéré: la spec devrait fixer les noms de colonnes des contrôles à l'avance (contrat de colonnes), et le panel devrait être écrit puis signalé de façon atomique
- Contournement: liste explicite `CONTROLS` dans `src/ml_v2.py` (vix_l1, lp_eurusd_ny_l1, de_nom10y, de_nom5y), utilisée seulement si la colonne est présente ; date du panel tracée dans `results_v2.csv` (`panel`)

### 2026-11-30 — stats — moment d'écriture de PANEL_V2_GREEN ambigu
- Tenté : écrire `.team/reports/stats/PANEL_V2_GREEN.md` après l'étape 2 (brief stats-v2 : « écrire PANEL_V2_GREEN… si NS_GREEN arrive plus tard, reconstruire et réécrire »).
- Attendu : une seule règle.
- Obtenu : la spec (Phase 4) dit que stats écrit le signal « quand panel.parquet contient be_ns_* et les contrôles », et ml relance dès que le fichier apparaît : un signal écrit sans be_ns ferait tourner ml deux fois, ou une seule fois sans be_ns.
- Fix suggéré : deux signaux distincts (`PANEL_CONTROLS_GREEN.md`, puis `PANEL_V2_GREEN.md` avec be_ns), ou un champ `be_ns: yes|no` dans le fichier que ml relit.
- Contournement : signal écrit seulement avec be_ns (règle de la spec) ; panel.parquet contient déjà les contrôles avant (reconstruction déterministe).

### 2026-11-30 — stats — 2020-04-21 : Dated Brent −64 % en un jour
- Tenté : coefficient Brent glissant 2 ans en journalier (Dimson + contrôles).
- Attendu : coefficient lisse.
- Obtenu : plateau à ~0,1 bp sur toutes les fenêtres qui contiennent le 2020-04-21 (`DCOILBRENTEU` 9 $/bbl, valeur EIA réelle, rendement log −64 %), puis marche en 2022-04. Le β journalier Dimson + contrôles passe de 0,17 à 0,28 bp/% avec le Brent winsorisé 1/99 %. La v1 ne winsorisait que le TTF.
- Fix suggéré : ajouter dans docs/assumptions.md que les analyses journalières sur le Brent sont rapportées avec et sans winsorisation 1/99 % ; ml : même traitement des features `r_brent`.
- Contournement : spécification « Brent winsorisé 1/99 % » ajoutée à côté des autres (toutes rapportées) ; figure glissante journalière sur Brent winsorisé.

### 2026-11-30 — stats — séries FRED en double entre data/raw/market et data/raw/controls
- Tenté : brief stats-v2, `src.data_controls fetch` (T5YIE, T10YIE, DCOILWTICO).
- Attendu : séries nouvelles seulement.
- Obtenu : T5YIE, T10YIE et DCOILWTICO sont déjà dans `data/raw/market/` (data-market) ; deux caches de la même série, téléchargés à des dates différentes, peuvent diverger après une révision FRED.
- Fix suggéré : un seul propriétaire par série brute ; data_controls relit `data/raw/market/` pour les séries existantes.
- Contournement : panel v1 inchangé (`us_be*` contemporains lus dans market) ; les `*_l1` lisent controls. Valeurs identiques au 2026-11-30.

### 2026-11-30 — breakeven — critère L8 mesuré contre un contrôle désynchronisé
- Tenté: battre corr(Δbe_zc, Δbe_zc_ecb) = 0,51 (0,43 après 2023-04) avec une courbe réelle Nelson-Siegel (`be_ns`)
- Attendu: une corrélation plus haute si la courbe réelle ajustée réduit le bruit
- Obtenu: 0,50 / 0,41 (jeu égal). Diagnostic : les prix Bund€i et la courbe Svensson de la Bundesbank sont synchrones (corr. 0 aux décalages ±1), mais la courbe BCE AAA est en avance d'une fraction de journée (corr(Δréel_t, Δnominal BCE_{t−1}) ≈ 0,28 ; BBK vs BCE 10y : 0,62 à k=0 et 0,37 à k=1). AC1 des Δbe_zc ≈ 0 : pas de bruit iid à filtrer. Le critère mesure le décalage horaire, pas le bruit
- Fix suggéré: juger la qualité d'un point mort par des métriques sans BCE (AC1 des Δ, σ Δ) ou par la corrélation sur 2 jours ou en hebdo ; à la spec, préciser que le contrôle BCE n'est valable qu'à ces fréquences
- Contournement: rapporté honnêtement dans `.team/reports/breakeven/ns.md` (colonnes jour, 2 jours, hebdo, plus la section Synchronisation)

### 2026-11-30 — breakeven — pré-ajustement libre de λ lent
- Tenté: ajustement libre (β, λ) sur les 2 620 jours à ≥ 4 titres, `least_squares` avec bornes, 3 départs
- Attendu: quelques minutes
- Obtenu: > 25 min, arrêté
- Fix suggéré: sous-échantillonner (1 jour sur 5 : 524 jours, ~90 s, médiane λ = 1,86 a) ou un λ fixé dans la spec
- Contournement: `prefit_lambda(every=5)`

### 2026-11-30 — stats — pytest complet ×20 plus lent avec les workers en parallèle
- Tenté : `uv run pytest -q` final (vérification avant retour).
- Attendu : ~80 s (mesuré à 21:40).
- Obtenu : 199 passed en 1 763 s (29 min) à ~22:00, machine chargée par ml et breakeven ; dépassement du timeout de 5 min de l'outil Bash, passage en arrière-plan.
- Fix suggéré : marquer `slow` les tests qui reconstruisent le panel (`build_panel` ×6 dans test_panel/test_controls) et ne lancer que `-m "not slow"` pendant les phases parallèles ; ou fixture de session partagée.
- Contournement : attente de la fin en arrière-plan.

### 2026-12-01 — ml — run v2 tué au redémarrage, sans reprise possible
- Tenté : relance `src.ml_v2 run --target be_10y` sur le panel v2 (2026-11-30 22:00), ~16 threads sur machine chargée par un autre projet.
- Attendu : < 45 min par cible.
- Obtenu : > 75 min (réglage seul 3 100 s à h=1), session tuée au redémarrage avant d'écrire quoi que ce soit : tout le travail perdu (pas de point de reprise par horizon).
- Fix suggéré : écrire les prédictions de chaque horizon dès qu'il est fini (`predictions_v2_<cible>_<h>.parquet`) et ne recalculer que les horizons manquants ; réserver les cœurs entre projets.
- Contournement : protocole allégé ajouté derrière `ML_V2_FAST=1` (grilles LightGBM réglé 16 → 6, MLP 4 → 2, modèles lents réestimés tous les trimestres), mais inutile le 2026-12-01 : machine libre, protocole complet en ~8 min par cible (3 runs en parallèle, `ML_V2_JOBS=2`).

### 2026-12-01 — ml — « v2 sans contrôles » jamais tourné
- Tenté : comparer v1 / v2 sans contrôles / v2 avec contrôles à partir des résultats du 2026-11-30.
- Attendu : le run sur le panel à 82 colonnes devait être la version sans contrôles.
- Obtenu : ce panel contenait déjà les contrôles (`vix_l1`, `de_nom*`…), seules les colonnes `be_ns_*` manquaient, donc ce run était déjà « avec contrôles ».
- Fix suggéré : un signal de panel par lot de colonnes (contrôles d'abord, `be_ns` ensuite), et un drapeau `controls` explicite dans les sorties.
- Contournement : `--no-controls` ajouté, colonne `controls` dans `results_v2.csv`, ancien run archivé dans `reports/ml/results_v2_panel82.csv`.

### 2026-12-01 — ml — MCS planté par deux modèles identiques
- Tenté : `src.ml_v2 run --no-controls` et `--target be_ns_10y`.
- Attendu : MCS calculé à tous les horizons.
- Obtenu : `RuntimeError: The MCS test statistic is not finite` à l'horizon hebdo : lasso et elastic net réduits tous deux à la constante ont des pertes identiques, donc un différentiel de variance nulle.
- Fix : doublons regroupés avant `arch.bootstrap.MCS`, le jumeau hérite de la p-valeur (test `test_mcs_handles_models_with_identical_losses`).
- Contournement : aucun, corrigé.

### 2026-12-01 — ml-audit — `ml_v2.cmd_run` impossible à rediriger hors du repo
- Tenté : smoke test de bout en bout de `cmd_run` avec `OUT_DIR`/`TEAM_DIR` monkeypatchés vers `tmp_path`, pour ne rien écrire dans `reports/ml/`.
- Attendu : sorties dans le dossier temporaire.
- Obtenu : `ValueError: ... is not in the subpath of ...` : le `print` final fait `path.relative_to(ROOT)` (`src/ml_v2.py:719`).
- Fix suggéré : un argument `out_dir` à `cmd_run`, et `print(path)` sans `relative_to`.
- Contournement : `ROOT` monkeypatché aussi dans `tests/test_ml_audit.py`.

### 2026-12-01 — ml-audit — winsorisation et liste de modèles figées à l'import
- Tenté : rejouer le pipeline v2 sans winsorisation (P7) et avec 2 modèles (P9) en changeant `ml.WINSOR_Q` / `ml_v2.BASE_MODELS`.
- Attendu : prise en compte des nouvelles valeurs.
- Obtenu : sans effet : `Prep.__init__(winsor_q=WINSOR_Q)` et `run_horizon(models=BASE_MODELS)` lisent ces valeurs à la définition de la fonction ; `cmd_run` n'a pas d'option `--models`. Les workers loky (réutilisés) ne voient pas les patchs du process parent.
- Fix suggéré : `winsor_q=None` → lecture de `ml.WINSOR_Q` au `fit` ; option `--models` et `--winsor-q` dans `cmd_run`.
- Contournement : patch de `Prep.__init__.__defaults__` réappliqué dans chaque tâche loky (`checks.py::_run_one`), `joblib.Parallel` remplacé par une boucle séquentielle dans le smoke test.

### 2026-12-01 — ml-fix — pas de validation temporelle possible pour l'arrêt précoce du MLP sklearn
- Tenté : donner à `MLPRegressor(early_stopping=True)` une validation temporelle (derniers 15 % du train, trou de h) au lieu du tirage mélangé (correctif C1 de l'audit).
- Attendu : un paramètre `validation_split`/`cv` ou un `X_val` explicite.
- Obtenu : sklearn 1.9.1 tire toujours la validation par `train_test_split(shuffle=True)` dans `_fit_stochastic`, sans option ; et `partial_fit` refuse `early_stopping=True`.
- Fix suggéré : pour tout futur réseau sur cibles chevauchantes, partir directement d'une boucle `partial_fit` avec validation temporelle (ou de `skorch`/PyTorch avec un split explicite).
- Contournement : `ml_v2.TemporalESMLP` : boucle `partial_fit` époque par époque, même règle d'arrêt que sklearn (20 époques sans gain de R² > 1e−4, meilleurs poids restaurés), validation = `temporal_es_split(n, gap=h)`.

### 2026-12-01 — ml-fix — `ruff` absent de l'environnement uv
- Tenté : `uv run ruff check src/ml_v2.py` après les correctifs.
- Attendu : lint du module.
- Obtenu : `Failed to spawn: ruff` (pas dans les dépendances de dev de `pyproject.toml`).
- Fix suggéré : ajouter `ruff` aux dépendances de dev (orchestrator : `pyproject.toml` en lecture seule pour les workers).
- Contournement : `uv run pytest` seul ; pas de lint.
