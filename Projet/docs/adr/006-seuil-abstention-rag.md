# ADR 006 : seuil d'abstention du RAG à 0,46

Date : 10/12/2026 · Auteur : Benhima Hajar

## Contexte
Le CDC demande que l'assistant cite ses sources et ne réponde pas quand les documents ne contiennent pas l'information. Une réponse inventée sur la sécurité est plus grave qu'un « je n'ai pas trouvé ».

## Options étudiées
Similarité cosinus du meilleur passage (embeddings de l'ADR 004), 13 questions de calibration :

| Seuil | Questions du corpus rejetées à tort | Questions hors corpus acceptées |
|---|---|---|
| 0,40 | 0 / 8 | 0 / 5, mais à 0,004 de la meilleure hors corpus (0,396) |
| **0,46** (milieu de la marge) | **0 / 8** | **0 / 5** |
| 0,52 | 0 / 8, mais à 0,01 de la pire du corpus (0,530) | 0 / 5 |

Vérifié ensuite sur 24 nouvelles questions : 0 abstention à tort sur 16, 1 réponse à tort sur 8 (« loi marocaine », similarité 0,69, que le seuil ne peut pas filtrer).

## Décision
Seuil 0,46, appliqué à la **question** (meilleur passage), pas à chaque passage : sous le seuil, l'assistant répond « Je n'ai pas trouvé cette information dans les documents indexés. » sans appeler le LLM.

## Conséquences
- Abstention immédiate (< 2 s) pour le hors-sujet.
- Les pièges proches du sujet (pays non couvert) passent le seuil : c'est le LLM qui doit refuser (ADR 007) ; avec lui, 0 réponse à tort sur 8.
- À recalibrer si le modèle d'embeddings ou le corpus change (`SAFETY_RAG_MIN_SIMILARITY`).
