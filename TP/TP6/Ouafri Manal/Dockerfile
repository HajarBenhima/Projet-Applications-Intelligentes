# Image de MaintAI : le code et ses bibliothèques, sans les données ni le modèle.
# Construire : docker build -t maintai:0.4.0 .

# 1. L'image de départ : Linux minimal + Python 3.11 (version « slim », plus légère)
FROM python:3.11-slim

# 2. Le dossier de travail dans l'image : les commandes suivantes s'exécutent dans /app
WORKDIR /app

# 3. Les bibliothèques AVANT le code : cette étape lente reste en cache tant que
#    requirements-docker.txt ne change pas
COPY requirements-docker.txt .
RUN pip install --no-cache-dir -r requirements-docker.txt

# 4. Le code (change souvent : seule cette couche est reconstruite)
COPY maintai ./maintai
COPY ui ./ui

# 5. Où chercher le modèle et les données : ils arrivent au lancement, par des volumes
ENV MAINTAI_MODELS_DIR=/app/models
ENV MAINTAI_DATA_PATH=/app/data/sensors.csv

# 6. Le port de l'API, et la commande lancée au démarrage du conteneur.
#    --host 0.0.0.0 : écouter sur toutes les adresses, sinon l'API est injoignable depuis le PC
EXPOSE 8000
CMD ["uvicorn", "maintai.api.main:app", "--host", "0.0.0.0", "--port", "8000"]
