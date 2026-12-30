# 0009 — Surprise du flash et point mort dans un module à part (`src/surprise_breakeven.py`)

Date du 2026-12-30. Statut proposé.

## Contexte

L'étude d'événements de `stats_v2` mesure la surprise contre un AR(p), sur une fenêtre fixe autour de la publication. Ici, la prévision est lue dans un fichier, la fenêtre commence avant elle, et un seul calcul est prévu.

## Décision

Un module en aval de `breakeven`, en deux commandes.

- `prepare` lit un CSV d'une ligne par mois : mois, dates de la prévision et de la publication, valeur prévue, valeur publiée. Il refuse une date qui n'est pas écrite AAAA-MM-JJ, un mois absent, en double ou daté d'un autre jour que le premier. Il vérifie les sha256 des entrées, puis le nombre d'événements et la dispersion attendus, donnés en argument. Il écrit la liste des événements et les prix dans deux fichiers séparés, avec un manifeste.
- `measure` est la seule à les croiser : elle demande `--real-slope` et le sha256 du manifeste relu, et refuse un second lancement.

La valeur prévue et la valeur publiée doivent porter sur le même indice : le module ne convertit rien. Les bornes d'une fenêtre sont des jours où la Bundesbank a publié une courbe ; certains jours TARGET n'en ont pas.

`bond_level(lag_control=True)` donne en plus `b_sa_control`, le `b_sa` calculé avec la saisonnalité des premières publications. `two_seasonalities` en tire la variante de `be_zc`, avec les mêmes cotations et les mêmes paires de titres.

## Conséquences

- Les prévisions ne sont pas fournies : l'étude ne peut pas être refaite avec ce dépôt seul. Les tests utilisent des prévisions, des surprises et des prix inventés.
- Le calcul exploratoire a été fait une fois, sur le passé, avec une version locale antérieure de ce code, non publiée. Aucune association n'a été détectée, à 10 ans ni à 5 ans, ce qui n'en exclut pas une. L'échantillon commence avant mars 2021, alors que le contrôle de saisonnalité sur premières publications n'existe qu'à partir de cette date. Les chiffres détaillés ne sont pas dans le dépôt.
- `breakeven.parquet` ne change pas.
- `diagnose-lag` change de calcul sur un point : quand une seule base d'indice couvre les 61 mois d'une fenêtre, la saisonnalité vient des niveaux publiés, sans le raccord entre les bases 2015 et 2025. Une fenêtre à base unique n'a donc plus besoin de la moyenne 2025, connue plus tard. Le facteur de raccord s'annule dans les variations : sur les fixings du dépôt et des cotations inventées de 2021 à 2026, le texte affiché est identique et `be_zc_lag` bouge de 1,4e-12 pb au plus.
