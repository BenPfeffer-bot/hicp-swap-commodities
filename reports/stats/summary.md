# Synthèse L5 — point mort DE 10y vs commodités et publications

> Recalculé le 2026-12-23 sur les mêmes données sources, arrêtées au 2026-11-27 (échantillon effectif réduit pour certaines estimations Nelson-Siegel), après la correction de la courbe nominale Bundesbank. L'écart avec les chiffres publiés auparavant mélange cette correction et des changements de code antérieurs, dont l'effet n'a pas été isolé commit par commit. Tous les résultats sont in-sample. Détail : `docs/assumptions.md`, « Point mort (breakeven) ».

Panel 2015-01-02 → 2026-11-27 (jours TARGET) ; cible point mort ZC DE 10y (5y exploratoire, résultats dans chaque rapport). Pass-through et TTF à partir du 2017-10-23. Chaque résultat journalier est recoupé en hebdo (W-FRI) ; TTF winsorisé 1/99 % (brut en comparaison). Publications : jeu d'origine de cette étude, d'avant les valeurs flash tirées des communiqués Eurostat ; la v2 (`events_v2.md`) utilise ces valeurs.

## Cinq résultats

1. **Le pétrole passe dans le point mort 10y : ~0,37 bp pour +1 % de Brent** (hebdo, régression jointe, t HAC 6,1) ; 0,36 bp sur 21 jours (t 4,6). En journalier h=1, seulement 0,09 bp (t 2,5) ; explications possibles, non testées : bruit du point mort, clôtures non synchrones. Par sous-période (hebdo, h=4 sem.) : 0,34 / 0,17 (n.s., p 0,368) / 0,43 bp avant 2021 / 2021-2023 / après 2023. Le cuivre ajoute 0,31 bp par % (t 3,4) ; R² hebdo h=4 = 0,32.
2. **Le gaz TTF pèse peu une fois le Brent contrôlé** : 0,03 bp par % en hebdo (t 0,8), 0,08 sur 4 semaines (t 1,6), 0,13 sur 21 jours (t 2,9). Winsorisé ou brut, même conclusion (21 j brut : 0,13, t 3,1).
3. **Cointégration point mort–Brent ; point mort 10y–TTF, pas établie au seuil de 5 %** : Engle-Granger p 0,005 (jour) / 0,005 (hebdo), Johansen rang 1 ; avec le TTF, p 0,096 / 0,145, rang 0 (en journalier, p passe sous 10 % au recalcul : 0,107 avant). Sur le 5y–TTF, exploratoire, Engle-Granger passe sous 5 % (p 0,023 / 0,018, hebdo indicatif) mais le rang de Johansen est 0 : les deux tests se contredisent. Granger en hebdo (Wald HAC) : Brent p 0,017, cuivre p 0,009, TTF p 0,466. En journalier, 3/6 séries « causent » Δbe à 5 %, ce qui peut venir en partie de relevés non synchrones (futures supposés relevés après la Bundesbank) et du bruit du point mort.
4. **Les corrélations sont instables et nettement plus fortes en hebdo** : Δbe–Brent 0,13 / 0,10 / 0,18 en journalier contre 0,35 / 0,27 / 0,56 en hebdo (avant 2021 / 2021-2023 / après 2023). À rapporter par sous-période, jamais en un seul chiffre.
5. **Aucune réaction significative du point mort aux surprises macro (hors flash)** : sur 10 indicateurs, aucun β [−1,+1] significatif à 10 % (p min 0,113) ; 96-142 événements par indicateur, effet minimal détectable 0,6-1,9 bp par σ de surprise. |Δbe| moyen les jours de publication : 2,22 bp contre 2,21 bp (p 0,918). En hebdo, seul us_cpi_headline_mom ressort à 10 %. Flashs (erreur de mesure) : 2/7 à 10 %, dont le core EA (0,79 bp par σ, p 0,067 ; hebdo 0,90, p 0,044).

## Limites

- **Proxy** : point mort Bund€i reconstruit, pas un swap HICPxT ; prime de liquidité, marché étroit. Depuis 2023-04 le 10y est interpolé entre le 2033 et le 2046 : Δ journaliers bruités (corrélation 0,53 avec le contrôle BCE), d'où l'hebdo comme référence. Sensibilité aux commodités attendue plus faible qu'en 1y.
- **Surprises** : réel − AR(p), sans consensus ; une partie était anticipée, ce qui biaise les β vers 0.
- **Dates `rule`** (flashs, PPI, enquêtes de la Commission) : ±1-2 jours ouvrés ; la fenêtre [−1,+1] n'absorbe que ±1 jour. Flashs : `actual` = valeur finale (erreur de mesure).
- **Prix** : futures Yahoo non ajustés du roll (TTF : 114 jours avec |r| > 10 %, winsorisés), supposés relevés après la Bundesbank ; régressions contemporaines, sans identification causale.

Détails : `descriptive.md`, `cointegration.md`, `passthrough.md`, `events.md` et figures PNG dans `reports/stats/`.
