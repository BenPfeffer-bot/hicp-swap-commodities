# 0002 — Chiffres officiels d'IPCH par pays dans un module à part (`src/official_releases.py`)

Date : 2026-12-17. Statut : proposé (accepté au merge de Ben).

## Contexte
Après une publication, il faut l'IPCH flash et définitif de DE, ES, FR et IT, avec la source et l'heure de publication. `data_macro` ne garde que la dernière valeur Eurostat, sans stade ni date exacte. `flash_vintages` télécharge la page du flash zone euro mais ne lit pas son tableau par pays. Les instituts nationaux n'étaient lus par aucun code.

## Deux formes envisagées
1. De nouvelles sources dans `data_macro.RAW`. Elles passeraient par `fetch_all` et son cache `ref_period, value`, qui n'a ni stade, ni heure, ni raison d'absence ; il faudrait changer ce contrat pour toutes les séries.
2. Un module en aval, qui réutilise `data_macro` (URL Eurostat, cache, CPI US) et `flash_vintages` (recherche de la page, quota).

## Décision
Forme 2. Interface : `python -m src.official_releases {fetch [--month AAAA-MM] | compare}`, fichier `data/processed/official_releases.csv` (schéma `OFFICIAL_RELEASES`), une fonction `parse_*` par source, testée sur des réponses enregistrées. Rien ne change dans `data_macro` ni `flash_vintages`.

- Le fichier ne contient pas l'heure de lecture (elle est affichée) : deux lectures de la même source donnent les mêmes octets.
- Tout champ, unité, statut ou libellé inattendu lève une erreur ; la source en cause reste vide et la commande sort en 1. Une valeur pas encore publiée sort en 3. Un statut inattendu n'est refusé que pour le mois demandé.
- Sans `--month`, le mois ne dépend pas des seules sources : le jour du flash, la page d'Eurostat peut paraître avant l'API, et le mois précédent passerait pour complet. `due_month` part de `rule_flash_ea` moins un jour ouvré.
- L'attente due au quota ou aux erreurs 5xx sur les pages du flash est plafonnée à 10 minutes ; des pages lentes peuvent faire durer la lecture davantage. La collecte longue de `flash_vintages` garde son attente sans plafond.
- Les pages du flash ne sont pas mises en cache ici : une page demandée avant sa parution resterait « introuvable » dans le cache de `flash_vintages`.
- Destatis est « non couvert » : l'API GENESIS-Online exige un compte. La valeur allemande vient d'Eurostat seul.

## Conséquences
- `flash_vintages.resolve_month`, `Fetcher.request` et `html_lines` ont un deuxième appelant.
- Les identifiants (idbank INSEE, série INE, flux Istat) sont ceux de la base 2025 ; un changement de base fait échouer la lecture et demande de les mettre à jour.
