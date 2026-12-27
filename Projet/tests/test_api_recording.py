"""Enregistrement en base des analyses d'image et de vidéo (C2 → C6), avec un faux module `recording`.

Vérifie l'ordre des appels, l'auteur de la session, et qu'une base en panne n'arrête jamais l'analyse.
"""

from types import SimpleNamespace

import pytest
from fastapi import Depends, FastAPI
from fastapi.testclient import TestClient

from src.api.routes import live
from src.api.routes.analysis import AnalysisService, Components, current_user_id, get_service, router
from tests.test_api_analysis import ZONES, FakePersons, FakePPE, jpeg, wait_done, write_video
from tests.test_api_live import clock, send_frame  # noqa: F401 (clock : fixture d'horloge simulée)


class FakeRecording:
    """Mêmes fonctions que `src.business.recording` ; `broken` : nom de la fonction qui échoue."""

    def __init__(self, broken: str | None = None):
        self.calls: list[tuple[str, tuple, dict]] = []
        self.broken = broken

    def __getattr__(self, name):
        def call(*args, **kwargs):
            self.calls.append((name, args, kwargs))
            if name == self.broken:
                raise ConnectionError("base arrêtée")
        return call

    def names(self):
        return [name for name, _, _ in self.calls]


def make_client(tmp_path, recording, user_id=7, components=None):
    """`components=FakePersons` : ajoute un suivi webcam fictif (comme dans test_api_live)."""
    live_tracker = components() if components else None
    service = AnalysisService(ZONES, lambda: Components(FakePersons(), FakePersons(), FakePPE(), live_tracker),
                              evidence_dir=tmp_path / "evidence", recording=recording)
    app = FastAPI()
    app.include_router(router)
    app.dependency_overrides[get_service] = lambda: service
    app.dependency_overrides[current_user_id] = lambda: user_id
    return TestClient(app), service


@pytest.fixture
def video(tmp_path):
    return write_video(tmp_path / "chantier.mp4", seconds=4.0)


def post_image(client, zone="chantier"):
    return client.post("/api/analysis/image", files={"file": ("photo.jpg", jpeg(), "image/jpeg")},
                       data={"zone_id": zone})


def post_video(client, path):
    with path.open("rb") as f:
        r = client.post("/api/analysis/video", files={"file": ("chantier.mp4", f, "video/mp4")},
                        data={"zone_id": "chantier"})
    assert r.status_code == 202
    return wait_done(client, r.json()["session_id"])


def test_image_is_recorded_in_one_call_with_its_author(tmp_path):
    rec = FakeRecording()
    client, service = make_client(tmp_path, rec)
    body = post_image(client).json()
    service.close()

    [(name, (summary, results, alerts), kwargs)] = rec.calls
    assert name == "record_image_analysis" and kwargs == {"created_by": 7}
    assert summary == body["summary"] and results == body["results"] and alerts == body["alerts"]
    assert [a["status"] for a in alerts] == ["pending"]


def test_video_records_session_alerts_and_summary_only(tmp_path, video):
    rec = FakeRecording()
    client, service = make_client(tmp_path, rec)
    body = post_video(client, video)
    service.close()

    # pas de résultats image par image (choix validé avec Firdaous : le dashboard lit résumés et alertes)
    assert rec.names() == ["start_session", "record_alert", "finish_session"]
    start_args, start_kwargs = rec.calls[0][1], rec.calls[0][2]
    assert start_args[:3] == (body["session_id"], "video", "chantier") and start_kwargs == {"created_by": 7}
    assert rec.calls[1][1][0] == body["alerts"][0]
    assert rec.calls[-1][1][0] == body["summary"]


def test_database_down_never_stops_the_image_analysis(tmp_path):
    rec = FakeRecording(broken="record_image_analysis")
    client, service = make_client(tmp_path, rec)
    r = post_image(client)
    service.close()
    assert r.status_code == 200 and len(r.json()["alerts"]) == 1


