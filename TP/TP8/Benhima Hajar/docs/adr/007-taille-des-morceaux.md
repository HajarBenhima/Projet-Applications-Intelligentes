# ADR 007 : taille des morceaux pour la recherche par le sens

Date : 08/12/2026 · Auteurs : Benhima Hajar (G22)

## Contexte
La recherche découpe les documents de `corpus/` en morceaux, puis rend les plus proches de la question. Il faut choisir la taille des morceaux : en séance 11, le LLM lira les morceaux trouvés pour répondre.

## Options étudiées
Mesures sur les 15 questions de `rag_eval/questions.jsonl`, modèle `qwen3-embedding:0.6b` :

| Taille, chevauchement | Morceaux | Index (s) | hit@1 | hit@3 |
|---|---|---|---|---|
| 30 mots, 10 | 118 | 49 | 0,53 | 0,80 |
| 60 mots, 15 | 55 | 35 | 0,53 | 0,87 |
| 150 mots, 30 | 22 | 23 | 0,67 | 0,87 |

1. **30 mots** : texte court pour le LLM. Mais les idées sont coupées en deux, et c'est le moins bon hit@3.
2. **60 mots** : bon hit@3, mais hit@1 faible. Le 1er résultat est souvent le titre du bon document, pas la réponse.
3. **150 mots** : le meilleur hit@1 et le meilleur hit@3 (à égalité), et l'index le plus rapide à construire. Mais il y a plus de texte à lire pour le LLM.

## Décision
**150 mots, chevauchement 30.** C'est la meilleure option sur nos deux mesures : la bonne réponse arrive plus souvent en 1re position (10/15 contre 8/15).

## Conséquences
- En séance 11, le LLM lira jusqu'à 3 × 150 = 450 mots par question. Les réponses seront un peu plus lentes sur un portable sans carte graphique.
- Un morceau long mélange parfois plusieurs sujets : la question des chiffons (`manuel_atelier.md`) est ratée avec 150 mots.
- À surveiller : refaire la mesure si le corpus ou le modèle d'embedding change. 15 questions, c'est peu : une question en plus ou en moins change le score de 0,07.
