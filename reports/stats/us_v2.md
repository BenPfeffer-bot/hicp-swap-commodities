# (a) Réplication US : Δ point mort US ~ Δlog Brent / WTI

> **À recalculer (2026-12-23).** Chiffres d'avant la correction de la courbe nominale Bundesbank, un taux annuel lu comme continu : point mort trop haut de z − ln(1+z), soit, en médiane annuelle, moins de 0,3 bp de 2015 à 2021 et 2,4 à 5 bp depuis 2023. Les données de marché, macro et FRED nécessaires manquaient pour les refaire. Le Δ de cette erreur est petit (10y : σ 0,08 bp par jour, 0,18 par semaine, contre 3,2 et 7,0 pour le point mort), mais l'effet sur ces résultats n'a pas été mesuré. Détail : `docs/assumptions.md`, « Point mort (breakeven) ».

ΔT5YIE, ΔT10YIE (FRED, bp, jours de cotation US) ~ Δlog prix (%) ; Brent = `DCOILBRENTEU` (forward-fill ≤ 3 jours sur le calendrier US), WTI = `DCOILWTICO`. Régressions univariées, NW 5 lags (jour) / 4 (hebdo W-FRI). Les lignes euro reprennent la même spécification (Brent seul) sur le panel TARGET. Le WTI et les points morts US clôturent tous deux à New York : pas de problème d'horaire côté US.

