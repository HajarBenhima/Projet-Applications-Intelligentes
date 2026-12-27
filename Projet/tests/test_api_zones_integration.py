"""Intégration des zones (C3) : l'analyse lit la zone dans la base à chaque nouvelle analyse.

La base est remplacée par un dictionnaire : `src.business.zones.get_zone` est simulée,
avec les mêmes erreurs que la vraie fonction (ZoneNotFound, base arrêtée).
"""

import cv2
import pytest

pytest.importorskip("sqlalchemy")  # module métier (Firdaous) : `pip install -r requirements.txt`

from fastapi import FastAPI  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy.exc import OperationalError  # noqa: E402

from src.api.routes import live  # noqa: E402
from src.api.routes.analysis import AnalysisService, Components, get_service, router  # noqa: E402
from src.business import zones as business_zones  # noqa: E402
from src.business.zones import ZoneNotFound  # noqa: E402
from tests.test_api_analysis import IMAGE, FakePersons, FakePPE  # noqa: E402

JPEG = cv2.imencode(".jpg", IMAGE)[1].tobytes()


def c3(zone_id, required_ppe, active=True):
    return {"zone_id": zone_id, "name": zone_id.capitalize(), "required_ppe": required_ppe,
            "conf_threshold": 0.40, "persistence_s": 2.0, "cooldown_s": 60.0, "active": active,
            "updated_at": "2026-12-27T10:00:00.000Z", "updated_by": "admin1"}


class FakeDatabase:
    """Les zones « en base », modifiables pendant le test comme le ferait l'administrateur."""

    def __init__(self):
        self.zones = {"chantier": c3("chantier", ["helmet", "vest"]), "entrepot": c3("entrepot", ["vest"]),
                      "fermee": c3("fermee", ["vest"], active=False)}
        self.down = False
        self.reads = 0

    def get_zone(self, zone_id, active_only=False, db=None):
        self.reads += 1
        if self.down:
            raise OperationalError("SELECT", {}, Exception("connexion refusée"))
        if zone_id not in self.zones:
            raise ZoneNotFound(zone_id)
        if active_only and not self.zones[zone_id]["active"]:
            raise ZoneNotFound(zone_id, inactive=True)
        return dict(self.zones[zone_id])


@pytest.fixture
def database(monkeypatch):
    fake = FakeDatabase()
    monkeypatch.setattr(business_zones, "get_zone", fake.get_zone)
    return fake


@pytest.fixture
def client(tmp_path, database):
    service = AnalysisService(None, lambda: Components(FakePersons(), FakePersons(), FakePPE(), FakePersons()),
                              evidence_dir=tmp_path / "evidence")  # None : zones lues dans la base
    app = FastAPI()
    app.include_router(router)
    app.include_router(live.router)
    app.dependency_overrides[get_service] = lambda: service
    yield TestClient(app)
    service.close()


def analyse(client, zone_id):
    return client.post("/api/analysis/image", files={"file": ("photo.jpg", JPEG, "image/jpeg")},
                       data={"zone_id": zone_id})


def test_two_zones_from_the_database_give_different_results(client):
    """Même image (gilet, pas de casque) : non conforme au chantier, conforme à l'entrepôt."""
    chantier, entrepot = analyse(client, "chantier").json(), analyse(client, "entrepot").json()
    assert chantier["summary"]["n_non_compliant"] == 1 and chantier["results"][0]["ppe_missing"] == ["helmet"]
    assert entrepot["summary"]["n_compliant"] == 1 and entrepot["alerts"] == []


def test_zone_change_counts_from_the_next_analysis_without_restart(client, database):
    assert analyse(client, "entrepot").json()["summary"]["n_compliant"] == 1
    database.zones["entrepot"]["required_ppe"] = ["helmet", "vest"]  # l'administrateur ajoute le casque
    body = analyse(client, "entrepot").json()
    assert body["summary"]["n_non_compliant"] == 1 and [a["ppe"] for a in body["alerts"]] == ["helmet"]
    assert database.reads == 2  # une lecture par analyse


def test_unknown_or_inactive_zone_is_404(client):
    assert analyse(client, "parking").status_code == 404
    r = analyse(client, "fermee")
    assert r.status_code == 404 and "inactive" in r.json()["detail"]


def test_webcam_reads_the_zone_in_the_database(client, database):
    with client.websocket_connect("/api/live/ws") as ws:
        ws.send_json({"type": "start", "zone_id": "fermee"})
        assert ws.receive_json()["code"] == "unknown_zone"

        database.down = True  # PostgreSQL arrêté : erreur claire, la connexion reste ouverte
        ws.send_json({"type": "start", "zone_id": "chantier"})
        assert ws.receive_json()["code"] == "zones_unavailable"

        database.down = False
        ws.send_json({"type": "start", "zone_id": "chantier"})
        started = ws.receive_json()
        assert started["type"] == "session_started" and started["required_ppe"] == ["helmet", "vest"]
        ws.send_json({"type": "stop"})
        assert ws.receive_json()["type"] == "session_ended"
