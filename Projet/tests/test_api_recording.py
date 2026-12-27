"""Enregistrement en base des analyses d'image et de vidéo (C2 → C6), avec un faux module `recording`.

Vérifie l'ordre des appels, l'auteur de la session, et qu'une base en panne n'arrête jamais l'analyse.
"""

from types import SimpleNamespace

import pytest
from fastapi import Depends, FastAPI
from fastapi.testclient import TestClient

from src.api.routes.analysis import AnalysisService, Components, current_user_id, get_service, router
from tests.test_api_analysis import ZONES, FakePersons, FakePPE, jpeg, wait_done, write_video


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


def make_client(tmp_path, recording, user_id=7):
    service = AnalysisService(ZONES, lambda: Components(FakePersons(), FakePersons(), FakePPE()),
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


def test_video_is_recorded_step_by_step(tmp_path, video):
    rec = FakeRecording()
    client, service = make_client(tmp_path, rec)
    body = post_video(client, video)
    service.close()

    names = rec.names()
    assert names[0] == "start_session" and names[-1] == "finish_session"
    assert names.count("record_alert") == len(body["alerts"]) == 1   # alerte casque, une seule fois
    assert "record_results" in names
    start_args, start_kwargs = rec.calls[0][1], rec.calls[0][2]
    assert start_args[:3] == (body["session_id"], "video", "chantier") and start_kwargs == {"created_by": 7}
    # mêmes résultats en base qu'en mémoire (≈ 5 par seconde de vidéo)
    recorded = [r for name, args, _ in rec.calls if name == "record_results" for r in args[0]]
    assert recorded == client.get(f"/api/analysis/{body['session_id']}/results").json()
    assert rec.calls[-1][1][0] == body["summary"]


def test_database_down_never_stops_the_image_analysis(tmp_path):
    rec = FakeRecording(broken="record_image_analysis")
    client, service = make_client(tmp_path, rec)
    r = post_image(client)
    service.close()
    assert r.status_code == 200 and len(r.json()["alerts"]) == 1


def test_database_down_during_video_marks_the_session_failed(tmp_path, video):
    rec = FakeRecording(broken="record_alert")
    client, service = make_client(tmp_path, rec)
    body = post_video(client, video)
    service.close()

    assert body["status"] == "done" and len(body["alerts"]) == 1   # l'analyse va jusqu'au bout
    names = rec.names()
    after_error = names[names.index("record_alert") + 1:]
    assert after_error == ["fail_session"]                        # plus rien d'autre n'est envoyé
    assert "incomplet" in rec.calls[-1][1][1]


def test_session_not_created_in_database_is_not_continued(tmp_path, video):
    rec = FakeRecording(broken="start_session")
    client, service = make_client(tmp_path, rec)
    body = post_video(client, video)
    service.close()
    assert body["status"] == "done" and rec.names() == ["start_session"]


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
