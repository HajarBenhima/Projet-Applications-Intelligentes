# 📋 Plan de tâches — Safety (Applications Intelligentes)

> **Projet :** détection et surveillance intelligente des EPI — trinôme **Benhima Hajar** + **Ouafri Manal** + **Moufti Firdaous**
> **Durée :** ⏱️ du **lundi 7 au samedi 26 décembre 2026**. ⚠️ **Rendu avancé au samedi 26 décembre** (annoncé par le professeur le 23 déc.) : le planning de fin est resserré ci-dessous. Réserver les jours de fêtes de chacune dès le premier checkpoint.
> **Référence :** ce plan applique le cahier des charges (`docs/CDC-Safety.md`). En cas de doute, **le CDC fait foi**.
> **Principe clé :** **les trois commencent le lundi 7 décembre, sans attendre personne.** Chaque piste démarre sur une brique qui ne dépend que d'elle-même, et remplace tout ce qui vient des autres par un **substitut** (modèle public, fichier fictif, faux LLM) jusqu'à la livraison réelle. Le seul moment où l'on travaille vraiment ensemble est **l'intégration, les 24 et 25 décembre**.
> **Priorité absolue :** le MVP du CDC. Les extensions ne seront faites que s'il reste réellement du temps.

---

## 🧭 Vue d'ensemble de la répartition

| | 🟦 **Hajar — Données, modèle YOLO & RAG** | 🟩 **Manal — Pipeline vision & temps réel** | 🟪 **Firdaous — Application, métier & Data Assistant** |
|---|---|---|---|
| **Préparer** | Audit des datasets, harmonisation des classes, split train/val/test, choix du modèle de baseline | Environnement vision, vidéos de test, détection des personnes | PostgreSQL, squelette FastAPI, squelette React, fichiers fictifs |
| **IA** | Fine-tuning YOLO (Person, Helmet, Safety Vest) · RAG (extraction, chunking, embeddings, ChromaDB, réponses citées) | ByteTrack · association EPI/personne · Compliance Checking · analyse temporelle · alertes | Data Assistant (LLM + requêtes prédéfinies en lecture seule) |
| **Évaluer** | mAP par classe · baseline vs modèle amélioré · Recall/précision des non-conformités · évaluation RAG | FPS · latence des alertes · fausses alertes/heure · stabilité du tracking | Questions test du Data Assistant · tests des API métier |
| **Montrer** | Résultats d'évaluation, assistant documentaire | Analyse image/vidéo, **vue webcam en direct** (WebSocket + affichage) | Dashboard HSE, alertes et validation, zones, page assistant |
| **🤝 Ensemble** | Annotation du jeu de test (un tiers chacune) · intégration · rapport commun · démo | | |

### ⚖️ Pourquoi c'est équitable

| Critère | 🟦 Hajar | 🟩 Manal | 🟪 Firdaous |
|---|---|---|---|
| Brique d'IA à défendre | YOLO fine-tuné + RAG | Tracking + règles de conformité temps réel | LLM sur données structurées |
| Partie visible à la démo | Assistant documentaire, chiffres d'évaluation | Analyse image/vidéo, webcam en direct | Dashboard, validation des alertes, Data Assistant |
| Développement web | Endpoint RAG | Endpoints d'analyse, WebSocket, composant webcam | API métier, pages React |
| Annotation du jeu de test | 1/3 | 1/3 | 1/3 |
| Chapitres du rapport | 4 | 4 | 4 |

Hajar n'a presque pas d'interface à coder : le RAG compense. Firdaous a le plus d'interface : elle n'a ni entraînement de modèle ni pipeline vidéo. Manal porte tout le temps réel, interface webcam comprise, pour que Firdaous ne dépende pas du WebSocket.

> 💡 Les pistes sont une **proposition** : on peut échanger les couleurs entre nous le lundi 7, mais pas mélanger les zones de code une fois la piste choisie.

---

## 🚀 Jour 1 (lundi 7 décembre) — chacune démarre seule

| | Première tâche | Pourquoi elle ne dépend de personne |
|---|---|---|
| 🟦 **Hajar** | Télécharger et auditer Construction-PPE ; chercher le **modèle EPI public** de la baseline | Ne demande que les sources publiques |
| 🟩 **Manal** | Installer Ultralytics + OpenCV, détecter et suivre les **personnes** avec un YOLO COCO standard sur une vidéo | Les personnes sont déjà dans COCO : pas besoin du modèle EPI pour démarrer le tracking |
| 🟪 **Firdaous** | Lancer PostgreSQL (Docker), créer le squelette FastAPI et le squelette React | Aucune donnée ni modèle nécessaire |
| 🤝 **Toutes** | Écrire **le brouillon de son propre contrat** (voir plus bas) dans `docs/contracts.md` | Chacune décrit ce qu'elle fournit ; les autres s'y adaptent avec des fichiers fictifs |

---

## 🔗 Comment on évite d'attendre

