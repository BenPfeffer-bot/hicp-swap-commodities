# Essais de spécification (registre de multiplicité)

Toute spécification évaluée sur la valeur relative Bund (`src/bund_rv.py`), dans l'ordre, avec ce qui a été vu et le verdict. La correction de Holm d'une table ne couvre que les tests de cette table, pas cette liste : un gain trouvé après plusieurs essais pèse moins que le même gain trouvé au premier. Tout nouvel essai ajoute sa ligne ici **avant** son premier chiffre.

Sources : `git log`, corps et commentaires des PR #6 et #7, `docs/assumptions.md` (« Valeur relative Bund »). Écrit le 2026-12-13.

## Cadre commun

- Données : Bundesbank BBSSY par titre, quotidien, depuis 2015 ; univers de survivants (seuls les titres échus depuis 2022 environ restent dans l'API).
- Règle (inchangée depuis R1) : |z| > 2, z sur les 60 dernières cotations valides de l'écart à la courbe ; exécution à la cotation suivante ; sortie à la cotation qui suit le premier changement de signe de z, ou 20 cotations après l'entrée.
- Seule la mesure du gain change d'un essai à l'autre à partir de R4.

## Essais évalués

| # | Ce qui change | Commit | Chiffres vus | Verdict affiché |
|---|---|---|---|---|
| R1 | Règle fixée avant tout backtest ; gain = variation de l'écart à la courbe (bp), sans coût | 7300b16 | Premiers chiffres publiés à la tête 7a2405e (PR #6) : titres n = 3267, gain moyen 0,59 bp, t naïf 18,8 ; trades de courbe n = 185, 0,92 bp, t 1,11 | « retour à la moyenne » sur les titres, rien sur les trades de courbe |
| R2 | Correction : prix à terme depuis le prix sale publié, échéance déduite du couru après le 1er détachement | 7a2405e | Faite après des premiers chiffres (protocole) ; la PR #6 ne publie pas ceux d'avant ce commit | correction de calcul, règle inchangée |
| R3 | Correction : z sur les seules cotations valides, cotation rejetée sautée au lieu de fermer le trade (revue) | 33a3cfe | Titres n = 3267 → 3530, gain moyen 0,62 bp, t naïf 19,9 | conclusion inchangée |
| R4 | Backtest après coûts : par tranche de maturité résiduelle et période, un bid-offer complet par aller-retour, cas bas et haut, converti par la DV01 du titre ; position non couverte | c35a124 (étiquette 1-2 ans : 073cc7c) | Net bas positif partout (+0,08 bp en 5-10 ans à +1,18 bp en 1-2 ans) ; net haut négatif partout (−1,8 à −4,6 bp) ; meilleure tranche brute : 1-2 ans (1,54 bp) | non démontré : dépend du coût réel ; jambe de couverture non comptée |
| H1 | Gain couvert par le barbell des deux voisins (DV01 et maturité neutres), coût par jambe ; confirmatoire 2021-07-01 → 2026-11-30, t unilatéral Newey-West mensuel, Holm sur 5 tranches | protocole c6245c4, tests 4ce633d, code bd1baad | Brut couvert 0,02 à 0,65 bp ; net bas −0,07 (1-2 ans) à −0,56 bp ; net haut −5 à −12 bp | **ne paie pas** : 2-5, 5-10, 10-15, 15+ « ne paient pas » au coût bas (p Holm < 0,001) ; 1-2 ans non démontré (point mort 0,46 centime par jambe, IC [0,16 ; 0,76]) |

R2 et R3 sont des corrections, pas des choix de modèle. Elles comptent quand même : chacune a été faite après avoir vu des chiffres.

## Enregistrés avant évaluation

| # | Spécification | Rôle | Statut |
|---|---|---|---|
| H1 | Gain couvert par un barbell des deux Bunds voisins (DV01 et maturité neutres), coût par jambe ; échantillon confirmatoire entrées 2021-07-01 → 2026-11-30 ; test t unilatéral Newey-West (2 retards) sur la moyenne mensuelle par tranche ; Holm à 5 % sur 5 tranches par famille de conclusions. Protocole : `docs/assumptions.md`, « Backtest couvert (protocole H1) ». Diagnostics hors décision : entrée retardée de 1 et 2 cotations, table par année, entrées antérieures (exploratoire). | confirmatoire sur l'historique | enregistré le 2026-12-13 (c6245c4, avant le code bd1baad ; poussé avec lui, donc l'ordre repose sur git local et sur le protocole de la tâche `task_f7a2fdb27f1b`) ; évalué, voir le tableau ci-dessus |
| F1 | Suivi en avant du 1-2 ans couvert, net du coût bas, unilatéral à 5 %, entrées à partir du 2026-12-13 sur les nouvelles cotations BBSSY. Durée fixée par commit avant le premier trade suivi (n_mois = (2,49 · σ_m / μ)², sur H1). | seul test qui peut confirmer | enregistré le 2026-12-13 ; **sans objet** : μ = −0,07 bp par mois sur H1, aucune durée n'a de puissance (`N_MOIS = nan`) |

Pourquoi F1 porte sur le 1-2 ans : c'est la meilleure tranche brute de R4. Dans l'historique, ce choix est donc exploratoire ; il n'a de valeur de preuve que sur des données que personne n'a vues.
