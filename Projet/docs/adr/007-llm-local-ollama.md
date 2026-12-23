# ADR 007 : LLM local qwen3.5:4b servi par Ollama, avec un mode extractif de secours

Date : 22/12/2026 · Auteur : Benhima Hajar

## Contexte
Le RAG doit rédiger une réponse citée (CDC §3), et le Data Assistant utilisera le même LLM. Contraintes : pas de budget ni de compte API, aucune donnée envoyée à l'extérieur sans autorisation (CDC, éthique), machine de démo sans GPU.

## Options étudiées
Mêmes questions du RAG, CPU Intel i9, température 0 :

| Option | Coût | Temps / réponse | Qualité observée |
|---|---|---|---|
| API payante (OpenAI, Mistral, Gemini) | payant, clé à gérer | non mesuré | non testée : données envoyées à un tiers |
| Pas de LLM (passages renvoyés tels quels) | 0 | < 1 s | pas de synthèse ; s'écarte du CDC |
| `qwen2.5:1.5b` (Ollama) | 0 | ≈ 10 s | réponses fausses (casque « obligatoire pour les motards ») |
| `qwen2.5:3b` (Ollama) | 0 | 15–37 s | cite mal [n], ignore la consigne de longueur |
| **`qwen3.5:4b` (Ollama)** | **0** | **≈ 30–40 s** | réponses courtes et citées ; refuse la question sur la loi marocaine |

## Décision
`qwen3.5:4b` en local avec Ollama (`SAFETY_LLM=ollama`), derrière l'interface C7 `generate(prompt) -> str`. Si Ollama ne répond pas (arrêté, modèle absent, plus de 120 s), le RAG passe en **mode extractif** : les 2 meilleurs passages, avec document et page, au même format C5.

## Conséquences
- Évaluation complète (24 questions) : **13 / 16** réponses citent une page attendue, **0 / 16** abstention à tort, **0 / 8** réponse hors corpus (contre 1 / 8 sans LLM).
- Coût nul, aucune donnée ne quitte la machine ; mais ≈ 30–40 s par réponse : la page Assistant doit afficher un indicateur de chargement.
- Le modèle (3,3 Go, quantifié Q4_K_M) doit être installé (`ollama pull qwen3.5:4b`) et Ollama lancé pendant la démo ; sinon le mode extractif répond quand même.
- Une réponse sans citation qui dit « pas trouvé » est traitée comme une abstention (le LLM reformule parfois la phrase exacte).
- Changer de modèle = une variable (`SAFETY_OLLAMA_MODEL`), puis relancer `python evaluation/eval_rag.py --with-llm`.
