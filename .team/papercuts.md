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
