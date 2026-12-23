# Sections prêtes à intégrer — piste 🟦 Hajar

> Ce fichier regroupe les parties de la piste Hajar destinées à deux documents communs : le **README** (installation et lancement, tenu par Firdaous) et le **rapport final** (rubriques coût et risques). Copier chaque section à sa place.

---

## A. README : sections de la piste Hajar

> À placer dans l'ordre demandé : installer → générer les données → entraîner → lancer → tester. Toutes les commandes se lancent depuis `Projet/`, avec l'environnement Python 3.12 activé.

### Installer (compléments pour le modèle et l'assistant)

```bash
python3.12 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
```

- **Mac Intel / CPU :** les versions sont figées dans `requirements.txt` (`torch==2.2.2`, `numpy<2`, `pymupdf<1.26`, `transformers==4.46.3`) ; Python 3.13+ n'est pas supporté par cette pile.
- **LLM local** (assistant documentaire et Data Assistant) : installer [Ollama](https://ollama.com), puis :
  ```bash
  ollama pull qwen3.5:4b        # ≈ 3,3 Go, une seule fois
  ```
  Dans `.env` : `SAFETY_LLM=ollama` (déjà dans `.env.example`). Sans Ollama, l'assistant fonctionne en mode extractif (extraits cités, sans reformulation).

### Générer les données et l'index documentaire

```bash
python -m training.reproduce --steps data,rag
```

- `data` : télécharge Construction-PPE (CC BY 4.0), l'audite, garde 3 classes (`person`, `helmet`, `vest`) et crée le split 680 / 120 / 200 dans `data/processed/safety-ppe/`.
- `rag` : télécharge les 3 PDF du corpus (directive 89/656/CEE, HSE L25, OSHA 3151), extrait 343 passages, construit l'index ChromaDB dans `data/chroma/` et lance l'évaluation RAG.
- Jeu de test indépendant (images SH17, hors Git) : `python evaluation/prepare_sh17_test.py --download`.

### Entraîner le modèle (facultatif)

Le modèle final est **déjà dans le dépôt** : `models/ppe_best.pt` (5,5 Mo). Pour le réentraîner :

- **Recommandé :** Colab, GPU T4 (≈ 21 min pour 60 époques) — ouvrir `notebooks/finetune_yolo_colab.ipynb` et suivre les cellules ; copier le `best.pt` obtenu dans `models/ppe_best.pt`.
- **Local (lent sur CPU) :** `python -m training.reproduce --steps train --epochs 60 --device cpu`.

### Lancer

L'assistant documentaire est servi par l'API principale (`POST /api/assistant/knowledge`) ; au démarrage, l'index, les modèles et le LLM sont préchargés (≈ 20 s). Vérifier qu'Ollama tourne (`ollama ps`) avant la démo.

### Tester et évaluer

```bash
pytest tests/test_hajar_*.py tests/test_rag_answer.py              # tests de la piste (sans réseau ni LLM)
python evaluation/eval_detection.py finetuned --split test          # mAP par classe → evaluation/results/
python evaluation/eval_rag.py --with-llm                            # RAG avec le LLM (≈ 15 min sur CPU)
python evaluation/run_pipeline.py evaluation/test_set/annotations_sh17.csv --approach improved --zone chantier
python evaluation/eval_compliance.py evaluation/test_set/annotations_sh17.csv \
    --pred baseline=evaluation/results/predictions_baseline_chantier.json \
    --pred improved=evaluation/results/predictions_improved_chantier.json
```

---

## B. Rapport final : coût (piste Hajar)

| Poste | Mesure | Coût financier |
|---|---|---|
| Entraînement du modèle (v0) | 60 époques en **21 min** sur GPU T4 (Colab gratuit) | 0 € |
| Inférence détection | **121 ms / image** sur CPU Intel i9 (≈ 8 images/s), contre 409 ms pour la baseline à deux modèles | 0 € (matériel existant) |
| Taille du modèle | 2,6 M de paramètres, **5,5 Mo** | — |
| Index du RAG | 343 passages, 6 Mo, construit en ≈ 1 min sur CPU | 0 € |
| Recherche RAG (embeddings + reranker) | ≈ 0,8 s / question sur CPU, après préchargement (≈ 20 s au démarrage) | 0 € |
| **Appels au LLM** | LLM **local** (`qwen3.5:4b`, 4,2 Md de paramètres, quantifié 4 bits, 3,3 Go) : **0 appel à une API externe** ; ≈ 30–40 s par réponse sur CPU, < 2 s en cas d'abstention (le LLM n'est pas appelé) | 0 € |
| Évaluation RAG complète (24 questions avec LLM) | ≈ 15 min sur CPU | 0 € |

**Lecture :** la piste ne coûte rien en argent ni en données envoyées à l'extérieur. Le coût réel est la **latence** de l'assistant documentaire (30–40 s par réponse sur un CPU sans GPU). Avec un GPU, ou une API externe, la réponse passerait à quelques secondes, au prix d'un coût par appel et de l'envoi des questions à un tiers (ADR 007).

## C. Rapport final : risques (piste Hajar)

| Risque | Probabilité / impact | Mesure en place | Ce qui reste |
|---|---|---|---|
| Le modèle généralise mal hors chantier (usine, entrepôt, nuit) | Élevée / élevé | Test indépendant SH17 (autre domaine) ; état « incertain » quand la zone du corps n'est pas visible | Mesurer le Recall des non-conformités sur SH17 ; ajouter des données d'intérieur si besoin |
| Faux EPI pris pour de vrais (casque de moto, bob, gilet de sauvetage, tenue sombre à bandes) | Moyenne / élevé (non-conformité manquée) | Cas inclus et notés dans le jeu de test ; seuil de zone 0,40 qui favorise la précision des casques | Analyser ces cas après l'évaluation |
| Le RAG invente ou cite mal | Faible / élevé | Seuil d'abstention, reranker, consigne de citation, abstention si le LLM dit « pas trouvé » ; 0 / 8 réponse hors corpus mesurée | 3 / 16 réponses ne citent pas la page attendue |
| Question sur une réglementation non couverte (Maroc) | Moyenne / moyen | Consigne au LLM : signaler les pays non couverts ; testé sur « loi marocaine » | Corpus limité à l'UE, au Royaume-Uni et aux États-Unis |
| LLM indisponible pendant la démo | Moyenne / moyen | Mode extractif automatique (< 1 s) | Lancer Ollama avant la démo |
| Annotations du test biaisées | Moyenne / élevé | Relecture humaine de chaque situation, règles écrites (§4 et §9 du protocole), contrôle croisé à l'aveugle | Accord à mesurer (`evaluation/cross_check.py`) |
| Licences | Faible / moyen | CC BY 4.0 (Construction-PPE), CC BY-NC-SA 4.0 (SH17, usage académique), OGL v3 (HSE), domaine public (OSHA), EUR-Lex ; AGPL-3.0 (Ultralytics, SafetyVision) | Citer toutes les sources en annexe (`evaluation/test_set/sources_sh17.csv`) |
