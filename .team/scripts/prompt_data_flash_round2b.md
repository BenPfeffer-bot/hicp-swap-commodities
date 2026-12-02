Amendement orchestrator (remplace le point 4 « > 6 h → arrêter ») :
- Fenêtre observée ≈ 426 s pour ~5 requêtes : c'est le débit autorisé par Eurostat, on le respecte et on laisse tourner, même plusieurs heures. Le plafond de 6 h est levé.
- Périmètre : ref_period de 2012-01 à aujourd'hui seulement (rien trouvé avant 2012-11 au round 1 ; ne pas dépenser de requêtes sur 2001-2011, les noter « hors périmètre » dans coverage.md).
- Ordre : du mois le plus récent au plus ancien, pour que la période ML (2017-10 → 2026) soit couverte en premier.
- Rends la collecte reprenable : si le process s'arrête, une relance repart du cache sans refaire de requête.
- Écris un point d'étape dans `fetch.log` tous les 20 communiqués trouvés (n trouvés / n testés / mois atteint).
- Si la session doit se terminer avant la fin de la collecte, laisse le `fetch` détaché tourner, écris RETURN.md avec `STATUT: partial`, le PID du fetch et la commande de finalisation (build, check, surprise build, panel build, pytest).
