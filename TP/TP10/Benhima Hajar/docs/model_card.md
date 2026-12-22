# Fiche du modèle : MaintAI, prédiction de panne

Version : 1.0.0 · Date : 22/12/2026 · Équipe : Benhima Hajar, Ouafri Manal, Moufti Firdaous

## Ce que fait le modèle
Le modèle reçoit un relevé de capteurs d'une machine et rend une probabilité de panne. Si elle dépasse le seuil, MaintAI lance une alerte. C'est le technicien ou le chef d'équipe qui décide d'intervenir ou non. Type de modèle : régression logistique sur variables standardisées (scikit-learn).

## Données
Données synthétiques, générées par `maintai/dataset.py` (pas de vraies machines). 5 000 relevés, quatre variables : `temperature_c` (°C), `vibration_mm_s` (mm/s), `load_pct` (% de charge), `runtime_hours` (heures de marche). La cible `failure` vaut 1 pour une panne, soit 13,6 % des relevés. Découpage stratifié 80 / 20 : 4 000 relevés d'entraînement, 1 000 de test.

## Performances
Sur le jeu de test, au seuil 0,15 : rappel 0,875, précision 0,500, F1 0,636, exactitude 0,864. La méthode « jamais de panne » a aussi 0,864 d'exactitude mais un rappel de 0 : elle ne voit aucune panne. Mesures sans seuil : AUC 0,944, AP 0,76.

## Seuil d'alerte
Seuil utilisé : 0,15

Choisi par le coût (ADR 009) : une panne ratée coûte 10 000 DH, une fausse alerte 1 500 DH. Sur 1 000 relevés de test, le seuil 0,15 coûte 348 500 DH (17 pannes ratées, 119 fausses alertes), contre 433 000 DH au seuil 0,3. Le seuil théorique est 0,13, proche.

## Ce qui compte pour le modèle
Ordre des variables, coefficients comme permutation : `vibration_mm_s` d'abord, puis `temperature_c`, `load_pct`, et `runtime_hours` en dernier. La route `/v1/explain` donne, pour un relevé, la contribution de chaque variable au logit : on voit quelle variable a fait monter (ou baisser) le risque de cette machine.

## Limites
- Les données sont inventées : les chiffres ne disent rien d'un vrai atelier tant qu'on n'a pas réentraîné sur de vrais relevés.
- Seules quatre variables : pas de type de machine, pas d'historique de maintenance, pas de bruit ni de pression.
- En dehors des plages vues à l'entraînement (ex. vibration très forte), le modèle extrapole et la probabilité n'est pas fiable.
- Une alerte sur deux est fausse au seuil choisi ; c'est voulu, mais ça peut lasser les équipes.
- Les explications décrivent le modèle, pas la cause physique de la panne.

## Usage prévu
Aider l'équipe de maintenance à savoir quelles machines inspecter en priorité. Le modèle ne doit pas servir à arrêter une machine automatiquement, ni à juger le travail d'un opérateur, ni sur un autre type d'équipement sans nouvel entraînement.
