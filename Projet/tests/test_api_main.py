"""Tests du point d'entrée (src/api/main.py) : santé, démarrage, CORS.

Aucun vrai modèle n'est chargé : la vision et le RAG sont remplacés par des substituts.
"""

import pytest
from fastapi.testclient import TestClient

from src.api import main
from src.api.routes import analysis


class FakeService:
    """Substitut du service d'analyse : enregistre les appels."""

    def __init__(self) -> None:
        self.warmed = False
        self.closed = False

    def warmup(self) -> None:
        self.warmed = True

    def close(self) -> None:
        self.closed = True


@pytest.fixture
def fake_service(monkeypatch):
    service = FakeService()
    monkeypatch.setattr(main, "get_service", lambda: service)
    return service


@pytest.fixture
def rag_calls(monkeypatch):
    calls = []
    monkeypatch.setattr(main, "rag_warmup", lambda: calls.append("warmup"))
    return calls


def test_health_sans_demarrage():
    # Sans `with`, le démarrage (lifespan) n'a pas lieu : /health doit quand même répondre.
    response = TestClient(main.app).get("/health")
    assert response.status_code == 200
    assert response.json() == {
        "status": "ok",
        "components": {"vision": "not_loaded", "rag": "not_loaded"},
    }


def test_demarrage_charge_vision_et_rag(monkeypatch, fake_service, rag_calls):
    monkeypatch.delenv("SAFETY_SKIP_WARMUP", raising=False)
    with TestClient(main.app) as client:
        body = client.get("/health").json()
    assert body == {"status": "ok", "components": {"vision": "ready", "rag": "ready"}}
    assert fake_service.warmed and rag_calls == ["warmup"]
    assert fake_service.closed  # ressources libérées à l'arrêt


def test_rag_en_erreur_ne_bloque_pas(monkeypatch, fake_service):
    monkeypatch.delenv("SAFETY_SKIP_WARMUP", raising=False)

    def broken():
        raise FileNotFoundError("index absent")

    monkeypatch.setattr(main, "rag_warmup", broken)
    with TestClient(main.app) as client:
        body = client.get("/health").json()
    assert body["status"] == "degraded"
    assert body["components"] == {"vision": "ready", "rag": "error"}


def test_vision_en_erreur_arrete_le_demarrage(monkeypatch, fake_service, rag_calls):
    monkeypatch.delenv("SAFETY_SKIP_WARMUP", raising=False)

    def broken():
        raise RuntimeError("modèle introuvable")

    monkeypatch.setattr(fake_service, "warmup", broken)
    with pytest.raises(RuntimeError):
        with TestClient(main.app):
            pass


def test_skip_warmup(monkeypatch, fake_service, rag_calls):
    monkeypatch.setenv("SAFETY_SKIP_WARMUP", "1")
    with TestClient(main.app) as client:
        body = client.get("/health").json()
    assert body["components"] == {"vision": "not_loaded", "rag": "not_loaded"}
    assert not fake_service.warmed and rag_calls == []


def test_routes_http_des_trois_pistes_presentes():
    # Via le schéma OpenAPI (public) : indépendant de la structure interne de FastAPI.
    paths = TestClient(main.app).get("/openapi.json").json()["paths"]
    assert "/health" in paths
    assert "/api/analysis/image" in paths          # Manal (C2)
    assert "/api/assistant/knowledge" in paths     # Hajar (C5)


def test_websocket_webcam_branche():
    # Le WebSocket n'apparaît pas dans OpenAPI : on s'y connecte (Manal, C4).
    # Une image envoyée avant `start` doit renvoyer l'erreur `not_started` du contrat C4.
    main.app.dependency_overrides[analysis.get_service] = FakeService
    try:
        with TestClient(main.app).websocket_connect("/api/live/ws") as ws:
            ws.send_bytes(b"image")
            assert ws.receive_json()["code"] == "not_started"
    finally:
        main.app.dependency_overrides.clear()


def test_cors_autorise_react():
    response = TestClient(main.app).options(
        "/health",
        headers={"Origin": "http://localhost:5173", "Access-Control-Request-Method": "GET"},
    )
    assert response.headers.get("access-control-allow-origin") == "http://localhost:5173"


def test_cors_refuse_un_autre_site():
    response = TestClient(main.app).options(
        "/health",
        headers={"Origin": "http://site-inconnu.com", "Access-Control-Request-Method": "GET"},
    )
    assert "access-control-allow-origin" not in response.headers


@pytest.mark.parametrize(
    "value, expected",
    [
        ("http://a.com, http://b.com", ["http://a.com", "http://b.com"]),
        ("http://a.com,,", ["http://a.com"]),
    ],
)
def test_cors_origins_depuis_variable(monkeypatch, value, expected):
    monkeypatch.setenv("SAFETY_CORS_ORIGINS", value)
    assert main._cors_origins() == expected
