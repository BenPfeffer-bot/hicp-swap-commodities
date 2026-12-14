# Test unique du hedger RFQ sur futures Eurex réels (protocole)

Fixé le 2026-12-14, avant la première séance archivée : ce fichier est le premier commit de la PR qui crée l'archive
quotidienne (`src/eurex_archive.py`), avant tout code d'archive. Le manifeste de l'archive date chaque fichier
(`fetched_at`, UTC) ; aucune ligne n'y est antérieure à ce commit. Aucun code de ce dépôt ne calcule encore le chiffre
du test ; le script de lecture viendra dans une PR séparée, testé sur des données factices, avant la lecture.
Méthode relue le 2026-12-14 avant la première séance archivée ; ses changements sont intégrés (condition
(iii), gel des cinq fichiers, séances de la fin 2026).

## Question

La méthode finale du hedger (`docs/rfq-hedge.md`, itération 20) bat-elle les trois baselines quand la couverture est
exécutée en futures Eurex réels, au lieu du future synthétique CTD / CF du test de `docs/rfq-hedge.md` ? Aujourd'hui :
« non démontré sur futures réels ». Le test répond oui, non ou « non concluant ».

## Ce qui est figé

1. **Méthode et code** : fichiers figés pour la lecture, au commit 06d708d de `main` ; la lecture s'exécute sur ces
   versions, un sha256 différent invalide le test. La méthode est `src/rfq_hedge_method.py` ; événements, baselines
   B1, B2, B3, `residual` et `dm_hln` sont dans `src/rfq_hedge.py` ; cotations et paniers dans `src/bund_rv.py`,
   `src/bund_futures.py` et `src/breakeven.py`.

   | fichier | sha256 |
   |---|---|
   | `src/rfq_hedge_method.py` | `424ea22b7dc2b66bf79512e93fce660efc63dbfd887cdd9087d06ead59f8d8c0` |
   | `src/rfq_hedge.py` | `aa98d298df08125183189cf942e5182e9b011c3dbc3f155aa2c6f3da9016b697` |
   | `src/bund_rv.py` | `f425579580c12197a533870cabbb91d972a79dadd520dd8ea9df732e46b3c4ef` |
   | `src/bund_futures.py` | `1154cc26116f839d2cacc17b1dad302398bafb3494fade87eb2cdfb5f3a02e7a` |
   | `src/breakeven.py` | `35ce71e9dc9a45461ef08d39f5bf267bdd4d498b1d46e0d3eeecc3ff8414c743` |
2. **Événements** : la définition du point 1 de `docs/rfq-hedge.md` et ses choix d'application (titres fédéraux
   allemands de plus d'un an du panneau BBSSY, cotations retenues par `bund_rv` moins les sauts, contrat actif =
   première livraison trimestrielle à plus de 14 jours de t0, mêmes paniers et CTD de la veille). Poids des quatre
   méthodes calculés exactement comme dans `rfq_hedge test` : ex-ante depuis la veille p, et la méthode s'estime sur
   l'historique d'événements à futures synthétiques avec end1 < t0 (c'est la méthode figée ; l'estimer sur des futures
   réels serait une nouvelle méthode).
3. **Seul changement** : le P&L de la couverture. ΔF_k = settlement Eurex du contrat k, livraison active, à la date de
   cotation t0 + H du titre, moins le settlement à t0, tous deux lus dans l'archive. Résidu = `rfq_hedge.residual` avec
   ce ΔF (comme `control_real`). Un événement est retenu seulement si les quatre méthodes ont leurs résultats :
   settlement présent aux deux dates pour chaque contrat de poids non nul dans au moins une méthode (même échantillon
   pour toutes, contrairement à `control_real`).
4. **Contrats** : FGBS, FGBM, FGBL, FGBX seulement. Les futures OAT, BTP et Bono archivés ne servent pas ici (pas de
   prix de titres non allemands dans BBSSY ; hedge multi-pays = chantier séparé, protocole à part).
