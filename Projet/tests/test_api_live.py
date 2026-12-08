"""Tests du WebSocket webcam (C4) avec des détecteurs fictifs et une horloge simulée."""

import cv2
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from src.api.routes import live
from src.api.routes.analysis import AnalysisService, Components, get_service, router as analysis_router
from tests.test_api_analysis import IMAGE, ZONES, FakePersons, FakePPE

FRAME_FIELDS = {"type", "frame_idx", "video_time_s", "fps", "persons", "ppe_boxes"}
PERSON_FIELDS = {"track_id", "label", "bbox", "state", "ppe_detected", "ppe_missing", "ppe_uncertain", "reason"}
JPEG = cv2.imencode(".jpg", IMAGE)[1].tobytes()


class Clock:
    def __init__(self):
        self.now = 1000.0

    def __call__(self):
        return self.now


@pytest.fixture
def clock(monkeypatch):
    c = Clock()
    monkeypatch.setattr(live.LiveSession, "clock", staticmethod(c))
    return c


@pytest.fixture
def service(tmp_path):
    svc = AnalysisService(ZONES, lambda: Components(FakePersons(), FakePersons(), FakePPE(), FakePersons()),
                          evidence_dir=tmp_path / "evidence")
    yield svc
    svc.close()


@pytest.fixture
def client(service):
    app = FastAPI()
    app.include_router(analysis_router)
    app.include_router(live.router)
    app.dependency_overrides[get_service] = lambda: service
    return TestClient(app)


def send_frame(ws):
    """Envoie une image et renvoie (alertes, message frame)."""
    ws.send_bytes(JPEG)
    alerts = []
    while True:
        msg = ws.receive_json()
        if msg["type"] == "frame":
            return alerts, msg
        assert msg["type"] == "alert"
        alerts.append(msg["alert"])


def test_full_webcam_session(client, clock):
    with client.websocket_connect("/api/live/ws") as ws:
        ws.send_json({"type": "start", "zone_id": "chantier"})
        started = ws.receive_json()
        assert started["type"] == "session_started" and started["required_ppe"] == ["helmet", "vest"]
        sid = started["session_id"]

        all_alerts, first_alert_frame = [], None
        for i in range(16):  # 5 img/s pendant 3 s
            clock.now += 0.2
            alerts, frame = send_frame(ws)
            if alerts and first_alert_frame is None:
                first_alert_frame = frame
            all_alerts += alerts

        assert set(frame) == FRAME_FIELDS and frame["frame_idx"] == 15
        person = frame["persons"][0]
        assert set(person) == PERSON_FIELDS and person["label"] == "Person 1"
        assert person["state"] == "non_compliant" and person["ppe_missing"] == ["helmet"]
        assert [b["class"] for b in frame["ppe_boxes"]] == ["vest"]
        assert frame["fps"] == pytest.approx(5.0)

        # Casque absent, persistance 2 s : une seule alerte, envoyée avant le message frame
        assert [a["ppe"] for a in all_alerts] == ["helmet"]
        assert 2.0 <= first_alert_frame["video_time_s"] <= 2.4

        ws.send_json({"type": "stop"})
        ended = ws.receive_json()
        assert ended["type"] == "session_ended"
        assert ended["summary"]["source_type"] == "webcam" and ended["summary"]["n_alerts"] == 1

    # La session webcam reste consultable par l'API d'analyse
    body = client.get(f"/api/analysis/{sid}").json()
    assert body["status"] == "done" and len(body["alerts"]) == 1


def test_errors(client, clock):
    with client.websocket_connect("/api/live/ws") as ws:
        ws.send_bytes(JPEG)
        assert ws.receive_json()["code"] == "not_started"
        ws.send_json({"type": "start", "zone_id": "parking"})
        assert ws.receive_json()["code"] == "unknown_zone"
        ws.send_text("pas du json")
        assert ws.receive_json()["code"] == "bad_message"
        ws.send_json({"type": "start", "zone_id": "entrepot"})
        assert ws.receive_json()["type"] == "session_started"
        ws.send_bytes(b"pas une image")
        assert ws.receive_json()["code"] == "bad_image"
        # la session continue après une erreur
        clock.now += 0.2
        alerts, frame = send_frame(ws)
        assert frame["persons"][0]["state"] == "compliant" and alerts == []


def test_only_one_session_at_a_time(client, clock):
    with client.websocket_connect("/api/live/ws") as first:
        first.send_json({"type": "start", "zone_id": "chantier"})
        first.receive_json()
        with client.websocket_connect("/api/live/ws") as second:
            assert second.receive_json()["code"] == "busy"
            with pytest.raises(WebSocketDisconnect):
                second.receive_json()
    # la première connexion fermée, une nouvelle est acceptée
    with client.websocket_connect("/api/live/ws") as third:
        third.send_json({"type": "start", "zone_id": "chantier"})
        assert third.receive_json()["type"] == "session_started"


def test_disconnect_without_stop_closes_session(client, service, clock):
    with client.websocket_connect("/api/live/ws") as ws:
        ws.send_json({"type": "start", "zone_id": "chantier"})
        sid = ws.receive_json()["session_id"]
        clock.now += 0.2
        send_frame(ws)
    body = client.get(f"/api/analysis/{sid}").json()
    assert body["status"] == "done" and body["summary"]["ended_at"] and body["summary"]["n_frames"] == 1
