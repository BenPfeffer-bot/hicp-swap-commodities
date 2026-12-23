# 0005 — Dernier fixing connu : règle propre à la fiche du matin

Date : 2026-12-23. Statut : proposé (accepté au merge de Ben).

## Contexte
Partout, un HICPxT du mois m est réputé connu le 1er de m+2 (`breakeven.last_known_month`). Sur la fiche, le fixing de novembre, paru le 17 décembre, restait donc ignoré jusqu'au 1er janvier.

## Décision
`breakeven.adjust`, `breakeven.bond_level`, `breakeven.build_ns` et `zc_curve.build` acceptent `known`, une fonction jour de négociation → dernier mois connu. Par défaut, c'est `last_known_month` : rien ne change pour les autres appelants. La fiche passe sa propre règle, `daily_sheet.known_month`, pour les jours affichés seulement. La règle est écrite dans `docs/assumptions.md`, section « Fiche du matin ».

## Écarté
Changer `last_known_month` : l'historique, les études et les rapports publiés changeraient.

## Conséquences
- `zc_curve.build` lit I_{B+1} par son mois : ce n'est plus toujours le dernier fixing connu.
- Le z-score et le signal gardent la règle prudente ; le niveau affiché peut donc s'écarter de celui qui les produit. La fiche le dit.
