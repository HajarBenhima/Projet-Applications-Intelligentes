# Corpus du RAG — piste 🟦 Hajar

> Choisi le 6 décembre 2026. Licences vérifiées dans le PDF lui-même ou sur le site de l'éditeur.
> Les PDF ne sont pas dans Git : `python -m src.assistant.rag.download_corpus`, puis `python -m src.assistant.rag.ingest data/rag_pdfs`.

## Documents retenus

| Document | Langue | Pages | Licence | Contenu utile pour Safety |
|---|---|---|---|---|
| **Directive 89/656/CEE** du 30 novembre 1989 — utilisation des EPI au travail (EUR-Lex) | FR | 11 | Réutilisation autorisée avec mention de la source (décision 2011/833/UE) | Obligations de l'employeur, annexe des EPI dont casques de chantier et vêtements de signalisation |
| **HSE L25** — *Personal protective equipment at work*, 4ᵉ édition 2022 | EN | 36 | Open Government Licence v3 (indiqué dans le PDF) | Choix, entretien, formation, responsabilités employeur et travailleur, haute visibilité |
| **OSHA 3151-02R 2023** — *Personal Protective Equipment* | EN | 46 | Domaine public (indiqué dans le PDF) | Évaluation des dangers, protection de la tête, classes de casques |

Résultat de l'ingestion (800 caractères par passage, chevauchement de 150) : **343 passages** — L25 171 · OSHA 122 · directive 50.

**Mentions à mettre dans le rapport et la page Assistant :**
- « Contains public sector information published by the Health and Safety Executive and licensed under the Open Government Licence. »
- « © Union européenne, https://eur-lex.europa.eu » pour la directive.
- OSHA : source citée (domaine public).

## Documents écartés ou en attente