| fréq. | échantillon | cible | prix | spéc. | n | β | R² |
|---|---|---|---|---|---|---|---|
| jour | 2015+ | US BE 5y | brent | contemporaine | 2977 | 0,44 (5,5)*** | 0,131 |
| jour | 2015+ | US BE 5y | brent | Dimson Σ | 2977 | 0,49 (5,1)*** | 0,133 |
| jour | 2015+ | US BE 5y | wti | contemporaine | 2973 | 0,41 (5,6)*** | 0,108 |
| jour | 2015+ | US BE 5y | wti | Dimson Σ | 2971 | 0,56 (6,7)*** | 0,119 |
| jour | 2015+ | US BE 10y | brent | contemporaine | 2977 | 0,31 (5,5)*** | 0,111 |
| jour | 2015+ | US BE 10y | brent | Dimson Σ | 2977 | 0,37 (4,9)*** | 0,114 |
| jour | 2015+ | US BE 10y | wti | contemporaine | 2973 | 0,26 (4,0)*** | 0,075 |
| jour | 2015+ | US BE 10y | wti | Dimson Σ | 2971 | 0,40 (6,0)*** | 0,090 |
| jour | 2015+ | be_10y (Svensson) | brent | contemporaine | 2980 | 0,13 (3,1)*** | 0,016 |
| jour | 2015+ | be_10y (Svensson) | brent | Dimson Σ | 2980 | 0,38 (5,6)*** | 0,074 |
| jour | 2015+ | be_ns_10y (NS réel) | brent | contemporaine | 2935 | 0,12 (3,1)*** | 0,015 |
| jour | 2015+ | be_ns_10y (NS réel) | brent | Dimson Σ | 2935 | 0,37 (5,6)*** | 0,074 |
| jour | 2018+ | be_5y | brent | contemporaine | 2158 | 0,16 (2,8)*** | 0,019 |
| jour | 2018+ | be_5y | brent | Dimson Σ | 2158 | 0,51 (4,7)*** | 0,095 |
| jour | 2018+ | be_ns_5y | brent | contemporaine | 2158 | 0,16 (2,8)*** | 0,019 |
| jour | 2018+ | be_ns_5y | brent | Dimson Σ | 2158 | 0,49 (4,7)*** | 0,091 |
| jour | 2003+ | US BE 5y | brent | contemporaine | 5967 | 0,51 (7,5)*** | 0,077 |
| jour | 2003+ | US BE 5y | brent | Dimson Σ | 5962 | 0,57 (7,0)*** | 0,078 |
| jour | 2003+ | US BE 5y | wti | contemporaine | 5945 | 0,45 (5,8)*** | 0,064 |
| jour | 2003+ | US BE 5y | wti | Dimson Σ | 5929 | 0,61 (7,2)*** | 0,071 |
| jour | 2003+ | US BE 10y | brent | contemporaine | 5967 | 0,37 (7,6)*** | 0,091 |
| jour | 2003+ | US BE 10y | brent | Dimson Σ | 5962 | 0,43 (7,0)*** | 0,093 |
| jour | 2003+ | US BE 10y | wti | contemporaine | 5945 | 0,34 (6,7)*** | 0,080 |
| jour | 2003+ | US BE 10y | wti | Dimson Σ | 5929 | 0,46 (9,0)*** | 0,087 |
| hebdo | 2015+ | US BE 5y | brent | contemporaine | 622 | 0,64 (6,4)*** | 0,201 |
| hebdo | 2015+ | US BE 5y | brent | Dimson Σ | 622 | 0,67 (6,0)*** | 0,201 |
| hebdo | 2015+ | US BE 5y | wti | contemporaine | 622 | 0,61 (6,9)*** | 0,222 |
| hebdo | 2015+ | US BE 5y | wti | Dimson Σ | 622 | 0,63 (6,3)*** | 0,222 |
| hebdo | 2015+ | US BE 10y | brent | contemporaine | 622 | 0,43 (5,8)*** | 0,150 |
| hebdo | 2015+ | US BE 10y | brent | Dimson Σ | 622 | 0,47 (5,8)*** | 0,151 |
| hebdo | 2015+ | US BE 10y | wti | contemporaine | 622 | 0,41 (6,0)*** | 0,166 |
| hebdo | 2015+ | US BE 10y | wti | Dimson Σ | 622 | 0,45 (5,7)*** | 0,168 |
| hebdo | 2015+ | be_10y (Svensson) | brent | contemporaine | 621 | 0,41 (7,2)*** | 0,127 |
| hebdo | 2015+ | be_10y (Svensson) | brent | Dimson Σ | 620 | 0,46 (6,1)*** | 0,126 |
| hebdo | 2015+ | be_ns_10y (NS réel) | brent | contemporaine | 611 | 0,38 (6,7)*** | 0,127 |
| hebdo | 2015+ | be_ns_10y (NS réel) | brent | Dimson Σ | 611 | 0,45 (5,9)*** | 0,131 |
| hebdo | 2018+ | be_5y | brent | contemporaine | 449 | 0,60 (6,8)*** | 0,171 |
| hebdo | 2018+ | be_5y | brent | Dimson Σ | 449 | 0,68 (5,7)*** | 0,176 |
| hebdo | 2018+ | be_ns_5y | brent | contemporaine | 449 | 0,58 (6,8)*** | 0,168 |
| hebdo | 2018+ | be_ns_5y | brent | Dimson Σ | 449 | 0,66 (5,7)*** | 0,172 |
| hebdo | 2003+ | US BE 5y | brent | contemporaine | 1247 | 0,59 (3,1)*** | 0,077 |
| hebdo | 2003+ | US BE 5y | brent | Dimson Σ | 1246 | 0,77 (5,0)*** | 0,085 |
| hebdo | 2003+ | US BE 5y | wti | contemporaine | 1247 | 0,50 (2,7)*** | 0,068 |
| hebdo | 2003+ | US BE 5y | wti | Dimson Σ | 1246 | 0,71 (4,9)*** | 0,081 |
| hebdo | 2003+ | US BE 10y | brent | contemporaine | 1247 | 0,50 (7,3)*** | 0,113 |
| hebdo | 2003+ | US BE 10y | brent | Dimson Σ | 1246 | 0,59 (7,0)*** | 0,118 |
| hebdo | 2003+ | US BE 10y | wti | contemporaine | 1247 | 0,45 (6,3)*** | 0,116 |
| hebdo | 2003+ | US BE 10y | wti | Dimson Σ | 1246 | 0,58 (6,5)*** | 0,125 |

