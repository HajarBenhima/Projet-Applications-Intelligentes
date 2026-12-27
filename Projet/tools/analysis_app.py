"""Serveur de test des endpoints d'analyse (C2) et du WebSocket webcam (C4),
sans base de données ni compte : pour essayer le pipeline vision seul.

Usage (depuis le dossier Projet/) :
    python tools/analysis_app.py            # http://127.0.0.1:8000/docs
    python tools/analysis_app.py --port 8001

- http://127.0.0.1:8000/docs : envoyer une image ou une vidéo et lire les résultats ;
- http://127.0.0.1:8000/live : page de test de la webcam (tools/live_test.html).

Les modèles sont chargés et préparés au démarrage (quelques secondes). Sans base de
données : les zones viennent de `config/zones_dev.yaml` (l'application principale,
elle, les lit dans PostgreSQL).
"""

from __future__ import annotations

import argparse
import sys
from contextlib import asynccontextmanager
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import uvicorn  # noqa: E402
from fastapi import FastAPI  # noqa: E402
from fastapi.responses import FileResponse  # noqa: E402

from src.api.routes.analysis import AnalysisService, get_service, router as analysis_router  # noqa: E402
from src.api.routes.live import router as live_router  # noqa: E402
from src.vision.compliance import load_zones  # noqa: E402

LIVE_PAGE = Path(__file__).with_name("live_test.html")
service = AnalysisService(load_zones())  # zones du fichier YAML, sans base


@asynccontextmanager
async def lifespan(app: FastAPI):
    print("Chargement des modèles…")
    service.warmup()
    print(f"Prêt. Zones (config/zones_dev.yaml) : {', '.join(service.fixed_zones)}")
    yield
    service.close()


app = FastAPI(title="Safety — analyse (test)", lifespan=lifespan)
app.include_router(analysis_router)
app.include_router(live_router)
app.dependency_overrides[get_service] = lambda: service


@app.get("/live", include_in_schema=False)
def live_page() -> FileResponse:
    return FileResponse(LIVE_PAGE)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=8000)
    args = ap.parse_args()
    uvicorn.run(app, host=args.host, port=args.port)


if __name__ == "__main__":
    main()
