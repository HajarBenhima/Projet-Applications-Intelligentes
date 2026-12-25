"""Point d'entrée de l'application Safety : un backend FastAPI unique (CDC §7).

Lancement (depuis le dossier Projet/, obligatoire : les zones et les images
justificatives sont lues et écrites en chemins relatifs) :

    uvicorn src.api.main:app --reload            # http://127.0.0.1:8000/docs

Variables d'environnement (facultatives) :
    SAFETY_SKIP_WARMUP=1     ne précharge pas les modèles (développement du métier) ;
                             ils seront chargés à la première requête qui en a besoin
    SAFETY_CORS_ORIGINS      origines autorisées pour React, séparées par des virgules
                             (défaut : http://localhost:5173,http://127.0.0.1:5173)

Variables obligatoires pour la connexion (voir .env.example et docs/auth.md) :
    DATABASE_URL, SAFETY_SECRET_KEY

Zone partagée : chaque piste ajoute ses routeurs dans son bloc, sans toucher aux autres.
"""

from __future__ import annotations

import logging
import os
from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy import text
from sqlalchemy.exc import OperationalError

# --- Piste Manal : analyse image/vidéo (C2) et webcam en direct (C4) ---
from src.api.routes.analysis import get_service, router as analysis_router
from src.api.routes.live import router as live_router

# --- Piste Hajar : assistant documentaire RAG (C5) ---
from src.assistant.rag.answer import warmup as rag_warmup
from src.assistant.rag.api import router as knowledge_router

# --- Piste Firdaous : comptes et authentification, puis métier (zones C3, alertes, statistiques…) ---
from src.api.routes.auth import router as auth_router
from src.api.routes.users import router as users_router
from src.api.routes.zones import router as zones_router
from src.api.routes.alerts import router as alerts_router
from src.api.routes.assistant_data import router as data_assistant_router
from src.api.routes.stats import router as stats_router
from src.business.auth import require_hse, secret_key
from src.business.db import get_engine

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s : %(message)s")
log = logging.getLogger("safety")

DEFAULT_CORS = "http://localhost:5173,http://127.0.0.1:5173"


def _flag(name: str) -> bool:
    return os.getenv(name, "").strip().lower() in {"1", "true", "yes"}


def _cors_origins() -> list[str]:
    return [o.strip() for o in os.getenv("SAFETY_CORS_ORIGINS", DEFAULT_CORS).split(",") if o.strip()]


def _initial_components() -> dict[str, str]:
    return {"vision": "not_loaded", "rag": "not_loaded"}


DB_UNAVAILABLE = "Base de données indisponible : vérifier que PostgreSQL tourne (docker compose up -d)."


def database_status() -> str:
    """`ready` si PostgreSQL répond, sinon `error` (base arrêtée, DATABASE_URL absent ou incorrect)."""
    try:
        with get_engine().connect() as conn:
            conn.execute(text("SELECT 1"))
        return "ready"
    except Exception:
        return "error"


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Charge les modèles une seule fois au démarrage, libère les ressources à l'arrêt."""
    app.state.components = _initial_components()

    # Sans clé secrète ni base, personne ne peut se connecter : on le signale dès le démarrage.
    try:
        secret_key()
    except RuntimeError as exc:
        log.error("Connexion impossible : %s", exc)
    database = database_status()
    if database != "ready":
        log.error(DB_UNAVAILABLE)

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

    # La base n'est pas mise dans app.state : /health la revérifie à chaque appel.
    log.info("Safety prêt : %s", {**app.state.components, "database": database})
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
# Les routes d'analyse, de webcam et du RAG sont réservées au responsable HSE (CDC §2).
# La protection est ajoutée ici, à l'inclusion : le code des routeurs n'est pas modifié.
HSE_ONLY = [Depends(require_hse)]
# Ajoutés à la documentation /docs de ces routes (docs/auth.md)
HSE_ERRORS = {
    401: {"description": "Non connecté (cookie de session absent, invalide ou expiré)."},
    403: {"description": "Compte connecté mais pas responsable HSE (un administrateur ne lance pas d'analyse)."},
    503: {"description": "Base de données indisponible (PostgreSQL arrêté)."},
}
app.include_router(analysis_router, dependencies=HSE_ONLY, responses=HSE_ERRORS)   # Manal : /api/analysis/*
app.include_router(live_router, dependencies=HSE_ONLY)                             # Manal : /api/live/ws
app.include_router(knowledge_router, dependencies=HSE_ONLY, responses=HSE_ERRORS)  # Hajar : /api/assistant/knowledge
app.include_router(auth_router)                              # Firdaous : /api/auth/* (connexion)
app.include_router(users_router)                             # Firdaous : /api/users (admin)
app.include_router(zones_router)                             # Firdaous : /api/zones (C3)
app.include_router(alerts_router)                            # Firdaous : /api/alerts (validation, images)
app.include_router(stats_router)                             # Firdaous : /api/stats (dashboard)
app.include_router(data_assistant_router)                    # Firdaous : /api/assistant/data (Data Assistant)


@app.exception_handler(OperationalError)
async def database_unavailable(request: Request, exc: OperationalError) -> JSONResponse:
    """PostgreSQL injoignable : réponse 503 claire au lieu d'une erreur 500 avec traceback."""
    log.error("%s %s : %s (%s)", request.method, request.url.path, DB_UNAVAILABLE, getattr(exc, "orig", exc))
    return JSONResponse(status_code=503, content={"detail": DB_UNAVAILABLE})


@app.get(
    "/health",
    tags=["system"],
    summary="État du serveur",
    description=(
        "Route publique. Indique l'état de chaque composant : `vision` et `rag` (chargés au démarrage), "
        "`database` (PostgreSQL interrogé à chaque appel). `status` vaut `degraded` si l'un d'eux est en erreur."
    ),
    responses={200: {"content": {"application/json": {"example": {
        "status": "ok", "components": {"vision": "ready", "rag": "ready", "database": "ready"}}}}}},
)
def health() -> dict:
    components = {**app.state.components, "database": database_status()}
    status = "degraded" if "error" in components.values() else "ok"
    return {"status": status, "components": components}
