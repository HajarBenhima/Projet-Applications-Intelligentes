# Compte rendu · TP6 : conteneuriser MaintAI (Docker, Docker Compose)

**Groupe :** G22  ·  **Membres :** Ouafri Manal 

> Remplissez chaque partie dans ce fichier, puis rendez-le avec la pull request du TP6.
> Collez les sorties du terminal entre les lignes ``` (trois accents graves).

---

## 1. Mise en place (dans `TP/TP6`)

Sortie de `docker run hello-world` (première ligne) et de `docker version` (lignes Client et Server) :

```
Hello from Docker!
Client: 29.1.3 (API 1.52, windows/amd64)
Server: 29.1.3 (API 1.52, linux/amd64)
```

Dernière ligne de `python -m pytest` après la mise en place :

```
5 failed, 33 passed, 4 warnings in 28.76s
```

## 2. Image et conteneur (pendant le premier build)

1. Quelle différence entre une image et un conteneur ?
   L'image est le modèle figé (système, Python, bibliothèques, code). Le conteneur est une copie de l'image qui tourne.
2. Pourquoi `COPY requirements-docker.txt` est-il placé avant `COPY maintai` ?
   Pour garder en cache l'installation des bibliothèques (lente) : modifier le code ne refait pas le `pip install`.
3. Pourquoi `requirements-docker.txt` contient-il `scikit-learn==1.8.0` et pas `scikit-learn>=1.5` ?
   Le modèle a été enregistré avec scikit-learn 1.8.0 : une autre version pourrait ne pas le charger correctement.
4. Pourquoi ni `mlflow`, ni `dvc`, ni `pytest` dans l'image ?
   L'image sert seulement à faire tourner l'API et l'interface, pas à entraîner ni à tester. Elles alourdiraient l'image pour rien.

## 3. Sprint 1 : le Dockerfile

Votre `Dockerfile` :

```dockerfile
FROM python:3.11-slim
WORKDIR /app
COPY requirements-docker.txt .
RUN pip install --no-cache-dir -r requirements-docker.txt
COPY maintai ./maintai
COPY ui ./ui
ENV MAINTAI_MODELS_DIR=/app/models
ENV MAINTAI_DATA_PATH=/app/data/sensors.csv
EXPOSE 8000
CMD ["uvicorn", "maintai.api.main:app", "--host", "0.0.0.0", "--port", "8000"]
```

| Build | Durée | Taille de l'image (`docker images`) |
|---|---|---|
| premier build | 260 s | 1.13 GB (259 MB compressée) |
| après une modification de `maintai/predict.py` | 4 s | 1.13 GB (259 MB compressée) |

Que signifie `CACHED` dans le journal du second build ?

L'étape n'a pas été refaite : Docker a réutilisé la couche du build précédent. Seules les étapes `COPY maintai` et `COPY ui` ont été reconstruites.

## 4. Sprint 1 : lancer un conteneur

Votre commande `docker run` :

```
docker run -d --name maintai-api -p 8000:8000 --env-file .env -v "%cd%\models:/app/models:ro" maintai:0.4.0
```

| Essai | Réponse |
|---|---|
| `GET /health` | `{"status":"ok","model_loaded":true}` |
| `POST /v1/predict` sans clé | 401 `{"detail":"Clé API absente ou invalide"}` |
| `POST /v1/predict` avec la clé | `{"failure_probability":0.9475,"alert":true,"threshold":0.3,...}` |

**Piège 1.** Sans l'option `-v ...models...`, que répondent `/health` et `/v1/predict` ? Pourquoi ?

`/health` répond `"model_loaded": false` et `/v1/predict` renvoie 503. Le modèle n'est pas dans l'image : sans volume, le conteneur ne le trouve pas.

**Piège 2.** Avec `--host 127.0.0.1`, que disent `docker logs test` et `http://localhost:8002/health` ? Pourquoi ?

Les logs sont normaux (« Uvicorn running on http://127.0.0.1:8000 »), mais `localhost:8002/health` ne répond pas. Dans un conteneur, `127.0.0.1` veut dire « ce conteneur seulement » : il faut `0.0.0.0` pour accepter les requêtes du PC.

## 5. Sprint 2 : Docker Compose

Votre `compose.yaml` :

```yaml
services:
  api:
    build: .
    image: maintai:0.4.0
    env_file: .env
    ports:
      - "8000:8000"
    volumes:
      - ./models:/app/models:ro

  ui:
    image: maintai:0.4.0
    command: ["python", "-m", "streamlit", "run", "ui/app.py",
              "--server.address=0.0.0.0", "--server.port=8501", "--server.headless=true"]
    environment:
      MAINTAI_API_URL: http://api:8000
    ports:
      - "8501:8501"
    volumes:
      - ./data:/app/data:ro
    depends_on:
      - api
```

Sortie de `docker compose ps` :

```
NAME        IMAGE           COMMAND                  SERVICE   CREATED          STATUS         PORTS
tp6-api-1   maintai:0.4.0   "uvicorn maintai.api…"   api       11 seconds ago   Up 9 seconds   0.0.0.0:8000->8000/tcp, [::]:8000->8000/tcp
tp6-ui-1    maintai:0.4.0   "python -m streamlit…"   ui        10 seconds ago   Up 8 seconds   0.0.0.0:8501->8501/tcp, [::]:8501->8501/tcp
```

Quelle URL affiche la barre latérale de l'interface ? D'où vient-elle ?

`http://api:8000`. Elle vient de la variable `MAINTAI_API_URL` définie dans `compose.yaml`, lue par `os.getenv` dans `ui/app.py`.

Résultat des deux commandes `docker compose exec ui ...` (avec `api` puis avec `localhost`). Pourquoi la seconde échoue-t-elle ?

```
http://api:8000/health       -> {"status":"ok","model_loaded":true}
http://localhost:8000/health -> httpx.ConnectError: [Errno 111] Connection refused
```

Dans le conteneur `ui`, `localhost` désigne `ui` lui-même, pas l'API. L'API se joint par son nom de service, `api`. Dans le navigateur, `localhost:8000` marche car le port est publié sur le PC.

Dernière ligne de `python -m pytest` à la fin du sprint 2 :

```
38 passed, 4 warnings in 55.53s
```

## 6. Décision : l'ADR 005

Dans `docs/adr/005-image-docker.md`. Résumez ici votre décision en deux phrases :

Le modèle n'est pas dans l'image : il arrive par un volume, pour pouvoir le changer sans reconstruire l'image. Le `.dockerignore` exclut le secret, le modèle, les données et les outils d'entraînement, pour une image légère et sans secret.

## 7. Questions de compréhension

1. Qu'est-ce qui entre dans l'image, et qu'est-ce qui arrive au lancement ? Donnez le moyen pour chaque élément.
   Dans l'image : Python, les bibliothèques (`RUN pip install`) et le code (`COPY`). Au lancement : le modèle et les données (volumes), la clé API (`--env-file .env`) et l'URL de l'API (variable d'environnement).
2. Pourquoi la clé API n'est-elle jamais dans l'image ?
   Une image peut être partagée : la clé serait alors visible par tout le monde.
3. Livrer un modèle (TP4, TP5) : qu'est-ce que Docker ajoute à la liste ?
   L'environnement complet (système, Python, bibliothèques), pour que l'application tourne pareil sur n'importe quelle machine avec Docker.