| Document | Raison |
|---|---|
| INRS ED 993 — *Les casques de protection* (2023) | Très pertinent et en français, mais **© INRS** : reproduction soumise à autorisation. À ajouter seulement après accord écrit (demande par mail à l'INRS), avec `--with-inrs`. |
| INRS ED 6546 — *Les vêtements de protection* (2024) | Même situation (couvre la haute visibilité). |
| INRS ED 6077 — *Les EPI : règles d'utilisation* | Même situation. |
| HSE INDG174 — *PPE at work: a brief guide* | Retiré du site HSE (erreur 404) ; remplacé par L25. |

## Index et recherche

Commandes : `python -m src.assistant.rag.index data/rag_chunks.jsonl` (≈ 1 min sur CPU), puis la route `POST /api/assistant/knowledge` (`src/assistant/rag/api.py`).

Le corpus mélange **français et anglais** : le modèle d'embeddings doit être **multilingue** pour qu'une question en français retrouve un passage en anglais. Comparaison sur 13 questions en français (8 couvertes par le corpus, 5 hors corpus), similarité cosinus du meilleur passage :

| Modèle | Pire question du corpus | Meilleure question hors corpus | Marge |
|---|---|---|---|
| paraphrase-multilingual-MiniLM-L12-v2 | 0,421 | 0,406 | +0,015 |
| **paraphrase-multilingual-mpnet-base-v2** ✅ | **0,530** | **0,396** | **+0,134** |
| intfloat/multilingual-e5-small | 0,827 | 0,807 | +0,020 |
| intfloat/multilingual-e5-base | 0,823 | 0,802 | +0,021 |

- Modèle retenu : **paraphrase-multilingual-mpnet-base-v2** (variable `SAFETY_EMBEDDING_MODEL` pour en changer).
- ChromaDB persistant dans `data/chroma`, distance cosinus, métadonnées `document` et `page`.
- Recherche des 20 passages les plus proches, **reclassés par un reranker** multilingue (`cross-encoder/mmarco-mMiniLMv2-L12-H384-v1`), puis les 4 meilleurs vont au LLM (depuis le 16 déc., voir plus bas).
- **Seuil d'abstention 0,46** (milieu de la marge), appliqué à la question : si même le passage le plus proche est sous le seuil, l'assistant répond « Je n'ai pas trouvé cette information dans les documents indexés. » sans appeler le LLM.
- Le LLM peut aussi s'abstenir s'il juge que les passages ne répondent pas ; seules les sources qu'il cite [n] sont renvoyées.
- ⚠️ 13 questions, c'est peu : seuil et modèle à revalider pendant l'évaluation RAG (S3).

## Remarques

- La réponse est rédigée en français par le LLM, mais la citation renvoie au document d'origine.
- Le numéro de page cité est **la page du PDF** (à partir de 1), pas le numéro imprimé : pour la directive, la page 6 du PDF correspond à la page « L 393/23 » du Journal officiel.

## Évaluation (préliminaire, 10 décembre)

`python evaluation/eval_rag.py` sur `evaluation/rag_questions.jsonl` : 24 questions **nouvelles** (pas celles qui ont servi à fixer le seuil) — 16 dans le corpus avec leurs pages attendues, 6 hors sujet, 2 « pièges » proches du sujet mais absentes du corpus (casque de moto, loi marocaine).

| Mesure | Strict (pages fixées avant le test) | Après revue |
|---|---|---|
| hit@1 (bonne page en 1ʳᵉ position) | 0,375 | 0,500 |
| hit@4 (bonne page parmi les 4 passages) | 0,688 | **0,812** |
| Abstention à tort (questions du corpus) | 0 / 16 | 0 / 16 |
| Réponse à tort (hors sujet + pièges) | 1 / 8 | 1 / 8 |

- **Revue :** pour q07 et q14, le passage retrouvé répond aussi à la question (directive p. 3 ; HSE L25 p. 15, 16, 19) ; ces pages ont été ajoutées et c'est noté dans le fichier.
- **Vrais échecs :** q12 (associer les travailleurs au choix des EPI), q15 (annexe de la directive non retrouvée), q16 (passages sur les casquettes anti-heurt plutôt que sur les casques).
- **Piège non détecté :** « Que dit la loi marocaine sur les EPI ? » retrouve la directive européenne avec une similarité élevée (0,69). Le seuil ne peut pas filtrer ce cas : c'est au LLM de répondre que le corpus ne couvre pas le droit marocain (consigne déjà dans le prompt), à vérifier avec `--with-llm` une fois le LLM choisi.
- Le hors-sujet pur est bien rejeté (similarité max 0,41 < seuil 0,46).

**Pistes d'amélioration :** voir la section suivante.

## Amélioration du 16 décembre : reranker

Variantes comparées sur les 24 questions de `evaluation/rag_questions.jsonl` :

| Variante | hit@1 | hit@k | Abstention à tort | Réponse à tort | Temps par question (CPU) |
|---|---|---|---|---|---|
| Similarité seule, 4 passages (avant) | 0,500 | 0,812 | 0 | 1 / 8 | 0,09 s |
| Similarité seule, 6 passages | 0,500 | 0,875 | 0 | 1 / 8 | 0,09 s |
| Hybride BM25 + similarité (fusion RRF), 4 passages | 0,375 | 0,750 | 0 | 1 / 8 | — |
| Hybride BM25 + similarité, 6 passages | 0,375 | 0,812 | 0 | 1 / 8 | — |
| **20 candidats + reranker, 4 passages** ✅ | **0,750** | **0,875** | 0 | 1 / 8 | 0,7 s |

- **Hybride écarté :** BM25 compare des mots identiques ; une question en français ne retrouve rien dans les deux guides en anglais, et ajoute du bruit.
- **Reranker retenu :** la bonne page passe en 1ʳᵉ position pour 75 % des questions (contre 50 %). 4 passages suffisent (même hit que 6), donc un prompt plus court.
- Le score du reranker **ne sert pas** à l'abstention : il ne sépare pas les questions hors corpus (q07, dans le corpus : −3,09 ; « tajine » : −2,77). L'abstention reste fondée sur la similarité.
- Encore ratées : q12 (associer les travailleurs au choix des EPI) et q15 (annexe de la directive).
- Piège « loi marocaine » : le prompt précise maintenant que les documents couvrent l'UE, le Royaume-Uni et les États-Unis et qu'il faut le dire pour un autre pays. À vérifier avec `--with-llm`.
- **Démarrage :** charger les modèles prend ~20 s ; `warmup()` (dans `answer.py`) est appelé au lancement du serveur, ensuite ~0,8 s par question.
- Désactiver le reranker si besoin : `SAFETY_RAG_RERANK=0`.
- ⚠️ Variante choisie sur les mêmes 24 questions que celles qui la mesurent : le gain est à confirmer sur de nouvelles questions lors de l'évaluation finale (S3).

## LLM local et évaluation complète (22 décembre)

**LLM retenu : `qwen3.5:4b` servi en local par Ollama** (aucune clé, aucun coût, aucune donnée envoyée à l'extérieur). Comparaison sur les mêmes questions, CPU Intel i9, température 0 :

| Modèle | Temps par réponse | Observations |
|---|---|---|
| `qwen2.5:1.5b` | ~10 s | Réponses fausses (casque « obligatoire pour les motards ») |
| `qwen2.5:3b` | 15–37 s | Ne cite pas toujours [n], ignore la consigne de longueur |
| **`qwen3.5:4b`** ✅ | **~30–40 s** | Réponses courtes, citées, refuse correctement la question sur la loi marocaine |

`python evaluation/eval_rag.py --with-llm` (24 questions, résultats et réponses dans `evaluation/results/rag_eval_llm.json`) :

| Mesure | Recherche seule | Avec le LLM |
|---|---|---|
| hit@1 / hit@4 | 0,750 / 0,875 | — |
| Abstention à tort (questions du corpus) | 0 / 16 | 0 / 16 |
| Réponse citant une page attendue | — | **13 / 16 (0,81)** |
| Réponse à tort (hors sujet + pièges) | 1 / 8 | **0 / 8** |

- **Piège « loi marocaine » résolu :** la recherche l'accepte (similarité 0,69), mais le LLM répond que les documents ne couvrent pas le droit marocain. Comme il reformule la phrase d'abstention, une réponse **sans aucune citation** qui dit « pas trouvé » est traitée comme une abstention (`found = false`, sans sources, explication gardée).
- **Échecs restants :** q12 et q15 viennent de la recherche (page attendue absente des 4 passages) ; pour q15, le LLM s'abstient au lieu d'inventer. Pour q13, la réponse est correcte mais cite une autre page que celle attendue.
- **Prompt :** réponse en 2 à 5 phrases ; le pays non couvert n'est mentionné que si la question en nomme un (un exemple « Maroc » dans la consigne faisait apparaître le Maroc dans des réponses sans rapport : retiré).
- **Mode de secours extractif :** si Ollama ne répond pas (arrêté, modèle absent, délai de 120 s dépassé), la réponse donne les 2 meilleurs extraits numérotés avec document et page, en < 1 s. Le format C5 ne change pas.
- **Latence :** ~30–40 s par réponse sur CPU, ~2 s pour une abstention (le LLM n'est pas appelé). `warmup()` charge aussi le modèle au démarrage du serveur.
- ⚠️ Même réserve que plus haut : 24 questions, qui ont aussi servi à régler le prompt.
