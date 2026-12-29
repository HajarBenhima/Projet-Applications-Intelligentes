# Industrialisation : Docker, DVC, MLflow, CI/CD

Ce document décrit les outils qui entourent l'application : conteneurs, versionnement des
données, suivi des expériences et intégration continue. Toutes les commandes se lancent
depuis `Projet/`.

| Outil | Rôle dans Safety | Fichiers |
|---|---|---|
| Docker Compose | Lancer la base, l'API et l'interface avec une seule commande | `docker-compose.yml`, `Dockerfile`, `web/Dockerfile`, `web/nginx.conf` |
| DVC | Versionner les données et les poids hors de Git ; rejouer la chaîne données → métriques | `dvc.yaml`, `dvc.lock`, `data/**/*.dvc`, `models/*.dvc` |
| MLflow | Suivre les runs (paramètres, métriques, courbes) et enregistrer les modèles | `training/runs.yaml`, `training/mlflow_log_runs.py` |
| GitHub Actions | Tests, lint, build et images Docker à chaque push ; publication des images sur `main` | `.github/workflows/safety-ci.yml` (racine du dépôt) |

## 1. Docker

Trois conteneurs, dans le même réseau :

| Service | Image | Rôle |
|---|---|---|
| `postgres` | `postgres:16-alpine` | Base de données (volume `safety_pgdata`) |
| `api` | `safety-api` (`Dockerfile`) | FastAPI, vision, règles métier, assistants |
| `web` | `safety-web` (`web/Dockerfile`) | Interface React construite par Vite, servie par nginx |

nginx sert l'interface et transmet `/api` (y compris le WebSocket de la webcam) et `/health`
à l'API : la page et l'API ont la même adresse, le cookie de connexion fonctionne sans CORS.

```bash
docker compose up -d                          # base seule (développement, comme avant)
docker compose --profile app up -d --build    # application complète → http://localhost:8080
docker compose --profile app logs -f api      # journaux de l'API
docker compose --profile app down             # arrêt (les données sont conservées)
```

- Les valeurs viennent du `.env` (comme pour la base). Dans le réseau Docker, l'API joint la
  base sous le nom `postgres` : `DATABASE_URL` est remplacé automatiquement.
- Au démarrage, l'API applique les migrations (`alembic upgrade head`) et crée le compte
  administrateur s'il n'existe pas (`src.business.create_admin`).
- Le LLM reste sur la machine hôte (Ollama, modèle de 3,3 Go déjà téléchargé) ; l'API le joint
  par `host.docker.internal:11434`. Par défaut, Ollama n'écoute que sur `127.0.0.1` : un
  conteneur ne peut pas le joindre. Il faut le relancer en écoute sur toutes les interfaces :
  `OLLAMA_HOST=0.0.0.0 ollama serve` (application macOS : `launchctl setenv OLLAMA_HOST 0.0.0.0`,
  puis redémarrer Ollama). Sans cela, le RAG passe en mode extractif après le délai d'attente
  du LLM (`SAFETY_OLLAMA_TIMEOUT`, 120 s par défaut).
- `./data` est monté dans le conteneur : index ChromaDB du RAG et images justificatives sont
  partagés avec l'hôte. Les modèles d'embeddings et de reranking sont téléchargés au premier
  lancement dans le volume `safety_models_cache` : le premier démarrage prend plusieurs
  minutes, les suivants environ 3 minutes (chargement des modèles, comme hors Docker).
  L'interface est servie dès le lancement ; elle répond une fois que `/health` est vert
  (`docker compose --profile app ps`).
- L'image de l'API contient PyTorch en version CPU, le modèle `ppe_best.pt`, YOLO11n COCO et
  leurs exports OpenVINO, préparés à la construction. Elle tourne avec un utilisateur sans
  droits d'administration et déclare un healthcheck sur `/health`.

## 2. Environnement MLOps

DVC et MLflow sont installés dans un environnement séparé : leurs dépendances changeraient
`protobuf` et `packaging` dans le venv de l'application.

```bash
python3.12 -m venv .venv-mlops
.venv-mlops/bin/pip install -r requirements-mlops.txt
```

## 3. DVC : données et pipeline

### Données suivies

| Données | Taille | Pointeur dans Git |
|---|---|---|
| Construction-PPE brut | 648 Mo, 2 004 fichiers | `data/raw/construction-ppe.dvc` |
| Jeu de test SH17 figé (70 situations) | 50 Mo | `data/test_set.dvc` |
| Corpus du RAG (PDF) | 2 Mo | `data/rag_pdfs.dvc` |
| Poids de v1 (non retenu) | 5,5 Mo | `models/ppe_best_v1_from_v0_rf100_e40.pt.dvc` |
| Dataset préparé (sortie de `prepare`) | — | `dvc.lock` |

Git ne garde que les pointeurs (empreinte MD5, taille) ; le contenu est dans le stockage DVC.
Le modèle de l'application, `models/ppe_best.pt` (5,5 Mo), reste versionné dans Git.

### Pipeline (`dvc.yaml`)

```
data/raw/construction-ppe.dvc
            │
         prepare ── data/processed/safety-ppe (680 / 120 / 200, seed 42)
       ┌────┼──────────────┐
eval_baseline  eval_v0   eval_v1 ← models/ppe_best_v1_…pt.dvc
       │        │          │
   evaluation/results/detection_{baseline,finetuned,v1}_test.json
```

