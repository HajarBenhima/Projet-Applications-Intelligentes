# ADR 009 : le seuil par le coût

Date : 22/12/2026 · Auteurs : Ouafri Manal

## Contexte
Le chef d'atelier trouve qu'il y a trop de pannes imprévues. Le seuil 0,3 avait été choisi à l'œil (ADR 004), sans tenir compte du prix des erreurs. On retient 10 000 DH pour une panne ratée et 1 500 DH pour une fausse alerte.

## Options étudiées
Mesures sur les 1000 relevés de test, qui contiennent 136 pannes :

| Option | Seuil | Rappel | Précision | Alertes | Pannes ratées | Coût (DH) |
|---|---|---|---|---|---|---|
| 1. Garder l'ancien seuil | 0,30 | 0,750 | 0,622 | 164 | 34 | 433 000 |
| 2. Meilleur F1 | 0,35 | 0,721 | 0,649 | 151 | 38 | 459 500 |
| 3. Le moins cher | 0,15 | 0,875 | 0,500 | 238 | 17 | 348 500 |

1. Seuil 0,30 : moins d'alertes à traiter, mais une panne sur quatre est ratée.
2. Seuil 0,35 : meilleur équilibre entre rappel et précision, mais le F1 ne tient pas compte des coûts.
3. Seuil 0,15 : deux fois moins de pannes ratées que 0,30, mais plus de fausses alertes.

## Décision
On choisit le seuil 0,15, car c'est le moins cher : 84 500 DH de moins que le seuil 0,30 sur 1000 relevés. Il est proche du seuil théorique : 1 500 / (1 500 + 10 000) = 0,130.

## Conséquences
- Les pannes ratées passent de 34 à 17 sur 1000 relevés.
- Les alertes passent de 164 à 238, et une sur deux est fausse. L'atelier aura donc plus de contrôles à faire.
- Il faudra vérifier que les techniciens continuent à prendre les alertes au sérieux.
- Si les coûts ou les données changent, il faudra recalculer le seuil avec `python -m maintai.evaluation`.
