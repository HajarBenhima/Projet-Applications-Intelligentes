"""Point d'entrée de l'application Safety : un backend FastAPI unique (CDC §7).

Lancement (depuis le dossier Projet/, obligatoire : les zones et les images
justificatives sont lues et écrites en chemins relatifs) :

    uvicorn src.api.main:app --reload            # http://127.0.0.1:8000/docs

Variables d'environnement (facultatives) :
    SAFETY_SKIP_WARMUP=1     ne précharge pas les modèles (développement du métier) ;
                             ils seront chargés à la première requête qui en a besoin
    SAFETY_CORS_ORIGINS      origines autorisées pour React, séparées par des virgules
                             (défaut : http://localhost:5173,http://127.0.0.1:5173)

Zone partagée : chaque piste ajoute ses routeurs dans son bloc, sans toucher aux autres.
"""

from __future__ import annotations

import logging
import os
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

# --- Piste Manal : analyse image/vidéo (C2) et webcam en direct (C4) ---
from src.api.routes.analysis import get_service, router as analysis_router
from src.api.routes.live import router as live_router

# --- Piste Hajar : assistant documentaire RAG (C5) ---
from src.assistant.rag.answer import warmup as rag_warmup
from src.assistant.rag.api import router as knowledge_router

# --- Piste Firdaous : métier (zones C3, sessions, alertes, validation, statistiques, Data Assistant) ---
# from src.api.routes.zones import router as zones_router          (à venir)

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s : %(message)s")
log = logging.getLogger("safety")

DEFAULT_CORS = "http://localhost:5173,http://127.0.0.1:5173"


def _flag(name: str) -> bool:
    return os.getenv(name, "").strip().lower() in {"1", "true", "yes"}


def _cors_origins() -> list[str]:
    return [o.strip() for o in os.getenv("SAFETY_CORS_ORIGINS", DEFAULT_CORS).split(",") if o.strip()]


def _initial_components() -> dict[str, str]:
    return {"vision": "not_loaded", "rag": "not_loaded"}


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Charge les modèles une seule fois au démarrage, libère les ressources à l'arrêt."""
    app.state.components = _initial_components()

    if _flag("SAFETY_SKIP_WARMUP"):
        log.warning("SAFETY_SKIP_WARMUP=1 : modèles non préchargés (chargés à la première requête)")
    else:
        # Sans la vision, l'application n'a pas de sens : une erreur ici arrête le démarrage.
        log.info("Chargement des modèles de vision…")
        get_service().warmup()
        app.state.components["vision"] = "ready"

        # Sans le RAG, le reste doit rester utilisable : on signale l'erreur sans bloquer.
        log.info("Chargement de l'index RAG (~20 s)…")
        try:
            rag_warmup()
            app.state.components["rag"] = "ready"
        except Exception:
            app.state.components["rag"] = "error"
            log.exception("RAG indisponible : construire l'index avec "
                          "`python -m training.reproduce --steps rag`")

    log.info("Safety prêt : %s", app.state.components)
    yield

    get_service().close()


app = FastAPI(title="Safety — surveillance des EPI", version="0.1.0", lifespan=lifespan)
app.state.components = _initial_components()  # valeur sûre même si le démarrage n'a pas eu lieu (tests)

app.add_middleware(
    CORSMiddleware,
    allow_origins=_cors_origins(),
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# --- Routeurs (un bloc par piste) ---
app.include_router(analysis_router)   # Manal : /api/analysis/*
app.include_router(live_router)       # Manal : /api/live/ws
app.include_router(knowledge_router)  # Hajar : /api/assistant/knowledge
# app.include_router(zones_router)    # Firdaous : /api/zones (à venir)


@app.get("/health", tags=["system"])
def health() -> dict:
    """Le serveur répond. `status` vaut `degraded` si un composant est en erreur."""
    components = dict(app.state.components)
    status = "degraded" if "error" in components.values() else "ok"
    return {"status": status, "components": components}
