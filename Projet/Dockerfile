# Image de l'API Safety (FastAPI + vision + RAG), pour CPU.
# Construction et lancement avec le reste de l'application :
#   docker compose --profile app up -d --build
# Voir docs/mlops.md (section Docker).

FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    HF_HOME=/cache/huggingface \
    YOLO_CONFIG_DIR=/cache/ultralytics

# Bibliothèques système demandées par OpenCV
RUN apt-get update \
    && apt-get install -y --no-install-recommends libgl1 libglib2.0-0 curl \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

# PyTorch en version CPU (évite ~2 Go de bibliothèques CUDA), puis les dépendances du projet
RUN pip install --index-url https://download.pytorch.org/whl/cpu torch torchvision
COPY requirements.txt .
RUN pip install -r requirements.txt

# Code et configuration
COPY alembic.ini ./
COPY config ./config
COPY src ./src
COPY models/ppe_best.pt ./models/ppe_best.pt

# Modèle des personnes (YOLO11n COCO) et exports OpenVINO préparés à la construction :
# le conteneur démarre sans téléchargement ni conversion des modèles de vision.
RUN python -c "from src.vision.detector import load_model, load_yolo; load_model(); load_yolo('models/ppe_best.pt')"

# Utilisateur sans droits d'administration
RUN useradd --create-home --uid 1000 safety \
    && mkdir -p /app/data /cache \
    && chown -R safety:safety /app /cache
USER safety

EXPOSE 8000

HEALTHCHECK --interval=15s --timeout=5s --start-period=600s --retries=5 \
    CMD curl -fsS http://127.0.0.1:8000/health || exit 1

# Migrations de la base, compte administrateur (ne change rien s'il existe), puis serveur
CMD ["sh", "-c", "alembic upgrade head && python -m src.business.create_admin && uvicorn src.api.main:app --host 0.0.0.0 --port 8000"]
