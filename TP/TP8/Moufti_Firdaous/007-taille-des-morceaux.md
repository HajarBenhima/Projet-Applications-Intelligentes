# ADR 007 · Taille des morceaux

Date : 08/12/2026 · Auteurs : à compléter

## Contexte

En séance 11, le modèle de langage lira les passages retrouvés dans le corpus de maintenance. Le choix du découpage doit tenir compte de la fréquence à laquelle ces passages contiennent la réponse et de la quantité de texte transmise au modèle.

## Options étudiées

Chaque réglage a été testé sur les mêmes 15 questions. Le hit@k indique la proportion de questions pour lesquelles le passage attendu figure parmi les k premiers résultats. Le tableau donne les résultats en nombre de questions réussies sur 15.

| Taille et chevauchement | Morceaux | Indexation | 1ᵉʳ passage (hit@1) | 3 premiers (hit@3) | 14 premiers (hit@14) |
|---|---:|---:|---:|---:|---:|
| 30 mots, dont 10 en commun | 118 | 8 s | 8/15 | 11/15 | Non mesuré |
| 150 mots, dont 30 en commun | 22 | 6 s | 10/15 | 13/15 | 15/15 |

Avec les morceaux de 150 mots, les deux questions sur les chiffons huileux et sur la courroie du compresseur C1 expliquent le passage de 13/15 à 15/15. Pour chacune, le premier passage attendu se trouve entre la 4ᵉ et la 14ᵉ place.

| Découpage | Avantages | Inconvénients |
|---|---|---|
| 30 mots, chevauchement de 10 | Trois extraits représentent au plus 90 mots. Le technicien peut les parcourir rapidement et ils occupent peu de place dans la requête au modèle. | Un seuil et la consigne associée peuvent se retrouver dans deux extraits différents. Sur ce jeu de test, le passage attendu manque parmi les trois premiers résultats pour 4 questions sur 15. |
| 150 mots, chevauchement de 30 | Un extrait peut contenir à la fois le seuil, la consigne et ses conditions d’application. Sur les 15 questions, deux questions supplémentaires obtiennent le passage attendu au premier rang et deux de plus dans les trois premiers résultats. | Trois extraits peuvent totaliser 450 mots. Le modèle doit alors repérer la consigne utile dans davantage de texte, qui peut aussi décrire d’autres situations. |

## Décision

Nous retenons les morceaux de **150 mots avec un chevauchement de 30 mots**. Si le modèle lit trois passages par question, il reçoit le passage attendu pour 13 questions sur 15 avec ce réglage, contre 11 sur 15 avec les morceaux de 30 mots. Le gain se retrouve dès le premier passage (10/15 contre 8/15).

## Conséquences

Le modèle pourra lire une consigne et son contexte dans un même extrait. Pour trois passages, il pourra recevoir jusqu’à 450 mots de documents, contre 90 avec le découpage court. En séance 11, il faudra vérifier que le modèle utilise la bonne consigne dans ces passages plus longs. Deux questions sur quinze restent sans passage attendu dans les trois premiers résultats.
