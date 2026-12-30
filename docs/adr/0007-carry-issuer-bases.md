# 0007 — Portage indexé dans la base de l'émetteur

Date du 2026-12-30. Statut proposé.

## Contexte

`carry` divisait deux indices de référence lus dans une seule série, qui raccorde les bases 2015 et 2025 par un facteur constant. L'émetteur change de base le 2026-03-02 par l'indice de base publié de chaque titre. Les deux méthodes s'écartent dès que le calcul lit des mois de 2025 et de 2026.

## Décision

`issuer_fixings(origin, asof)` rend les fixings parus, une série par base. `carry(..., fix, old)` lit chaque date dans la base en vigueur ce jour-là et la divise par l'indice de base du titre. La fiche passe toujours les deux séries.

`old` est facultatif. Sans lui, `fix` doit être dans une seule base et le résultat ne change pas. Si les mois lus vont de 2025 à 2026, `carry` lève une `ValueError` : une série raccordée y donnerait un portage faux sans le dire.

Corriger le raccord dans `zc_curve.load_fixings` est écarté : remplacer décembre 2025 par sa valeur en base 2025 fausserait les dates de février 2026, encore en base 2015.

## Conséquences

- Un appel direct à `carry` pour une transaction de fin janvier à fin mars 2026 doit passer les deux séries.
- Le portage est vide, avec la raison, si décembre 2025 manque en base 2025 ou n'y est pas encore paru.
- Un prochain changement de base demandera une troisième série.