5. **Fenêtre** : t0 de la première séance de l'archive au 2027-06-30, mais jamais avant le 2026-11-30. Les séances
   Eurex jusqu'au 2026-11-27 ont été lues dans le contrôle de `docs/rfq-hedge.md` ; la première exécution de l'archive
   recopie les ≈ 53 séances encore servies par Eurex, d'où cette borne. Prix des titres : BBSSY tel que servi à la
   lecture (tout titre de plus d'un an en t0 ≤ 2027-06-30 vit encore en juillet 2027) ; une cotation de la fenêtre que
   BBSSY ne sert plus, ou qui diffère de plus de 0,001 de l'instantané archivé le plus récent qui la contient, est
   prise dans l'archive et comptée dans le rapport. Les séances du 2026-11-30 au 2026-12-14 sont antérieures à ce
   protocole mais aucun résultat d'événement n'y a été calculé : le contrôle de `docs/rfq-hedge.md` a lu au plus les
   settlements du 2026-11-30 et du 2026-12-01, comme points d'arrivée d'événements t0 ≤ 2026-11-27.
6. **Lecture** : une seule fois, à partir du 2027-07-12 (H = 5 complet pour t0 = 2027-06-30), par un commit dont le
   message commence par `chore(rfq-hedge-real): read`, avec la sortie complète. Pas de seconde lecture après
   correction : une correction après lecture rend le résultat exploratoire et se déclare dans `docs/specs-tried.md`.

## Métrique, barre, verdict

- Métrique principale : RMS du résidu à H = 1 jour de cotation, en bp de DV01 du titre en t0, par tranche (Schatz,
  Bobl, Bund, Buxl selon les années restantes), moyenne simple des tranches présentes. Secondaire, publiée, jamais
  décisive : la même à H = 5.
- Barre : la meilleure des trois baselines **sur cette fenêtre en futures réels** (plus petit RMS à H = 1 parmi B1, B2,
  B3), plus exigeant que la barre B3 figée en développement, puisque les futures réels peuvent changer l'ordre.
- (i) RMS méthode ≤ 0,95 × RMS barre ; (ii) Diebold-Mariano unilatéral, correction HLN, Newey-West 5 retards, sur la
  série quotidienne d = moyenne sur les tranches du jour de (moyenne des e² méthode − moyenne des e² barre), p < 0,05
  (`rfq_hedge.dm_hln`).
- (iii) Neutralité du ratio. Pour chaque événement et chaque méthode, hr = Σ_k w_k × fdv01_k / dv01_p, comme dans
  `rfq_hedge test`. Écart par contrat, en bp : g_k = (ΔF réel_k − ΔF synthétique_k) / fdv01_k, à H = 1.
  s²_tranche = moyenne, sur les événements retenus de la tranche, de (Σ_k w_B3,k × fdv01_k × g_k / dv01_p)² / hr_B3².
  Série corrigée : d_adj = (e_m² − e_b²) − (hr_m² − hr_b²) × s²_tranche, agrégée par jour comme dans `dm_hln`
  (moyenne par tranche, puis sur les tranches du jour). Même DM unilatéral, HLN, Newey-West 5 retards, codé dans le
  script de lecture à partir de la formule de `dm_hln`, avec p < 0,05.
- Verdict : (i), (ii) et (iii) : « amélioration réelle sur futures réels » ; (ii) et (iii) sans (i) : « réelle mais
  petite » ; (ii) sans (iii) : « non concluant (ratio de couverture × bruit horaire) » ; sans (ii) : « pas
  d'amélioration », sauf la règle des 2 × ci-dessous. Publié à titre informatif, jamais décisif : le DM contre B3.
- **Non concluant**, sans autre lecture, si l'un des seuils manque : moins de 100 séances avec au moins un événement
  retenu (≈ 2/3 des ≈ 148 séances TARGET de la fenêtre ; Newey-West à 5 retards demande une série bien plus longue que
  5), moins de 5 000 événements retenus (le contrôle de 2 mois en avait 2 715 à H = 2), ou moins de 300 événements dans
  une des quatre tranches.

## Décalage horaire BBSSY / settlement

BBSSY est un prix Bundesbank du jour, fixé en séance ; le settlement Eurex est fixé vers 17:15. Le résidu mélange
donc le titre entre deux heures BBSSY et le future entre deux settlements. Aucun prix public ne permet de les
synchroniser (BBSSY n'est pas horodaté, Eurex ne donne pas de prix intrajournalier horodaté gratuitement). Traitement :

- Pas de correction des prix. Le bruit horaire γ entre dans le résidu multiplié par le ratio de couverture :
  E[e²] = E[e_synchrone²] + hr² Var(γ). Une méthode qui couvre moins que la barre gagne donc mécaniquement. Ordre de
  grandeur avec le contrôle : (0,999² − 0,976²) × 10,7 ≈ 0,49 bp², contre un gain synchrone de 0,087 bp² au test.
  D'où la condition (iii). Un échec ne réfute pas la méthode.
- Diagnostic publié, fixé maintenant : sur les mêmes événements, RMS de la barre avec futures synthétiques. Si le RMS
  de la barre en futures réels dépasse 2 × celui en futures synthétiques, le bruit horaire domine : un échec de (i) ou
  (ii) se lit alors « non concluant (bruit horaire) », pas « pas d'amélioration ». Cette règle ne vaut que pour les
  échecs ; (iii) couvre les victoires.
- Puissance, dite avant : le contrôle de `docs/rfq-hedge.md` (H = 2) donnait 3,35 bp en réel contre 0,51 à 0,82 en
  synthétique. À ce niveau de bruit, (i) est hors d'atteinte même si tout le gain synchrone passe (ratio ≈ 0,996) ;
  l'issue la plus probable est « non concluant (bruit horaire) ». H = 5, où le bruit des deux extrémités pèse moins
  qu'à H = 1, est publié pour le dire, sans changer le verdict.

## Rapport

Tables par méthode : n et n par tranche, RMS à H = 1 et H = 5, RMS par tranche, hr moyen sur la fenêtre ; s² par
tranche ; même table en futures synthétiques sur les mêmes événements ; ratio (i), statistique et p de (ii) et (iii) ;
DM contre B3 (informatif) ; séances manquantes de l'archive dans la fenêtre ; cotations prises dans l'archive au lieu de
BBSSY. B2 est lui aussi estimé sur ΔF synthétique (gel) : la barre est celle des baselines figées, pas celle d'un desk
qui les estimerait sur futures réels.
