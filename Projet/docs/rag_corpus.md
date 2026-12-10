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
- Recherche des 4 meilleurs passages ; **seuil d'abstention 0,46** (milieu de la marge). Sous ce seuil, l'assistant répond « Je n'ai pas trouvé cette information dans les documents indexés. » sans appeler le LLM.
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

**Pistes d'amélioration (S3) :** passer de 4 à 6 passages (essai : hit@6 = 0,875 contre hit@4 = 0,812, au prix d'un prompt plus long), recherche hybride mots-clés + embeddings pour les termes précis (« annexe », « classe E »), et compléter le corpus en français si l'INRS donne son accord.