| Ce dont j'ai besoin | Fourni par | En attendant, j'utilise | Remplacé le |
|---|---|---|---|
| Modèle EPI fine-tuné (C1) | Hajar | 🟩 Manal : YOLO COCO pour les personnes, puis le **modèle EPI public** choisi par Hajar dès qu'il est noté dans `docs/contracts.md` (S1) | Mi-S2 (v0), mi-S3 (final) |
| Résultats et alertes (C2) | Manal | 🟪 Firdaous : `data/mock/results_mock.json` et `data/mock/alerts_mock.json`, qu'elle écrit elle-même à partir du brouillon C2 | Fin S2 |
| Règles de zone (C3) | Firdaous | 🟩 Manal : un fichier local `config/zones_dev.yaml` au même format | Intégration |
| Réponse du RAG (C5) | Hajar | 🟪 Firdaous : une réponse fictive au format C5 pour construire l'onglet de la page assistant | Fin S2 |
| LLM définitif | Ensemble | 🟦 Hajar et 🟪 Firdaous : un **faux LLM** (`FakeLLM` qui renvoie un texte modèle) derrière la même interface `generate(prompt)` | Checkpoint du mercredi 9 |
| Squelette FastAPI | Firdaous | 🟦 Hajar et 🟩 Manal : leurs modules en Python pur avec un petit script de test ; elles ajoutent leurs routes ensuite | Mardi 8 |
| Squelette React | Firdaous | 🟩 Manal : une page de test autonome `tools/live_test.html` pour le WebSocket | S3 (passage dans React) |
| Prédictions du pipeline pour l'évaluation | Manal | 🟦 Hajar : écrit le script d'évaluation sur des prédictions fictives au format C2, puis lance elle-même le pipeline (déjà sur `main`) | S3 |
| Jeu de test annoté | Ensemble | Chacune **filme et annote sa propre part** (photos et vidéos de l'équipe, avec accord), sans attendre le split du dataset | Avant le 21 déc |

---

## 🎯 Vision du MVP

### Ce que fait Safety
- ✅ Analyse des **images**, des **vidéos** et un **flux webcam** activé explicitement
- ✅ Détecte les personnes, les **casques** et les **gilets** (YOLO fine-tuné)
- ✅ Suit chaque personne avec un **identifiant temporaire** (ByteTrack) et lui associe ses EPI
- ✅ Classe chaque personne **conforme / non conforme / incertaine** selon la zone choisie
- ✅ Génère une **alerte « en attente »** (non-conformité persistante en vidéo, clairement visible sur image) avec image justificative
- ✅ Permet au responsable HSE de **confirmer, rejeter ou corriger** une alerte
- ✅ Affiche un **dashboard** filtrable (date, zone, type d'EPI)
- ✅ Répond aux questions sur les **résultats** (Data Assistant) et sur **quelques PDF de sécurité** avec citations (RAG)

### Ce que Safety ne fait PAS
- ❌ Reconnaissance faciale, identification des travailleurs, réidentification
- ❌ Détection de situations dangereuses, proximité piéton–chariot, suivi inter-caméras
- ❌ Sanction automatique : la décision finale reste au responsable HSE
- ❌ Le LLM ne voit aucune image et ne décide jamais de la conformité

### Extensions conditionnelles (hors MVP, décision commune)
- 🔸 EPI supplémentaires (gants, lunettes, chaussures, masques) — seulement si des données fiables existent
- 🔸 Enregistrement complet des sessions webcam
- 🔸 Bilan automatique d'inspection rédigé par le LLM

---

## 🚨 Parcours de démonstration — la priorité produit

```
Datasets EPI ──► Audit & split ──► Fine-tuning YOLO ──► models/ppe_best.pt ─────────┐
   (Hajar)          (Hajar)            (Hajar)                (C1)                    │
                                                                                      ▼
Image / vidéo / webcam ──► Détection ──► ByteTrack ──► Association ──► Conformité ──► Analyse temporelle ──► Alertes
                            (Manal)       (Manal)        (Manal)        (Manal)          (Manal)             (C2)
                                                                                                              │
                                                                         Règles de zone (C3) ◄── Firdaous     ▼
PDF sécurité ──► RAG cité (Hajar, C5) ──►  FastAPI (métier : Firdaous) ──► PostgreSQL ──► React : dashboard ·
                                            Data Assistant (Firdaous)                      alertes · zones · assistant
                                                                                           + vue webcam (Manal, C4)
```

Le jour de la démo, l'utilisateur doit pouvoir : choisir une zone → analyser une image puis une vidéo → lancer la webcam et voir les personnes suivies avec leur état → recevoir une alerte → la confirmer ou la rejeter → voir le dashboard se mettre à jour → poser une question au Data Assistant puis au RAG et obtenir une réponse sourcée.

---

## 🔌 Contrats d'interface

> **Chaque fournisseuse écrit le brouillon de son contrat le lundi 7** dans `docs/contracts.md`. Les autres commencent tout de suite avec des fichiers fictifs à ce format. Les contrats sont **validés au checkpoint du mercredi 9** ; toute modification ensuite se décide à trois.

| # | Contrat | Fourni par | Utilisé par | Brouillon | Livraison réelle |
|---|---|---|---|---|---|
| **C1** | **Modèle de détection** : `models/ppe_best.pt` + noms de classes + sortie par frame (`class`, `bbox [x1,y1,x2,y2]`, `conf`) | Hajar | Manal | Lun 7 | v0 mi-S2 · final mi-S3 |
| **C2** | **Résultats d'analyse et événements d'alerte** (JSON) | Manal | Firdaous | Lun 7 | v0 fin S2 |
| **C3** | **Règles de zone** : `zone_id`, `name`, `required_ppe`, `conf_threshold`, `persistence_s`, `cooldown_s` | Firdaous | Manal | Lun 7 | API zones fin S1 |
| **C4** | **Messages WebSocket webcam** (boîtes, états, alertes en direct) | Manal | Manal (composant webcam) | Lun 7 | S3 |
| **C5** | **API RAG** : `POST /api/assistant/knowledge` `{question}` → `{answer, sources: [{document, page}]}` | Hajar | Firdaous | Lun 7 | v1 fin S2 |
| **C6** | **Schéma PostgreSQL** (zones, sessions, résultats, alertes, validations, comptes) — `docs/database.md` | Firdaous | Toutes | Mar 8 | Migrations fin S1 |
| **C7** | **Interface LLM** : `generate(prompt) -> str`, avec un `FakeLLM` pour le développement | Hajar | Firdaous | Lun 7 | LLM réel après le 9 |

**C2 — champs proposés :**

| Objet | Champs |
|---|---|
| Résultat par personne | `session_id`, `frame_idx` ou `timestamp`, `track_id`, `bbox`, `state` (`compliant` / `non_compliant` / `uncertain`), `ppe_detected`, `ppe_missing`, `reason` |
| Événement d'alerte | `session_id`, `zone_id`, `track_id`, `ppe`, `confidence`, `timestamp`, `evidence_path`, `status = "pending"` |
| Résumé de session | `session_id`, `source_type` (`image` / `video` / `webcam`), `n_persons` (estimation), `n_compliant`, `n_non_compliant`, `n_uncertain` |

---

## 📌 Légende des statuts

| Symbole | Signification |
|---|---|
| ⏳ | À faire |
| 🔄 | En cours |
| ✅ | Terminé |
| ⛔ | Bloqué (noter pourquoi) |
| 🔸 | Conditionnel / extension |

**À chaque tâche terminée :** passer le statut à ✅ et noter la branche ou le commit.

---

## Règles d'or

1. **Toujours travailler sur une branche** — jamais directement sur `main`
   - Convention : `feature/<piste>-<courte-description>` (ex. `feature/model-finetune`, `feature/vision-tracking`, `feature/app-dashboard`)
2. **`git pull origin main`** au début de chaque session
3. **Chacune reste dans sa zone** (chemins relatifs à `Projet/`) :
   - 🟦 Hajar : `training/`, `notebooks/`, `evaluation/`, `src/assistant/rag/`, `src/assistant/llm.py`
   - 🟩 Manal : `src/vision/`, `config/zones_dev.yaml`, `src/api/routes/analysis.py`, `src/api/routes/live.py`, `web/src/components/live/`, `tools/`
   - 🟪 Firdaous : `src/business/`, `src/assistant/data_assistant/`, `src/api/routes/` (hors analyse et live), `web/` (hors `components/live/`), `data/mock/`
4. **Ne jamais modifier le module d'une autre** — ouvrir une issue ou en parler au checkpoint
5. **Ne jamais rester bloquée** : s'il manque quelque chose, on crée un substitut au format du contrat et on continue (voir « Comment on évite d'attendre »)
6. **Un commit = une idée claire**, message court et descriptif
7. **Pull Request relue par au moins une autre membre** avant fusion dans `main` (relire pour comprendre, pas pour réécrire)
8. **Ne jamais commit** : clés API, `.env`, poids lourds non suivis par Git LFS, datasets bruts, vidéos de personnes, environnements virtuels
9. **Documenter chaque choix** (seuils, split, hyperparamètres, prompt) dans un fichier `docs/` ou le notebook concerné
10. **Respecter la confidentialité** : vidéos de test uniquement avec l'accord des personnes filmées, aucune image envoyée au LLM

---

## 📅 Planning (7 → 26 décembre)

| Semaine | 🟦 Hajar | 🟩 Manal | 🟪 Firdaous | 🤝 Ensemble |
|---|---|---|---|---|
| **S1** · 7–13 déc | Audit des datasets · modèle de baseline · split · `data.yaml` · fine-tuning v0 lancé · PDF du RAG · extraction + chunking | Détection et tracking des personnes (COCO + ByteTrack) · association EPI/personne · conformité sur `zones_dev.yaml` · vidéos de test | PostgreSQL + migrations · squelettes FastAPI et React · fichiers fictifs · comptes et rôles · zones (C3) | Brouillons des contrats (lun 7) · validation + choix du LLM (mer 9) · chacune filme sa part du jeu de test |
| **S2** · 14–20 déc | **C1 v0** · baseline évaluée (mAP) · embeddings + ChromaDB + réponses citées · **C5** | Analyse temporelle · règle des images fixes · alertes + images justificatives · endpoints image/vidéo (**C2 v0**) · serveur WebSocket | Sessions · enregistrement des alertes · validation + historique · statistiques · pages Analyse et Alertes · requêtes du Data Assistant | Chacune annote sa part du jeu de test |
| **S3** · 21–23 déc | Fine-tuning final (**C1**) · évaluation RAG · **baseline vs amélioré** (23) · slides | Composant webcam React · FPS, latence, fausses alertes/heure · ADR 010+ · doc de ses routes | Dashboard + filtres · Data Assistant avec le LLM · page Assistant · routes zones dans `main.py` · README · ADR 020+ | Contrôle croisé du jeu de test ✅ (23) |
| **Jeu 24** | Intégration · résultats dans le rapport | Intégration : API zones + modèle final | Intégration : vrais résultats C2/C5 dans les pages | **Intégration** : parcours de démo de bout en bout, bugs |
| **Ven 25** | Rapport final assemblé · slides | Tests · slides | README testé sur une machine propre · slides | Répétition de la démo · plan B (vidéo enregistrée) |
| **Sam 26** | | | | **Rendu** |

---

## Phase 0 — Setup (lundi 7 – mardi 8 déc)

> Chacune prépare **sa propre zone** : personne n'attend une arborescence commune.

| Tâche | Qui | Statut | Branche |
|---|---|---|---|
| Ajouter le CDC dans `Projet/docs/` | Hajar | ✅ `docs/CDC-Safety.md` | `main` (`eff372f`) |
| Ajouter ce `TASKS.md` au dépôt | Hajar | ✅ | `main` |
| Vérifier l'accès à Google Colab (GPU) et l'espace de stockage des poids · créer `training/` | Hajar | ✅ Colab T4 OK, poids sur Google Drive (`Safety/`) | `main` (`c9696e3`) |
| Environnement vision (Ultralytics, OpenCV) · créer `src/vision/` | Manal | ✅ | `main` (`fe76216`) |
| `.gitignore` (poids, datasets, vidéos, `.env`) · PostgreSQL en Docker · squelette FastAPI (`/health`) · squelette React | Firdaous | ✅ `docker-compose.yml`, `/health` (vision, RAG, base), squelette React + proxy Vite | `main` (`feature/setup-app`) |
| Chacune ajoute **ses propres dépendances** dans `requirements.txt` (une ligne de commentaire par piste) | Toutes | ✅ Hajar · Manal · Firdaous (section « application, métier et base de données ») | `main` (`c9696e3`, `fe76216`) |
| Écrire le brouillon de son contrat dans `docs/contracts.md` (C1, C5, C7 : Hajar · C2, C4 : Manal · C3, C6 : Firdaous) | Toutes | ✅ Hajar C1, C5, C7 · Manal C2, C4 · Firdaous C3, C6 | `main` (`5f903cd`, `169fccd`) |

---

## Phase 1 — Démarrage des trois pistes (S1 · 7–13 déc)

### 🟦 Hajar — Données & modèle

| Tâche | Statut | Branche |
|---|---|---|
| Télécharger et auditer **Construction-PPE** (classes, nombre d'images, licence réelle) | ✅ `docs/data_decision.md` | `main` (`f5de866`) |
| Auditer rapidement **SH17**, **Kaggle PPE Unified V1** et 1–2 jeux **Hugging Face** ; décider seule de la source retenue et la justifier dans `docs/data_decision.md` | ✅ v0 sur Construction-PPE seul, SH17 en renfort si besoin | `main` (`d6d5882`) |
| Choisir le **modèle EPI public** de la baseline (détecte déjà Helmet et Safety Vest), vérifier ses données d'entraînement et le noter dans `docs/contracts.md` | ✅ SafetyVision v2 + YOLO11n (personnes), à valider le 9 | `main` (`a548dbb`) |
| Harmoniser les classes, split train/val/test (par séquence si possible) + doublons, `data.yaml` | ✅ `training/prepare_dataset.py` (680/120/200) | `main` (`f5de866`) |
| Lancer le fine-tuning v0 sur Colab (petit modèle YOLO, hyperparamètres notés) | ✅ YOLO11n, 60 époques, Colab T4 (16 déc.) — hyperparamètres dans `docs/model_runs.md` | `main` (`a548dbb`, `459edd9`) |
| Sélectionner les **3 à 5 PDF** de sécurité (sources publiques, licences vérifiées) | ✅ 3 PDF, `docs/rag_corpus.md` (INRS en attente d'accord) | `main` (`a2a4593`) |
| RAG : extraction PyMuPDF (page conservée) + chunking | ✅ 343 passages | `main` (`c29658c`) |
| Interface LLM `generate(prompt)` + `FakeLLM` (C7) | ✅ `src/assistant/llm.py` | `main` (`c29658c`) |

### 🟩 Manal — Pipeline vision

| Tâche | Statut | Branche |
|---|---|---|
| Détection des **personnes** avec un YOLO COCO standard sur image, vidéo et webcam | ✅ YOLO11n, démo webcam OK (`tools/track_demo.py`) | `feature/vision-detection` (`b8fc0ef`) |
| Intégrer **ByteTrack** (identifiants temporaires, aucune réidentification) | ✅ renumérotation Person 1, 2… | `feature/vision-detection` (`3291973`) |
| **Association EPI/personne** : chevauchement + position attendue (tête / torse), cas ambigus → incertain ; tests sur boîtes synthétiques | ✅ tests synthétiques + 20 images Construction-PPE (`tools/check_images.py`) | `feature/vision-compliance`, `feature/vision-check-images` |
| **Compliance Checking** (conforme / non conforme / incertain) à partir de `config/zones_dev.yaml` | ✅ 2 zones vérifiées sur images réelles, seuils dans `docs/vision.md` | `feature/vision-compliance`, `feature/vision-check-images` |
| Brancher le modèle EPI public dès qu'Hajar l'a noté, sortie au format C1 | ✅ SafetyVision v2 + OpenVINO, 20 img/s sur webcam (CPU) | `feature/vision-inference` |
| Tourner 3–4 **vidéos de test** courtes (avec accord écrit des personnes filmées) | ✅ remplacé, faute d'EPI à disposition, par : 10 vidéos Pexels où tous sont équipés (fausses alertes, `tools/false_alerts.py`) · session webcam de 5 min dans l'application · test de robustesse webcam en 9 conditions (`tools/robustness_webcam.py`) · aucune vidéo de personne versionnée (`docs/vision.md` § 4 septies) | — |

### 🟪 Firdaous — Application & métier

| Tâche | Statut | Branche |
|---|---|---|
| **Schéma PostgreSQL** (C6) dans `docs/database.md` + modèles SQLAlchemy + migrations | ✅ 6 tables, 3 migrations Alembic, historique des validations en ajout seul (ADR 021) | `main` (`feature/business-db`) |
| Fichiers fictifs `data/mock/results_mock.json` et `alerts_mock.json` au format C2, réponse fictive au format C5 | ✅ remplacés : les tests d'enregistrement utilisent la vraie `VisionSession` de Manal (`tests/test_business_recording.py`) | — |
| Comptes et rôles (**responsable HSE**, **administrateur**) + authentification | ✅ JWT dans un cookie httpOnly, compte relu en base, gestion des comptes par l'admin (ADR 022, `docs/auth.md`) | `main` (`feature/business-auth`) |
| CRUD des **zones** (C3) + page React d'administration des zones | ✅ `/api/zones` + `get_zone` pour la vision ; page Zones | `main` (`feature/business-zones`), `feature/app-frontend` |
| Mise en page React (navigation, connexion, pages vides) | ✅ connexion, menu selon le rôle, thème clair | `feature/app-frontend` |

### 🤝 Ensemble

| Tâche | Statut |
|---|---|
| Checkpoint du mercredi 9 : valider les contrats C1 à C7 | ⏳ |
| Choisir le **LLM** (API ou local) et le modèle d'embeddings — même LLM pour les deux assistants | ✅ `qwen3.5:4b` en local avec Ollama, sans clé (C7, ADR 007) — le même pour les deux assistants : le Data Assistant de Firdaous appelle `get_llm()` de C7 (25 déc.) ; embeddings `paraphrase-multilingual-mpnet-base-v2` |
| Définir le protocole d'annotation du jeu de test (état de référence par **situation individuelle**) | ✅ `docs/annotation_protocol.md` — appliqué à la relecture des 70 situations et au contrôle croisé (23 déc.) ; règle du gilet haute visibilité ajoutée au §4 |
| Chacune filme ou photographie **sa part** du jeu de test (avec accord) — objectif total 100 situations dont 40 non conformes | ✅ remplacé par un dataset public (protocole §9, ADR 008) : **70 situations** tirées de SH17 par Hajar, dont 48 non conformes en zone chantier · objectif réduit (pas de vidéos, faute de temps) et noté comme limite dans le rapport |
| Présenter le protocole à l'encadrant | ⏳ |

**Livrable :** dataset choisi · modèle de baseline noté · tracking + association + conformité sur personnes · BDD, comptes et zones · contrats validés.

---

## Phase 2 — Briques complètes (S2 · 14–20 déc)

### 🟦 Hajar — Modèle & RAG

| Tâche | Statut | Branche |
|---|---|---|
| **Livrer C1 v0** : `models/ppe_best.pt` + mAP@50 de validation | ✅ test : mAP@50 0,901 (baseline 0,836) · rappel casque 0,813 (0,646) · `models/ppe_best.pt` dans Git | `main` (`459edd9`) |
| Évaluer la **baseline** (modèle public sans fine-tuning) : mAP@50 / mAP@50-95 par classe | ✅ test : mAP@50 0,836 · mAP@50-95 0,513 (casque 0,682), `docs/model_runs.md` | `main` (`9917a78`) |
| Embeddings Sentence Transformers + index **ChromaDB** | ✅ mpnet multilingue, 343 passages | `main` (`3afbf61`) |
| Génération avec citation document + page, abstention si aucun passage pertinent | ✅ LLM local (Ollama, `qwen3.5:4b`) + mode extractif de secours si le LLM ne répond pas | `main` (`418261b`) |
| **Livrer C5** : endpoint `/api/assistant/knowledge` | ✅ route + reranker + `warmup()`, incluse dans `main.py` par Firdaous | `main` (`418261b`, `4d5c696`, `33aecbd`) |

### 🟩 Manal — Alertes & analyse

| Tâche | Statut | Branche |
|---|---|---|
| **Analyse temporelle** : fenêtre de frames, persistance, une alerte par personne et par EPI, délai avant nouvelle alerte | ✅ webcam : 2 alertes à 2,2 s, aucune répétition après sortie du champ · mémoire du tracker en secondes + recollage de pistes | `feature/vision-temporal` |
| Règle des **images fixes** (alerte si clairement visible, sinon incertain) | ✅ vérifiée sur Construction-PPE (alertes justes, 0 alerte sur les petites personnes) | `feature/vision-temporal` |
| Génération des alertes + sauvegarde des **images justificatives** annotées | ✅ alertes, résultats et résumé au format C2 (`src/vision/session.py`) | `feature/vision-alerts` |
| Endpoints d'analyse image et vidéo (vidéo en tâche de fond) — **C2 v0** | ✅ routeur `src/api/routes/analysis.py` testé avec `tools/analysis_app.py`, à inclure dans `main.py` (squelette de Firdaous) | `feature/api-analysis` |
| Serveur **WebSocket** (C4) testé avec `tools/live_test.html` | ✅ testé dans le navigateur avec la webcam (`/live`) · 17 img/s côté serveur, alertes envoyées une seule fois | `feature/live-ws` |

### 🟪 Firdaous — Alertes, validation & Data Assistant

| Tâche | Statut | Branche |
|---|---|---|
| Sessions d'inspection (création, fin, type d'entrée) | ✅ `recording.start_session` / `finish_session` / `fail_session`, copie des règles de zone | `main` (`feature/business-zones`) |
| Enregistrement des alertes et résultats C2 en base (sur les fichiers fictifs) | ✅ `src/business/recording.py`, testé avec la vraie `VisionSession` (image en une transaction, ≈ 17 ms) | `main` (`feature/business-zones`) |
| **Validation** : confirmer / rejeter / corriger + commentaire, historique daté | ✅ motifs de rejet, EPI corrigé, historique en ajout seul, images protégées et conservées 1 an (ADR 023, 025) | `main` (`feature/business-zones`) |
| Endpoints de **statistiques** (personnes, conformes, non conformes, taux, EPI les plus manquants) | ✅ `GET /api/stats` : 7 indicateurs, taux par EPI, journées au fuseau local (ADR 026) | `main` (`feature/business-stats`) |
| Pages React **Analyse** (zone, upload, résultats) et **Alertes** (liste, image, filtres, validation) | ✅ image avec boîtes par personne, vidéo avec avancement ; alertes avec miniature, détail et décision | `feature/app-frontend` |
| **Data Assistant** : liste fermée de requêtes prédéfinies en lecture seule | ✅ 10 requêtes, mêmes chiffres que le dashboard | `main` (`feature/data-assistant`) |

### 🤝 Ensemble

| Tâche | Statut |
|---|---|
| Chacune annote **sa part** du jeu de test au niveau de la personne, à terminer **avant le 21 déc** (sinon on réduit l'objectif et on le note) | ✅ SH17 : 70/70 relues par Hajar le 23 déc. (chantier : 18 conformes, 48 non conformes, 4 incertains) · contrôle croisé de 10 situations fait par Firdaous le 23 déc. : état de référence 100 % d'accord en zone chantier (casque 90 %, gilet 80 %), 2 désaccords tranchés en faveur de la référence |

**Livrable :** modèle v0 · pipeline complet sur image et vidéo · alertes validables dans l'app · RAG v1 cité.

---

## Phase 3 — Évaluation, temps réel & IA de l'app ⭐ (21–23 déc)

### 🟦 Hajar — Évaluation

| Tâche | Statut | Branche |
|---|---|---|
| Fine-tuning final + **mAP@50 / mAP@50-95 par classe** — **C1 final** | ✅ v0 déclaré final (plafond atteint vers l'époque 40, déjà intégré par Manal) · mAP@50 0,901 · mAP@50-95 0,721 · par classe dans `docs/model_card.md` | `main` |
| Script d'évaluation de la conformité (écrit sur prédictions fictives, puis lancé sur le pipeline) : **Recall**, précision, F1, matrice des 3 états, taux d'incertains | ✅ `evaluation/eval_compliance.py` + `evaluation/run_pipeline.py`, testés sur données fictives et essayés de bout en bout ; procédure dans `docs/compliance_eval.md` | `main` |
| Comparaison **baseline vs approche améliorée** (objectif +5 points de Recall) | ✅ faite le 23 déc. sur SH17 (`docs/compliance_eval.md`) : **objectif non atteint** — recall chantier 0,708 contre 0,896 pour la baseline (casque +7,7 pts, gilet −33 pts, vêtements colorés pris pour des gilets) · run v1 le 24 déc. (exemples négatifs RF100) : gilet 0,818 mais casque 0,615, recall chantier 0,771, toujours sous la baseline ; non retenu | `main` |
| Évaluation RAG : petit jeu de questions (dont hors corpus), passage pertinent retrouvé, citations vérifiées | ✅ 24 questions · hit@1 0,75, hit@4 0,875 · avec le LLM : 13/16 réponses citent la bonne page, 0 abstention à tort, 0/8 réponse hors corpus (voir `docs/rag_corpus.md`) | `main` (`1b527e4`, `215050f`) |

### 🟩 Manal — Temps réel

| Tâche | Statut | Branche |
|---|---|---|
| Composant React **vue webcam en direct** (indicateur visible d'analyse, Person 1, Person 2…) | ✅ `web/src/components/live/LiveView.jsx` : choix de la zone, webcam ouverte après un clic, bandeau « Analyse en cours » (img/s, temps de réponse), boîtes Person n colorées par état, boîtes EPI, alertes en direct, résumé à l'arrêt, erreurs en français · essayé à la webcam le 27/12 · affiché dans l'onglet « Webcam en direct » de la page Analyse (accord de Firdaous) | `feature/live-view` |
| Mesures : **FPS**, latence des alertes (< 3 s), fausses alertes/heure, session stable de 5 min | ✅ `tools/live_perf.py` (client WebSocket C4) · session webcam de 5 min dans l'application ✅ (27/12) : 9,8 img/s, alertes en ≈ 2 s, 0 erreur, 6 alertes en base sans doublon par numéro · bug « numéro affiché deux fois » corrigé · session de 5 min avec le client de test ✅ : 14,5 img/s, 1re alerte en 2,2 s, 0 erreur (`docs/vision.md` § 4 septies) · corrigés : boîtes « morceau de personne », remise d'un EPI en 10 s · fausses alertes ✅ `tools/false_alerts.py` : 6 sur 135 s de vidéos de personnes équipées (10 vidéos Pexels), causes vérifiées : casque noir de dos (modèle), tête hors de l'image et ouvrier penché (règles) · marge du bord haut corrigée : 4 sur 135 s, SH17 inchangé | `feature/live-perf` |
| Stabilité du tracking : changements d'identifiant sur les vidéos de test (IDF1/HOTA si annoté) | ✅ pistes non annotées, donc IDF1/HOTA non applicables · mesure directe (session webcam de 5 min) : même identifiant pendant 180 s malgré trois sorties courtes, nouveau numéro seulement après 18 s d'absence · cause des changements trouvée et corrigée (boîtes « morceau de personne », ADR 017) | `feature/live-perf` |

### 🟪 Firdaous — Dashboard & assistants

| Tâche | Statut | Branche |
|---|---|---|
| Page **Dashboard** avec filtres date / zone / type d'EPI et historique des alertes | ✅ anneau de conformité, 3 graphiques, zones, fausses alertes ; historique dans la page Alertes | `feature/app-frontend` |
| **Data Assistant** avec le LLM : choix de la requête, réponse fondée sur le résultat, « pas de données » si rien ne correspond | ✅ règles d'abord, LLM en secours sur la liste fermée, phrase du LLM refusée si un nombre n'est pas dans les données (ADR 024) | `main` (`feature/data-assistant`) |
| Page **Assistant** (onglets Data Assistant / Safety Knowledge avec sources affichées) | ✅ deux onglets, indicateur de chargement, requête et données affichées | `feature/app-frontend` |
| Jeu de ≥ 10 questions test du Data Assistant (dont hors périmètre) | ✅ 21 questions FR/EN + hors périmètre, 48 tests (`tests/test_business_data_assistant.py`) | `main` (`feature/data-assistant`) |

**Livrable :** chiffres d'évaluation documentés · webcam en direct · dashboard et deux assistants fonctionnels.

---

## Phase 4 — Intégration du MVP ⭐⭐ (24–25 déc)

> Seul moment où les trois pistes se rejoignent. Travail **ensemble** le jeudi 24 (et le matin du 25). Après le 25 midi, on ne corrige plus que des bugs.

| Tâche | Qui | Statut | Branche |
|---|---|---|---|
| Fiche de résultats du modèle final | Hajar | ✅ `docs/model_card.md` | `main` |
| Remplacer `zones_dev.yaml` par l'API zones et brancher le modèle final | Manal | ✅ zone lue dans PostgreSQL à chaque analyse (image, vidéo, webcam) : une modification de l'administrateur compte sans redémarrer · zone inactive refusée · `ppe_best.pt` (C1 final) déjà branché · `tests/test_api_zones_integration.py` · vérifié le 27/12 avec la vraie base PostgreSQL et les comptes : même image non conforme en chantier, conforme en entrepôt, non conforme après ajout du casque à l'entrepôt par l'admin (sans redémarrage), zone inconnue → 404 | `feature/integration-vision` |
| Remplacer les fichiers fictifs par les vrais résultats C2 et la vraie réponse C5 | Firdaous | ✅ pages branchées sur les vraies routes (C2, C5) ; analyses enregistrées en base par les routes de la vision (ligne suivante, Manal) | `main` (`feature/app-frontend`) |
| Enregistrer en base les analyses (appels à `src.business.recording` depuis les routes vision) | Manal | ✅ image, vidéo et webcam, avec le compte connecté (`created_by`) · choix validés avec Firdaous : vidéo et webcam = session + alertes + résumé, sans résultats image par image ; base en panne : l'analyse continue, alertes renvoyées à la fin · vérifié le 27/12 avec la vraie base : alertes `pending` visibles dans `/api/alerts` avec leur image · `tests/test_api_recording.py` | `feature/vision-recording` |
| Vérifier que **deux zones** aux règles différentes changent bien les résultats | Manal + Firdaous | ✅ 27/12 avec la vraie base et l'API zones (détail ligne ci-dessus) · à revoir dans l'application une fois le frontend fusionné | — |
| Dérouler le parcours de démo de bout en bout et noter les bugs | Ensemble | ⏳ | — |
| Corriger chacune les bugs de sa propre zone | Ensemble | ⏳ | — |
| Vérifier que chacune sait expliquer les modules des deux autres | Ensemble | ⏳ | — |

**Livrable :** MVP intégré, parcours de démonstration fonctionnel.

---

## Phase 5 — Tests, rapport & rendu (25–26 déc)

| Tâche | Qui | Statut |
|---|---|---|
| Tests pytest : format C1, RAG (extraction, citations, abstention) · script reproductible dataset → évaluation | Hajar | ✅ 40 tests (`76f95aa`, `ec74254`) · script reproductible `training/reproduce.py` (`ec74254`) |
| Tests pytest : association, conformité, persistance, règle des images fixes · test de robustesse webcam | Manal | ✅ 89 tests vision et API sans modèle ni webcam (`tests/test_vision_*.py`, `test_api_analysis.py`, `test_api_live.py`, `test_api_zones_integration.py`, `test_api_recording.py`) · ✅ test de robustesse webcam (27/12, `tools/robustness_webcam.py`) : 9 conditions (lumière faible, contre-jour, loin, très près, mouvements, occultation, casquette, deux personnes), jamais « conforme » à tort, alerte en 2 à 3 s (`docs/vision.md` § 4 septies) |
| Tests pytest : API métier (zones, alertes, validation, statistiques) · README d'installation et de lancement | Firdaous | ✅ 216 tests métier sur PostgreSQL (389 tests au total dans le projet) · `README.md` |
| **ADR** (`docs/adr/`) : chaque décision importante, avec ses options et ses chiffres — numéros 001–009 Hajar · 010–019 Manal · 020–029 Firdaous | Chacune | ✅ Hajar 001–009 · Manal 010–019 · Firdaous 020–026 |
| **Documentation de l'API** (`/docs` de FastAPI) : chaque route, ses entrées, ses réponses et ses codes d'erreur | Chacune pour ses routes | ✅ Hajar ✅ `/api/assistant/knowledge` · Manal ✅ `/api/analysis/*` (schémas C2, exemples, erreurs 404/415/422) et `/api/live/ws` (protocole C4 affiché dans `/docs`) · Firdaous ✅ auth, zones, alertes, statistiques, Data Assistant |
| **Fiche du modèle** : usage prévu, données, mesures face à la baseline, seuil, limites | Hajar | ✅ `docs/model_card.md` |
| **README** : installer, générer les données, entraîner, lancer, tester, dans cet ordre, **vérifié sur une machine propre** | Firdaous (sections de chacune) | 🔄 `README.md` écrit (sections de Hajar intégrées) · test sur une machine propre à faire ensemble |
| **Rapport final** : architecture, résultats face aux critères, limites, coût (calcul, appels au LLM), risques | Ensemble | ✅ Rapport technique LaTeX (`docs/rapport/Rapport_Safety.pdf`, `8afe1f7`, `81310f9`) : cahier des charges, architecture, modèle et vision, assistants, application, résultats face aux critères, coût et risques, limites et perspectives · relecture des chiffres par chacune sur sa piste · sources : Hajar ✅ résultats face aux critères, coût et risques (`docs/sections_hajar.md`, parties B, C et D ; détails dans `docs/compliance_eval.md`) · Manal ✅ architecture du pipeline vision, résultats face aux critères, coût, risques et limites, sections README (`docs/sections_manal.md`) · Firdaous ✅ architecture de l'application, résultats face aux critères, coût, risques et limites (`docs/sections_firdaous.md`) · assemblage le 25 |
| Slides de sa partie | Chacune | ⏳ |
| Scénario de démo + plan B (vidéo enregistrée si la webcam échoue) + répétition | Ensemble | ⏳ |

**Livrable :** version stable et relançable · rapport complet · démo prête · **rendu le samedi 26 décembre**.

---

## 🔸 Extensions conditionnelles (seulement si le MVP est stable)

> Peu probables en 4 semaines. Décision **prise ensemble** au checkpoint du 27 décembre, seulement si le parcours de démo fonctionne déjà.

| Extension | Condition préalable | Réalisée par | Statut |
|---|---|---|---|
| EPI supplémentaires (gants, lunettes, chaussures, masques) | Données annotées fiables | Hajar | 🔸 |
| Enregistrement complet des sessions webcam | Pipeline temps réel stable, règles de conservation définies | Manal | 🔸 |
| Bilan automatique d'inspection (confirmées / rejetées / en attente) | Data Assistant et statistiques terminés | Firdaous | 🔸 |

---

## 🧯 Si l'une de nous prend du retard

| Situation | Ce que font les autres | Ce qu'on montre quand même |
|---|---|---|
| Piste 🟦 en retard (modèle) | Manal garde le modèle EPI public ; Firdaous ne change rien | Pipeline complet avec le modèle de baseline |
| Piste 🟩 en retard (pipeline) | Firdaous termine l'app sur les fichiers fictifs ; Hajar évalue sur les images fixes | Analyse image + vidéo, sans webcam si nécessaire |
| Piste 🟪 en retard (app) | Manal montre l'analyse via sa page de test ; Hajar expose le RAG seul | Pipeline et alertes visibles, dashboard simplifié |
| Plusieurs pistes en retard | On réduit ensemble : casque seul, une zone puis deux, vidéos courtes | Le parcours principal, même simplifié |

---

## 🚨 Zones partagées — prévenir avant de modifier

- `docs/contracts.md` — contrats C1 à C7
- `docs/database.md` et les migrations — schéma C6
- `src/api/main.py` — point d'entrée FastAPI (chaque piste ajoute ses routes, sans toucher celles des autres)
- `requirements.txt` et `web/package.json`
- `README.md`, `TASKS.md`, le CDC
- `.env.example` (clé du LLM, connexion PostgreSQL)

---

## 📞 Checkpoints (20–30 min, mercredi et samedi)

- Qu'est-ce qui est livré (✅) ? Qu'est-ce qui est bloqué (⛔) ?
- Quelqu'un attend-elle quelque chose ? Si oui, quel substitut utiliser dès maintenant ?
- Les contrats C1 à C7 sont-ils toujours respectés ?
- La charge est-elle toujours équilibrée entre les trois ? Sinon, on réajuste.
- Fusionner les branches terminées dans `main`.

---

## ✅ Définition de « terminé »

Une tâche est terminée quand : le code tourne, il est sur `main` après relecture par une autre membre, le choix est documenté, et **les deux autres membres savent l'expliquer**.
