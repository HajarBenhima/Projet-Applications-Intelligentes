# ADR 005 : reranker cross-encoder plutôt que recherche hybride BM25

Date : 16/12/2026 · Auteur : Benhima Hajar

## Contexte
Avec la similarité seule, la bonne page n'arrivait en première position que pour la moitié des questions : le LLM reçoit alors des passages moins pertinents et cite moins bien.

## Options étudiées
24 questions (`evaluation/rag_questions.jsonl` : 16 dans le corpus, 6 hors sujet, 2 pièges) :

| Variante | hit@1 | hit@k | Abstention à tort | Réponse à tort | Temps / question (CPU) |
|---|---|---|---|---|---|
| Similarité seule, 4 passages | 0,500 | 0,812 | 0 | 1 / 8 | 0,09 s |
| Similarité seule, 6 passages | 0,500 | 0,875 | 0 | 1 / 8 | 0,09 s |
| Hybride BM25 + similarité (RRF), 4 passages | 0,375 | 0,750 | 0 | 1 / 8 | — |
| Hybride BM25 + similarité, 6 passages | 0,375 | 0,812 | 0 | 1 / 8 | — |
| **20 candidats + reranker, 4 passages** | **0,750** | **0,875** | 0 | 1 / 8 | 0,7 s |

## Décision
20 candidats par similarité, reclassés par `cross-encoder/mmarco-mMiniLMv2-L12-H384-v1` (multilingue), 4 gardés. L'hybride est écarté : BM25 compare des mots identiques, et une question en français ne retrouve rien dans les guides en anglais.

## Conséquences
- La bonne page passe en tête pour 75 % des questions (contre 50 %) ; 4 passages suffisent, donc un prompt plus court pour le LLM.
- +0,6 s par question, négligeable devant le LLM (ADR 007).
- Le score du reranker ne sert pas à l'abstention (il ne sépare pas le hors-corpus) : elle reste fondée sur la similarité (ADR 006).
- Variante choisie sur les questions qui la mesurent : gain à confirmer sur de nouvelles questions. Désactivable avec `SAFETY_RAG_RERANK=0`.
