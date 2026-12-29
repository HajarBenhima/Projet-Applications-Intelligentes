# Safety : détection et surveillance intelligente du port des EPI

Application qui vérifie le port du **casque** et du **gilet** sur des images, des vidéos ou une webcam, selon les règles de chaque zone, génère des **alertes vérifiées par un responsable HSE** et fournit un **dashboard** et deux **assistants** (résultats d'analyse et documents de sécurité).

Projet du module Applications Intelligentes (EMSI, S9, décembre 2026), cahier des charges : `docs/CDC-Safety.md`.

| Piste | Membre | Contenu |
|---|---|---|
| 🟦 Données, modèle YOLO, RAG | Benhima Hajar | Dataset, fine-tuning, évaluation, assistant documentaire, LLM local |
| 🟩 Pipeline vision, temps réel | Ouafri Manal | Détection des personnes, suivi, association EPI/personne, conformité, alertes, webcam |
| 🟪 Application, métier, Data Assistant | Moufti Firdaous | PostgreSQL, API, comptes, zones, validation, statistiques, Data Assistant, interface React |

---

## Ce que fait Safety

- **Analyse** d'une image, d'une vidéo (en tâche de fond) ou d'un flux webcam ; chaque personne est **conforme**, **non conforme** ou **incertaine** selon les EPI obligatoires de la zone choisie.
- **Alertes** « en attente » avec image justificative, que le responsable HSE **confirme, rejette (avec motif) ou corrige** ; l'historique des décisions est conservé.
- **Dashboard** filtrable par période, zone et EPI : taux de conformité, EPI les plus manquants, évolution, comparaison des zones, fausses alertes.
- **Data Assistant** : questions en français ou en anglais sur les résultats enregistrés (« Quel EPI manque le plus cette semaine ? »).
- **Assistant documentaire (RAG)** : réponses citées (document et page) à partir de PDF de sécurité.
- **Administration** : zones et EPI obligatoires, comptes `hse` et `admin`.

Le LLM ne reçoit aucune image et ne décide jamais de la conformité. Aucune donnée d'identité n'est enregistrée : une personne n'est qu'un numéro temporaire (« Person 2 ») dans une session.

## Architecture

```
Navigateur (React + Vite, web/)
        │  REST + cookie de session · WebSocket (webcam)
        ▼
API FastAPI unique (src/api/main.py)
   ├── vision     src/vision/      YOLO11n (personnes) + modèle EPI (C1), ByteTrack, conformité, alertes
   ├── métier     src/business/    comptes, zones, enregistrement, validation, statistiques, Data Assistant
   └── assistant  src/assistant/   RAG (ChromaDB) et interface LLM (Ollama, qwen3.5:4b)
        │
        ├── PostgreSQL 16 (Docker)      données métier (schéma C6, docs/database.md)
        ├── data/evidence/              images justificatives (accès protégé, conservées 1 an)
        └── data/chroma/                index des documents du RAG
```

Les modules s'appellent directement en Python (ADR 020). Les échanges entre pistes sont fixés par des contrats : `docs/contracts.md` (C1 à C7).

---

## 1. Installer

**Prérequis :** Python **3.12**, Node.js **20 ou plus**, **Docker Desktop**, Git. Facultatif : [Ollama](https://ollama.com) pour le LLM local. Toutes les commandes se lancent depuis le dossier `Projet/`.

```bash
# Environnement Python
python3.12 -m venv .venv            # Windows : py -3.12 -m venv .venv
source .venv/bin/activate            # Windows PowerShell : .venv\Scripts\Activate.ps1
pip install -r requirements.txt

# Configuration : copier le modèle, puis remplir les valeurs (jamais commité)
cp .env.example .env                 # Windows : copy .env.example .env
```

Dans `.env`, remplir au minimum :

| Variable | Valeur |
|---|---|
| `POSTGRES_PASSWORD` et le mot de passe dans `DATABASE_URL` | un mot de passe de votre choix (le même aux deux endroits) |
| `POSTGRES_PORT` et le port dans `DATABASE_URL` | `5432`, ou un autre port (ex. `55432`) si un PostgreSQL est déjà installé sur le PC |
| `SAFETY_SECRET_KEY` | générer : `python -c "import secrets; print(secrets.token_urlsafe(48))"` |
| `SAFETY_ADMIN_USERNAME`, `SAFETY_ADMIN_PASSWORD` | le premier compte administrateur (10 caractères minimum) |

```bash
# Base de données
docker compose up -d                 # PostgreSQL 16 ; les données restent dans un volume Docker
alembic upgrade head                 # crée les tables et les deux zones de départ (chantier, entrepôt)
python -m src.business.create_admin  # crée le compte administrateur de .env

# Interface
cd web && npm install && cd ..

# LLM local (facultatif, ≈ 3,3 Go, une seule fois)
ollama pull qwen3.5:4b               # dans .env : SAFETY_LLM=ollama ; sinon SAFETY_LLM=fake
```

Mac Intel : versions figées dans `requirements.txt` (`torch==2.2.2`, `numpy<2`) ; Python 3.13 et plus ne sont pas pris en charge par cette pile.

**Vision :** rien à installer en plus. Les poids sont dans le dépôt (`models/yolo11n.pt` pour les personnes, `models/ppe_best.pt` pour les casques et gilets). Au **premier lancement**, ils sont convertis au format OpenVINO (une seule fois, démarrage plus long), dans `models/*_640_openvino_model/` (ignorés par Git). Sans le paquet `openvino`, ou avec `SAFETY_VISION_BACKEND=pytorch` dans `.env`, PyTorch est utilisé : tout fonctionne, environ 7 fois plus lentement.

## 2. Générer les données et l'index documentaire

Le modèle EPI final est **déjà dans le dépôt** (`models/ppe_best.pt`, 5,5 Mo). L'index du RAG doit être construit une fois :

```bash
python -m training.reproduce --steps rag      # 3 PDF, 343 passages, index ChromaDB dans data/chroma/
python -m training.reproduce --steps data     # facultatif : dataset Construction-PPE (CC BY 4.0), split 680/120/200
```

## 3. Entraîner (facultatif)

- **Recommandé :** Google Colab, GPU T4 (≈ 21 min pour 60 époques) : `notebooks/finetune_yolo_colab.ipynb`, puis copier le `best.pt` obtenu dans `models/ppe_best.pt`.
- **Sur CPU (lent) :** `python -m training.reproduce --steps train --epochs 60 --device cpu`.

Hyperparamètres et résultats : `docs/model_runs.md`, `docs/model_card.md`.

## 4. Lancer

Deux terminaux, Docker démarré :

```bash
uvicorn src.api.main:app --reload    # API sur http://127.0.0.1:8000 (≈ 20 s au démarrage : modèles chargés une fois)
```

```bash
cd web && npm run dev                # interface sur http://localhost:5173
```

- **État du serveur :** `http://127.0.0.1:8000/health` (vision, RAG, base de données). Documentation interactive de l'API : `http://127.0.0.1:8000/docs`.
- **Premier lancement :** se connecter avec le compte administrateur, créer un compte **responsable HSE** (page Utilisateurs), puis se reconnecter avec ce compte. L'administrateur gère les zones et les comptes ; le responsable HSE analyse, valide et consulte les statistiques.
- **Webcam :** page Analyse, onglet « Webcam en direct ». La caméra ne s'ouvre qu'après un clic, et une indication visible signale l'analyse en cours (CDC §9).
- **Vision seule, sans base ni connexion** (essai rapide, zones de `config/zones_dev.yaml`) : `python tools/analysis_app.py`, puis `http://127.0.0.1:8000/docs` et `http://127.0.0.1:8000/live` (webcam).
- **Avec Ollama :** vérifier qu'il tourne (`ollama ps`). Une réponse du LLM prend ≈ 30 à 40 s sur CPU ; sans LLM, les assistants répondent en mode de secours (phrase calculée ou extraits cités).

### Tout lancer avec Docker

```bash
docker compose --profile app up -d --build   # base + API + interface → http://localhost:8080
```

Images, réglage d'Ollama et premier démarrage : `docs/mlops.md`.

### Parcours de démonstration

1. **Administrateur** → Zones : deux zones aux règles différentes (chantier : casque et gilet ; entrepôt : gilet). Une modification compte dès l'analyse suivante.
2. **Responsable HSE** → Analyse : choisir une zone, puis envoyer une image ou une vidéo, ou lancer la webcam ; les personnes sont encadrées (vert, rouge, jaune) et les alertes sont enregistrées « en attente ».
3. Alertes : ouvrir une alerte, voir l'image justificative, la **confirmer**, la **rejeter** (motif) ou la **corriger**.
4. Dashboard : taux de conformité, EPI les plus manquants, évolution, filtres.
5. Assistant : « Quel EPI manque le plus ? » (résultats) et « Quand le port du casque est-il obligatoire ? » (documents, avec sources).

## 5. Tester

```bash
pytest                                # toute la suite (les tests de base créent une base PostgreSQL temporaire)
pytest tests/test_business_*.py tests/test_api_main.py      # piste application et métier
pytest tests/test_vision_*.py tests/test_api_analysis.py tests/test_api_live.py tests/test_api_zones_integration.py tests/test_api_recording.py   # piste vision (sans modèle ni webcam)
pytest tests/test_hajar_*.py tests/test_rag_answer.py        # piste modèle et RAG (sans réseau ni LLM)
cd web && npm run lint && npm run build                      # interface
```

Les tests qui ont besoin de PostgreSQL sont ignorés si la base n'est pas joignable (lancer `docker compose up -d`).

**Évaluations :**

```bash
python evaluation/eval_detection.py finetuned --split test          # mAP par classe
python evaluation/eval_rag.py --with-llm                            # RAG avec le LLM (≈ 15 min sur CPU)
python evaluation/eval_compliance.py evaluation/test_set/annotations_sh17.csv \
    --pred baseline=evaluation/results/predictions_baseline_chantier.json \
    --pred improved=evaluation/results/predictions_improved_chantier.json
```

**Outils de la vision** (rapports dans `runs/`, non versionnés) :

```bash
python tools/bench_vision.py --openvino                        # vitesse des modèles (PyTorch / OpenVINO)
python tools/track_demo.py --source 0                          # webcam : boîtes, Person n, états, alertes
python tools/check_images.py <dossier_images> --seed 1         # conformité sur des images, rapport HTML
python tools/live_perf.py --duration 300                       # session webcam de 5 min par le WebSocket (serveur lancé)
python tools/false_alerts.py <dossier_videos>                  # fausses alertes sur des vidéos où tous sont équipés
python tools/compare_person_models.py --record --seconds 60    # détecteur de personnes : COCO contre modèle C1
```

Mesures temps réel (débit, délai d'alerte, fausses alertes) : `docs/vision.md`, section « Mesures temps réel ».

## 6. Exploitation

- **Purge des images justificatives** (conservées 365 jours par défaut, sauf conservation pour incident) : `python -m src.business.purge_evidence`, à planifier une fois par jour.
- **Arrêter la base :** `docker compose down` (données conservées) ; tout effacer : `docker compose down -v`.
- **Nouvelle version du schéma :** après un `git pull`, relancer `alembic upgrade head`.
- **Données et expériences :** DVC versionne le dataset, le jeu de test et les poids hors de Git (`dvc pull`, `dvc repro`) ; MLflow suit les runs et le registre des modèles (`python training/mlflow_log_runs.py`, puis `mlflow ui`). Voir `docs/mlops.md`.
- **CI/CD :** GitHub Actions (`.github/workflows/safety-ci.yml`) lance les tests, le lint, le build et la construction des images à chaque push ; sur `main`, les images sont publiées sur ghcr.io.

---

## Documentation

| Sujet | Fichier |
|---|---|
| Cahier des charges | `docs/CDC-Safety.md` |
| Contrats entre pistes (C1 à C7) | `docs/contracts.md` |
| Décisions d'architecture, avec leurs chiffres | `docs/adr/` (index : `docs/adr/README.md`) |
| Données et modèle | `docs/data_decision.md`, `docs/model_runs.md`, `docs/model_card.md` |
| Évaluation de la conformité | `docs/compliance_eval.md`, `docs/annotation_protocol.md` |
| Pipeline vision et temps réel | `docs/vision.md` |
| RAG | `docs/rag_corpus.md` |
| Base de données, statistiques, images | `docs/database.md` |
| Authentification et rôles | `docs/auth.md` |
| Data Assistant | `docs/data_assistant.md` |
| Parties du rapport par piste | `docs/sections_hajar.md`, `docs/sections_manal.md`, `docs/sections_firdaous.md` |
| Docker, DVC, MLflow, CI/CD | `docs/mlops.md` |
| Plan de travail et avancement | `TASKS.md` |

## Structure du dépôt

```
Projet/
├── src/api/          API FastAPI (main.py) et routes
├── src/vision/       pipeline vision
├── src/business/     métier : base, comptes, zones, alertes, statistiques, Data Assistant, migrations
├── src/assistant/    RAG et interface LLM
├── web/              interface React
├── training/         préparation des données et entraînement
├── evaluation/       scripts et résultats d'évaluation
├── models/           modèle EPI final (ppe_best.pt)
├── config/           zones de développement (tests de la vision sans base)
├── tools/            outils de démonstration et de mesure (vision)
├── tests/            tests pytest
└── docs/             documentation
```

## Limites connues

- Évaluation de la conformité sur un jeu de test public (SH17, 70 situations) : l'approche améliorée n'atteint pas l'objectif de rappel fixé (`docs/compliance_eval.md`).
- Casques sombres vus de dos parfois manqués par le modèle EPI (`docs/vision.md`).
- Nombre de personnes estimé : un changement d'identifiant du suivi peut le gonfler.
- Réponses du LLM local lentes sur CPU (≈ 30 à 40 s).
