# Fiche du modèle : MaintAI, prédiction de panne

Version : 1.0.0 · Date : 22/12/2026 · Équipe : Ouafri Manal

## Ce que fait le modèle
Le modèle reçoit un relevé de quatre capteurs et rend une probabilité de panne. Si cette probabilité atteint le seuil, une alerte est affichée. C'est le chef d'équipe qui décide ensuite d'intervenir ou non. Le modèle est une régression logistique sur des variables standardisées.

## Données
Les données sont synthétiques : elles sont générées par `maintai/dataset.py`. Il y a 5000 relevés, dont 4000 pour l'entraînement et 1000 pour le test (découpage stratifié).

- `temperature_c` : température du moteur, en °C
- `vibration_mm_s` : vitesse de vibration, en mm/s
- `load_pct` : charge, en % de la capacité nominale
- `runtime_hours` : heures de fonctionnement cumulées

La cible est `failure` (1 = panne). Le taux de panne est de 13,6 %.

## Performances
Sur les 1000 relevés de test, au seuil 0,15 :

| | MaintAI | Jamais de panne |
|---|---|---|
| Rappel | 0,875 | 0 |
| Précision | 0,500 | 0 (aucune alerte) |
| F1 | 0,636 | 0 |
| Exactitude | 0,864 | 0,864 |

L'exactitude est la même, mais MaintAI détecte 119 pannes sur 136, alors que l'autre méthode n'en détecte aucune.

## Seuil d'alerte
Seuil utilisé : 0,15

Il a été choisi par le coût (ADR 009) : 10 000 DH pour une panne ratée et 1 500 DH pour une fausse alerte. Sur 1000 relevés, il coûte 348 500 DH, contre 433 000 DH avec l'ancien seuil 0,3.

## Ce qui compte pour le modèle
D'après les coefficients et la permutation, l'ordre est le même : vibration, température, charge, puis heures de fonctionnement. Pour une alerte, `/v1/explain` donne la contribution de chaque variable à la probabilité.

## Limites
- Les données sont synthétiques : les performances sur de vraies machines ne sont pas connues.
- Il manque des variables utiles : type de machine, âge des pièces, historique des réparations.
- En dehors des plages vues à l'entraînement, la prédiction n'est pas fiable.
- Au seuil 0,15, une alerte sur deux est fausse et 17 pannes sur 136 sont encore ratées.
- Les explications décrivent le modèle, pas la cause physique de la panne.

## Usage prévu
Le modèle aide à choisir les machines à contrôler en priorité. Il ne doit pas servir à arrêter une machine automatiquement, à remplacer les contrôles de sécurité, ni à évaluer le travail des techniciens.
