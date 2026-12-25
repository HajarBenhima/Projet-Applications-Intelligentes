# Décisions d'architecture (ADR)

Une décision importante = un fichier : contexte, options étudiées **avec leurs chiffres**, décision, conséquences. Un ADR n'est pas réécrit : si une décision change, on en ajoute un nouveau qui remplace l'ancien.

**Numérotation par piste**, pour éviter les conflits :

| Numéros | Piste |
|---|---|
| 001 – 009 | 🟦 Hajar : données, modèle YOLO, évaluation, RAG, LLM |
| 010 – 019 | 🟩 Manal : pipeline vision, tracking, conformité, temps réel |
| 020 – 029 | 🟪 Firdaous : application, base de données, Data Assistant |

Modèle : `000-modele.md`.

| N° | Décision | Piste | Date |
|---|---|---|---|
| [001](001-dataset-construction-ppe.md) | Construction-PPE, ramené à 3 classes | Hajar | 06/12/2026 |
| [002](002-baseline-deux-modeles.md) | Baseline : SafetyVision (EPI) + YOLO11n COCO (personnes) | Hajar | 10/12/2026 |
| [003](003-yolo11n-v0-modele-final.md) | YOLO11n v0 fine-tuné, déclaré modèle final | Hajar | 22/12/2026 |
| [004](004-embeddings-multilingues.md) | Embeddings multilingues mpnet pour le RAG | Hajar | 10/12/2026 |
| [005](005-reranker-cross-encoder.md) | Reranker cross-encoder plutôt que recherche hybride | Hajar | 16/12/2026 |
| [006](006-seuil-abstention-rag.md) | Seuil d'abstention du RAG à 0,46 | Hajar | 10/12/2026 |
| [007](007-llm-local-ollama.md) | LLM local qwen3.5:4b (Ollama) + mode extractif de secours | Hajar | 22/12/2026 |
| [008](008-jeu-de-test-public-sh17.md) | Jeu de test indépendant tiré de SH17 | Hajar | 22/12/2026 |
| [009](009-modele-retenu-apres-sh17.md) | v0 reste le modèle C1 après l'évaluation sur SH17 (v1 non retenu) | Hajar | 24/12/2026 |
| [020](020-backend-unique-appels-directs.md) | Backend FastAPI unique, appels Python directs entre vision et métier | Firdaous | 23/12/2026 |
| [022](022-auth-cookie-httponly.md) | Authentification : JWT dans un cookie httpOnly, compte relu en base | Firdaous | 23/12/2026 |
| [023](023-validation-des-alertes.md) | Validation des alertes : confirmer, rejeter avec motif, corriger l'EPI ; historique en ajout seul | Firdaous | 24/12/2026 |
| [024](024-data-assistant-regles-et-llm.md) | Data Assistant : règles d'abord, LLM en secours sur une liste fermée, phrase contrôlée | Firdaous | 25/12/2026 |
| [025](025-conservation-des-images.md) | Images justificatives : 1 an, conservation pour incident, accès protégé | Firdaous | 24/12/2026 |
| [026](026-definition-des-statistiques.md) | Statistiques partagées par le dashboard et le Data Assistant ; taux par EPI, journées au fuseau local | Firdaous | 25/12/2026 |
