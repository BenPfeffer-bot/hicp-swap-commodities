# 0008 — Dates du premier coupon dans la fiche du titre

Date du 2026-12-30. Statut proposé.

## Contexte

`_schedule` remontait de l'échéance par pas d'un an, sans connaître la date de jouissance. Avant le premier coupon, le couru partait d'un coupon inexistant et un faux coupon entrait dans les flux. `carry` multipliait le coupon plein par chaque date, faux coupon compris.

## Décision

`BONDS` porte la jouissance et le premier coupon. Un test les compare à `vendor/iice/instruments`. `_schedule` rend les dates et les montants des vrais coupons ; `cashflows`, `real_bond_inputs` et `carry` passent tous par elle. `cashflows` reçoit donc la jouissance et le premier coupon en plus de l'échéance.

Un règlement avant la jouissance, ou à l'échéance et après, lève une `ValueError`.

La liste des jours fermés TARGET n'a plus qu'une définition, dans `data_macro`, de 1990 à 2099. Un test la compare à la copie de `TARGET2.csv`, de 2023 à 2040.

## Conséquences

- Ajouter un titre demande sa date de jouissance et son premier coupon.
- Des cotations synthétiques antérieures à la jouissance sont refusées.