```bash
source .venv/bin/activate              # les étapes utilisent le python du projet
.venv-mlops/bin/dvc repro              # ne relance que ce qui a changé
.venv-mlops/bin/dvc metrics show       # mAP des trois modèles
.venv-mlops/bin/dvc dag                # graphe des étapes
```

Vérification faite le 29 décembre 2026 : `dvc repro` complet (≈ 3 min sur CPU) redonne
exactement les mêmes fichiers de résultats que ceux du rapport (comparaison octet par octet),
et le découpage est identique à celui de l'entraînement.

### Stockage

Le stockage est un dossier local, déclaré dans la configuration locale de chaque poste
(`.dvc/config.local`, non versionnée) :

```bash
.venv-mlops/bin/dvc remote add --local -d storage ~/dvc-storage/safety
.venv-mlops/bin/dvc push               # envoyer les données
.venv-mlops/bin/dvc pull               # les récupérer sur un autre poste
```

Pour partager les données dans l'équipe, il suffit de remplacer ce dossier par un stockage
commun (Google Drive, S3…) : les pointeurs dans Git ne changent pas.

## 4. MLflow : expériences et registre

`training/runs.yaml` décrit chaque run ; `training/mlflow_log_runs.py` lit ses chiffres dans
`evaluation/results/` (aucun chiffre recopié à la main) et les envoie dans MLflow.

```bash
.venv-mlops/bin/python training/mlflow_log_runs.py                     # ajoute les runs absents
.venv-mlops/bin/mlflow ui --backend-store-uri sqlite:///mlflow.db --port 5050   # http://127.0.0.1:5050 (le port 5000 est pris par macOS)
```

| Expérience | Runs | Contenu |
|---|---|---|
| `safety-detection` | `baseline`, `v0`, `v1` | Paramètres d'entraînement, mAP et métriques par classe sur le test, recall / précision / F1 sur SH17 par zone, vitesse CPU, courbes par epoch (v0), poids |
| `safety-rag` | `retrieval-reranker-k4`, `answer-qwen3.5-4b` | Modèles, top-k, seuil d'abstention ; hit@1, hit@4, abstentions et acceptations à tort |

Registre des modèles `safety-ppe-detector` : v0 porte l'alias `production` (modèle de
l'application), v1 l'alias `rejected` (ADR 009).

Nouveau run : lancer l'évaluation (étape DVC), ajouter une entrée dans `training/runs.yaml`,
relancer le script. Pour un entraînement sur Colab, Ultralytics peut aussi envoyer ses courbes
directement à MLflow (`yolo settings mlflow=True`).

## 5. CI/CD (GitHub Actions)

Le workflow `.github/workflows/safety-ci.yml` se déclenche à chaque push ou pull request qui
touche `Projet/`.

| Job | Ce qu'il vérifie |
|---|---|
| Backend (pytest) | Migrations puis tous les tests, avec un service PostgreSQL 16 jetable et le LLM factice |
| Interface | `npm ci`, `npm run lint`, `npm run build` |
| MLflow et DVC | `dvc dag`, `dvc metrics show`, envoi des runs dans MLflow (base jointe au job) |
| Images Docker | Construction des images de l'API et de l'interface, après les deux premiers jobs |

**Livraison (CD)** : sur la branche `main`, les images sont publiées dans le registre GitHub,
`ghcr.io/<propriétaire>/safety-api` et `safety-web`, avec les étiquettes `latest` et le SHA
du commit. Le jeton est celui que GitHub fournit au workflow : aucun secret à configurer.

## 6. Vérifications faites (29 décembre 2026)

| Vérification | Résultat |
|---|---|
| `dvc repro` complet, puis comparaison avec les résultats du rapport | 3 fichiers de métriques identiques octet par octet ; découpage 680 / 120 / 200 identique |
| `dvc push`, puis `dvc pull` dans un dossier vide | Données, poids de v1 et dataset préparé restaurés à l'identique |
| `mlflow_log_runs.py` | mAP 0,9013 (v0), 0,8355 (baseline), 0,8978 (v1) ; SH17 0,708 / 0,919 ; RAG hit@1 0,75 ; 60 epochs de courbes |
| Application dans Docker, à travers nginx | Connexion (cookie HttpOnly + SameSite=Lax), création d'un compte, analyse d'image (4 personnes, 3 non conformes, 3 alertes), RAG (4 sources citées), Data Assistant, WebSocket de la webcam |
| Tests dans l'image Linux, contre PostgreSQL | 389 passed |

## 7. Limites

- Le stockage DVC est local : les données restent sur le poste qui les a poussées, tant qu'un
  stockage commun n'est pas configuré.
- La CI ne lance pas `dvc repro` : les données ne sont pas dans GitHub. Elle vérifie la
  structure du pipeline et les métriques versionnées.
- Les entraînements ont eu lieu sur Colab avant MLflow : leurs runs sont reconstitués à partir
  des fichiers de résultats et du journal d'entraînement, sans les artefacts complets de Colab.
- Pas de déploiement sur un serveur : la CD s'arrête à la publication des images.
