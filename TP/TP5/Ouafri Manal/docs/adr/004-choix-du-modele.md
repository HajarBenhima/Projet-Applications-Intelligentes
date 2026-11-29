# ADR 004 : Choix du modèle et du seuil d'alerte de MaintAI

Date : 29/11/2026 · Auteurs : Manal Ouafri

## Contexte
MaintAI doit signaler les machines qui vont tomber en panne. Une panne manquée (faux négatif) coûte beaucoup plus cher qu'une fausse alerte (faux positif) : la métrique prioritaire est donc le **recall**, la precision venant en second.
Tous les entraînements sont suivis dans MLflow (expérience `maintai`) et les données sont versionnées par DVC, ce qui permet de comparer les réglages run par run, sur des données identifiées.

## Options étudiées
Runs MLflow sur les données v1 (`data_md5` = `73e0b7cb…`, 5000 relevés, n_train = 4000) :

| Run | Modèle | C | Seuil | recall | precision | accuracy |
|---|---|---|---|---|---|---|
| `4b06fe29` | logreg | 1.0 | 0.3 | 0.750 | 0.622 | 0.904 |
| `b1bae083` | logreg | 0.01 | 0.3 | 0.691 | 0.653 | 0.908 |
| `dc852e68` | logreg | 1.0 | 0.2 | **0.838** | 0.543 | 0.882 |
| `673c1bd9` | forest | – | 0.3 | 0.728 | 0.562 | 0.886 |

1. **Régression logistique, C = 1.0, seuil 0.3** (réglage par défaut) : bon compromis recall/precision, mais un quart des pannes est manqué.
2. **Régression logistique, C = 0.01** : la régularisation plus forte fait baisser le recall (0.691) ; à écarter.
3. **Forêt aléatoire (200 arbres), seuil 0.3** : plus lourde et moins interprétable, et moins bonne que la régression logistique sur le recall (0.728) comme sur la precision (0.562) ; elle n'apporte rien ici.
4. **Régression logistique, C = 1.0, seuil 0.2** : meilleur recall (0.838), au prix d'une precision plus faible (0.543).

## Décision
Nous retenons la **régression logistique avec C = 1.0 et un seuil d'alerte de 0.2**, parce que c'est le réglage qui manque le moins de pannes, ce qui répond à la contrainte principale du projet.

Le réglage a été confirmé sur la version actuelle des données (v2), qui est le modèle retenu :

- **Run MLflow : `7208d43273824b52bd35c11a5f44ce98`**
- **`data_md5` : `93fdeef2cac1893c4f720c16457eea75`** (données v2, 8000 relevés, commit « Données v2 » `5bef828`)
- Résultats : recall 0.824, precision 0.567, accuracy 0.897 (baseline : recall 0.0)

Le run équivalent sur la v1 est `dc852e68f0a643939d0268471a55ad08` (`data_md5` = `73e0b7cb3c6f795c70c3ddf970b99c15`).

## Conséquences
- **Ce que nous acceptons en échange** : plus de fausses alertes. Avec une precision d'environ 0.55, près d'une alerte sur deux est une fausse alerte, ce qui entraîne des inspections inutiles. C'est acceptable, car une inspection coûte moins cher qu'une panne.
- Le seuil 0.2 doit être celui de l'API en production (`MAINTAI_THRESHOLD=0.2`).
- Le modèle se retrouve par son identifiant de run ; ses données, par le `data_md5` et le reçu `data/sensors.csv.dvc` ; les versions exactes des bibliothèques, par le `requirements.txt` enregistré par MLflow (scikit-learn 1.8.0).
- À surveiller : si les données dérivent, il faudra ré-entraîner, puis comparer les runs sur un même jeu de test, et vérifier que le recall reste au-dessus de 0.8.
