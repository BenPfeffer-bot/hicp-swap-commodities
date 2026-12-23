# Synthèse L5 — point mort DE 10y vs commodités et publications

> **À recalculer (2026-12-23).** Chiffres d'avant la correction de la courbe nominale Bundesbank, un taux annuel lu comme continu : point mort trop haut de z − ln(1+z), soit, en médiane annuelle, moins de 0,3 bp de 2015 à 2021 et 2,4 à 5 bp depuis 2023. Les données de marché, macro et FRED nécessaires manquaient pour les refaire. Le Δ de cette erreur est petit (10y : σ 0,08 bp par jour, 0,18 par semaine, contre 3,2 et 7,0 pour le point mort), mais l'effet sur ces résultats n'a pas été mesuré. Détail : `docs/assumptions.md`, « Point mort (breakeven) ». Vaut aussi pour les figures et les fichiers JSON de ce dossier.

Panel 2015-01-02 → 2026-11-27 (jours TARGET) ; cible point mort ZC DE 10y (5y exploratoire, résultats dans chaque rapport). Pass-through et TTF à partir du 2017-10-23. Chaque résultat journalier est recoupé en hebdo (W-FRI) ; TTF winsorisé 1/99 % (brut en comparaison).

## Cinq résultats

1. **Le pétrole passe dans le point mort 10y : ~0,38 bp pour +1 % de Brent** (hebdo, régression jointe, t HAC 6,1) ; 0,37 bp sur 21 jours (t 4,6). En journalier h=1, seulement 0,09 bp (t 2,4) : bruit du point mort et clôtures non synchrones. Par sous-période (hebdo, h=4 sem.) : 0,34 / 0,18 (n.s., p 0,357) / 0,44 bp avant 2021 / 2021-2023 / après 2023. Le cuivre ajoute 0,31 bp par % (t 3,4) ; R² hebdo h=4 = 0,32.
2. **Le gaz TTF pèse peu une fois le Brent contrôlé** : 0,03 bp par % en hebdo (t 0,8), 0,08 sur 4 semaines (t 1,6), 0,12 sur 21 jours (t 2,9). Winsorisé ou brut, même conclusion (21 j brut : 0,12, t 3,0).
3. **Cointégration point mort–Brent, pas point mort–TTF** : Engle-Granger p 0,006 (jour) / 0,007 (hebdo), Johansen rang 1 ; avec le TTF, p 0,107 / 0,158, rang 0. Granger en hebdo (Wald HAC) : Brent p 0,016, cuivre p 0,009, TTF p 0,454. En journalier, 3/6 séries « causent » Δbe à 5 %, ce qui peut venir en partie des clôtures non synchrones (futures US après la Bundesbank) et du bruit du point mort.
4. **Les corrélations sont instables et nettement plus fortes en hebdo** : Δbe–Brent 0,13 / 0,10 / 0,18 en journalier contre 0,35 / 0,27 / 0,56 en hebdo (avant 2021 / 2021-2023 / après 2023). À rapporter par sous-période, jamais en un seul chiffre.
5. **Aucune réaction significative du point mort aux surprises macro (hors flash)** : sur 10 indicateurs, aucun β [−1,+1] significatif à 10 % (p min 0,107) ; 96-142 événements par indicateur, effet minimal détectable 0,6-1,9 bp par σ de surprise. |Δbe| moyen les jours de publication : 2,24 bp contre 2,23 bp (p 0,950). En hebdo, seul us_cpi_headline_mom ressort à 10 %. Flashs (erreur de mesure) : 2/7 à 10 %, dont le core EA (0,80 bp par σ, p 0,066 ; hebdo 0,91, p 0,042).

## Limites

- **Proxy** : point mort Bund€i reconstruit, pas un swap HICPxT ; prime de liquidité, marché étroit. Depuis 2023-04 le 10y est interpolé entre le 2033 et le 2046 : Δ journaliers bruités (corrélation 0,53 avec le contrôle BCE), d'où l'hebdo comme référence. Sensibilité aux commodités attendue plus faible qu'en 1y.
- **Surprises** : réel − AR(p), sans consensus ; une partie était anticipée, ce qui biaise les β vers 0.
- **Dates `rule`** (flashs, PPI, enquêtes de la Commission) : ±1-2 jours ouvrés ; la fenêtre [−1,+1] n'absorbe que ±1 jour. Flashs : `actual` = valeur finale (erreur de mesure).
- **Prix** : futures Yahoo non ajustés du roll (TTF : 114 jours avec |r| > 10 %, winsorisés), clôtures US postérieures à la Bundesbank ; régressions contemporaines, sans identification causale.

Détails : `descriptive.md`, `cointegration.md`, `passthrough.md`, `events.md` et figures PNG dans `reports/stats/`.
