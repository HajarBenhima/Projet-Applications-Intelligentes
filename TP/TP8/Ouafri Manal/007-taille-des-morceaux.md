# ADR 007 : taille des morceaux pour la recherche par le sens

Date : 08/12/2026 · Auteurs : [Ouafri Manal]

## Contexte
La recherche découpe les documents de maintenance en morceaux avant de calculer leurs vecteurs.
La taille des morceaux décide de ce que la recherche retrouve, et de ce que le LLM devra lire en séance 11.

## Options étudiées
1. 30 mots, chevauchement 10 : 118 morceaux, index en 6 s, hit@1 = 0,53, hit@3 = 0,73.
   Morceaux précis, mais ils perdent leur contexte (titre du document, machine concernée).
2. 150 mots, chevauchement 30 : 22 morceaux, index en 4 s, hit@1 = 0,67, hit@3 = 0,87.
   Meilleurs scores, chaque morceau garde son contexte, mais il est plus long à lire.

## Décision
Nous retenons 150 mots avec un chevauchement de 30, car ce réglage donne les meilleurs hit@1 et hit@3
sur nos 15 questions de test.

## Conséquences
En séance 11, le LLM lira 3 morceaux de 150 mots, soit environ 450 mots par question :
les réponses seront plus lentes et le LLM pourra se perdre dans des passages inutiles.
Il faudra surveiller les questions encore ratées (chiffons, courroie du compresseur C1),
où la réponse est noyée dans un gros morceau qui parle d'autre chose.