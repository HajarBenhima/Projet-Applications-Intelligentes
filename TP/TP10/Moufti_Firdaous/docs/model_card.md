# Fiche du modèle : MaintAI, prédiction de panne

Version : 1.0.0 · Date : 22/12/2026 · Équipe : Moufti Firdaous

## Ce que fait le modèle
Le modèle reçoit un relevé de quatre capteurs d'une machine et rend une probabilité de panne, entre 0 et 1. Si elle atteint le seuil, MaintAI affiche une alerte. Le modèle ne décide rien d'autre : c'est le chef d'équipe qui choisit de contrôler ou d'arrêter la machine.

C'est une régression logistique (scikit-learn 1.8.0) sur des variables standardisées.

## Données
Données **synthétiques**, générées par `python -m maintai.dataset` (graine 42) : aucune mesure réelle.

- 5 000 relevés : 4 000 pour l'entraînement, 1 000 pour le test, avec la même part de pannes dans les deux.
- Cible : `failure` (1 = panne). Taux de panne : 13,6 %.

| Variable | Sens | Unité | Plage dans les données |
|---|---|---|---|
| `temperature_c` | température du moteur | °C | 23,5 à 94,5 |
| `vibration_mm_s` | vitesse de vibration | mm/s | 0,02 à 22,23 |
| `load_pct` | charge | % de la capacité nominale | 20 à 100 |
| `runtime_hours` | heures de fonctionnement cumulées | h | 3 à 20 000 |

## Performances
Sur les 1 000 relevés de test (136 pannes), au seuil 0,15 :

| | MaintAI | « Jamais de panne » |
|---|---|---|
| Rappel | 0,875 | 0 |
| Précision | 0,500 | non définie (aucune alerte) |
| F1 | 0,636 | 0 |
| Exactitude | 0,864 | 0,864 |
| Coût pour 1 000 relevés | 348 500 DH | 1 360 000 DH |

L'exactitude est la même dans les deux cas : elle ne suffit pas pour juger ce modèle. MaintAI détecte 119 pannes sur 136, en rate 17, et donne 119 fausses alertes.

## Seuil d'alerte
Seuil utilisé : 0,15

C'est le seuil le moins cher parmi ceux testés, de 0,05 à 0,95, avec une panne ratée à 10 000 DH et une fausse alerte à 1 500 DH (ADR 009). Il coûte 348 500 DH pour 1 000 relevés, contre 433 000 DH à l'ancien seuil 0,3. En échange, une alerte sur deux est fausse. Si les coûts changent, le seuil est à recalculer avec `python -m maintai.evaluation`.

## Ce qui compte pour le modèle
Les deux méthodes donnent le même ordre :

| Variable | Coefficient | Importance par permutation |
|---|---|---|
| `vibration_mm_s` | 2,164 | 0,519 |
| `temperature_c` | 1,370 | 0,171 |
| `load_pct` | 1,248 | 0,162 |
| `runtime_hours` | 0,718 | 0,055 |

Pour une alerte, `POST /v1/explain` donne la contribution de chaque variable à la probabilité. Cette explication décrit le calcul du modèle, pas la cause physique de la panne.

## Limites
- Les données sont inventées : ces performances ne disent rien de la qualité du modèle sur de vraies machines.
- Le modèle rate encore 17 pannes sur 136, et une alerte sur deux est fausse.
- Il ne voit que quatre mesures. Il ignore le type de machine, la date du dernier entretien et l'évolution des mesures dans le temps.
- Hors des plages du tableau ci-dessus, il extrapole. L'API accepte par exemple jusqu'à 150 °C et 100 000 h.
- Le seuil a été choisi sur le jeu de test : le coût annoncé est sans doute un peu optimiste.
- Il ne dit ni quand la panne arrivera, ni quelle pièce est en cause.

## Usage prévu
**Prévu :** aider l'équipe de maintenance à choisir les machines à contrôler en premier, et servir de support de cours.

**À ne pas faire :** arrêter ou redémarrer une machine automatiquement, remplacer les contrôles de sécurité ou l'entretien prévu, conclure qu'une machine sans alerte est sûre, ou l'utiliser dans un vrai atelier sans l'avoir réentraîné et évalué sur des données réelles.
