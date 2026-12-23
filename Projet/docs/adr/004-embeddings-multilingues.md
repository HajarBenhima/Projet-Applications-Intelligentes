# ADR 004 : embeddings multilingues paraphrase-multilingual-mpnet-base-v2 pour le RAG

Date : 10/12/2026 · Auteur : Benhima Hajar

## Contexte
Le corpus mélange un PDF en français (directive 89/656/CEE) et deux en anglais (HSE L25, OSHA 3151), et les questions sont posées en français. Le modèle d'embeddings doit relier une question française à un passage anglais, et séparer les questions couvertes par le corpus de celles qui ne le sont pas.

## Options étudiées
13 questions en français (8 dans le corpus, 5 hors corpus), similarité cosinus du meilleur passage :

| Modèle | Pire question du corpus | Meilleure question hors corpus | Marge |
|---|---|---|---|
| paraphrase-multilingual-MiniLM-L12-v2 | 0,421 | 0,406 | +0,015 |
| **paraphrase-multilingual-mpnet-base-v2** | **0,530** | **0,396** | **+0,134** |
| intfloat/multilingual-e5-small | 0,827 | 0,807 | +0,020 |
| intfloat/multilingual-e5-base | 0,823 | 0,802 | +0,021 |

## Décision
`paraphrase-multilingual-mpnet-base-v2` (Sentence Transformers), index ChromaDB persistant, distance cosinus. C'est le seul modèle qui laisse une vraie marge entre questions couvertes et hors corpus, ce qui permet un seuil d'abstention (ADR 006).

## Conséquences
- Modèle d'environ 1 Go, chargé une fois au démarrage (`warmup()`).
- Index : 343 passages, 6 Mo dans `data/chroma`, reconstruit en ≈ 1 min sur CPU.
- Modifiable par la variable `SAFETY_EMBEDDING_MODEL`, mais tout changement impose de recalibrer le seuil (ADR 006).