def test_alert_that_failed_is_retried_at_the_end(tmp_path, video):
    rec = FakeRecording(broken="record_alert")
    client, service = make_client(tmp_path, rec)
    body = post_video(client, video)
    service.close()

    assert body["status"] == "done" and len(body["alerts"]) == 1   # l'analyse va jusqu'au bout
    # échec, nouvel essai à la fin, toujours en échec → session marquée incomplète
    assert rec.names() == ["start_session", "record_alert", "record_alert", "fail_session"]
    assert "1 alerte(s) non enregistrée(s)" in rec.calls[-1][1][1]


def test_database_back_before_the_end_records_everything(tmp_path):
    from src.api.routes.analysis import SessionRecord
    from src.vision.session import VisionSession

    rec = FakeRecording(broken="start_session")
    session = VisionSession(ZONES["chantier"], "video", analyzer=object())
    record = SessionRecord(rec, session, created_by=7)
    record.start()                                  # base arrêtée : la session n'existe pas encore
    record.alerts([{"alert_id": "a1"}])             # alerte gardée, pas envoyée avant la session
    assert rec.names() == ["start_session", "start_session"] and record.pending
    rec.broken = None                               # la base revient
    record.finish({"session_id": session.session_id})
    assert rec.names()[2:] == ["start_session", "record_alert", "finish_session"] and not record.pending


def test_database_down_from_start_to_end_writes_nothing_else(tmp_path, video):
    rec = FakeRecording(broken="start_session")
    client, service = make_client(tmp_path, rec)
    body = post_video(client, video)
    service.close()
    assert body["status"] == "done"
    assert set(rec.names()) == {"start_session"}   # jamais d'alerte envoyée sans sa session


def test_webcam_session_is_recorded(tmp_path, clock):
    rec = FakeRecording()
    client, service = make_client(tmp_path, rec, components=FakePersons)
    client.app.include_router(live.router)
    with client.websocket_connect("/api/live/ws") as ws:
        ws.send_json({"type": "start", "zone_id": "chantier"})
        assert ws.receive_json()["type"] == "session_started"
        alerts = []
        for _ in range(15):  # 3 s simulées à 5 img/s : casque absent plus de 2 s → une alerte
            clock.now += 0.2
            new, _ = send_frame(ws)
            alerts += new
        ws.send_json({"type": "stop"})
        summary = ws.receive_json()["summary"]
    service.close()

    assert len(alerts) == 1
    assert rec.names() == ["start_session", "record_alert", "finish_session"]
    assert rec.calls[0][1][1] == "webcam" and rec.calls[0][2] == {"created_by": 7}
    assert rec.calls[1][1][0] == alerts[0] and rec.calls[2][1][0] == summary


def test_webcam_disconnect_without_stop_still_records_the_summary(tmp_path, clock):
    rec = FakeRecording()
    client, service = make_client(tmp_path, rec, components=FakePersons)
    client.app.include_router(live.router)
    with client.websocket_connect("/api/live/ws") as ws:
        ws.send_json({"type": "start", "zone_id": "chantier"})
        ws.receive_json()
        clock.now += 0.2
        send_frame(ws)
    service.close()
    assert rec.names() == ["start_session", "finish_session"]


def test_fixed_zones_without_recording_write_nothing(tmp_path):
    # outils et tests sans base : AnalysisService(zones) n'enregistre rien
    service = AnalysisService(ZONES, lambda: Components(FakePersons(), FakePersons(), FakePPE()),
                              evidence_dir=tmp_path / "evidence")
    assert service.record(object()).backend is None
    service.close()


def test_author_is_read_from_the_session_cookie(monkeypatch):
    auth = pytest.importorskip("src.business.auth")
    monkeypatch.setenv("SAFETY_SECRET_KEY", "x" * 48)
    token = auth.create_token(SimpleNamespace(id=12))
    app = FastAPI()

    @app.get("/who")
    def who(user_id: int | None = Depends(current_user_id)) -> dict:
        return {"id": user_id}

    client = TestClient(app)
    assert client.get("/who").json() == {"id": None}
    client.cookies.set(auth.COOKIE_NAME, token)
    assert client.get("/who").json() == {"id": 12}
