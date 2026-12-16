# ADR 004 · Choix du modèle de détection des pannes

**Date** 17/11/2026 · **Auteur** Moufti Firdaous · **Groupe** 5IADA2

## Contexte

Une panne manquée coûte plus cher qu’une fausse alerte. Nous privilégions donc le rappel, tout en mesurant le nombre d’interventions inutiles. Les cinq essais du [compte rendu](../../COMPTE_RENDU.md) portent sur les mêmes 1 000 relevés de test de la v1, dont 136 pannes.

## Options étudiées

| Modèle | Seuil | Rappel | Précision |
|---|---:|---:|---:|
| Régression logistique, C = 1 | 0,30 | 0,750 | 0,622 |
| Régression logistique, C = 0,01 | 0,30 | 0,691 | 0,653 |
| Régression logistique, C = 1 | 0,25 | 0,794 | 0,581 |
| Régression logistique, C = 1 | 0,20 | **0,838** | 0,543 |
| Forêt aléatoire | 0,30 | 0,728 | 0,562 |

La régularisation plus forte donne la meilleure précision, mais laisse passer le plus de pannes. La forêt est moins performante que la régression logistique par défaut sur les deux critères. Le seuil de 0,25 offre un compromis intermédiaire.

## Décision

Nous retenons la **régression logistique avec C = 1 et un seuil de 0,20**. Elle détecte 114 des 136 pannes, soit le meilleur rappel observé. À l’inférence, une alerte est déclenchée lorsque la probabilité de panne atteint ou dépasse 0,20.

| Référence | Valeur |
|---|---|
| Expérience MLflow | `maintai` |
| Identifiant du run | `4dfd6b7605e64015aa4fb6eb6486ec3a` |
| Données | v1, 5 000 relevés dont 4 000 pour l’entraînement |
| `data_md5` | `73e0b7cb3c6f795c70c3ddf970b99c15` |
| Commande sur la v1 | `python -m maintai.train --threshold 0.2` |

## Conséquences

Par rapport au seuil de 0,30, les pannes manquées passent de 34 à 22 et les fausses alertes de 62 à 96. Nous acceptons cette hausse pour détecter 12 pannes supplémentaires. Il faudra suivre la charge de l’équipe de maintenance et le coût réel des interventions. Si les alertes deviennent trop nombreuses, le seuil de 0,25 sera à réévaluer sur un jeu de validation indépendant.

Le seuil doit accompagner le modèle lors du déploiement. Il est enregistré dans les paramètres du run MLflow et doit être appliqué à la probabilité de panne. La comparaison avec la v2 utilise un autre jeu de test et ne permet pas à elle seule de changer cette décision.
