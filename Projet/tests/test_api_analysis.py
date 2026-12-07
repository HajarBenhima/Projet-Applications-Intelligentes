"""Tests des endpoints d'analyse (C2) avec des détecteurs fictifs (sans modèle YOLO)."""

import time

import cv2
import numpy as np
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from src.api.routes.analysis import AnalysisService, Components, get_service, router
from src.vision.compliance import Zone

ZONES = {
    "chantier": Zone("chantier", "Chantier", ("helmet", "vest"), 0.40, 2.0, 60),
    "entrepot": Zone("entrepot", "Entrepôt", ("vest",), 0.40, 3.0, 120),
}
PERSON = {"class": "person", "bbox": [250.0, 120.0, 390.0, 460.0], "conf": 0.9}
VEST = {"class": "vest", "bbox": [265.0, 200.0, 375.0, 330.0], "conf": 0.85}
IMAGE = np.full((480, 640, 3), 120, dtype=np.uint8)


class FakePersons:
    """Une personne au centre de l'image ; `update` imite le suivi (même identifiant)."""

    def detect(self, image):
        return [{**PERSON, "track_id": 1}]

    def update(self, image, time_s=None):
        return [{**PERSON, "track_id": 1}]

    def reset(self):
        pass


class FakePPE:
    """Un gilet, jamais de casque : non conforme en zone chantier, conforme en entrepôt."""

    def detect(self, image):
        return [dict(VEST)]


@pytest.fixture
def service(tmp_path):
    svc = AnalysisService(ZONES, lambda: Components(FakePersons(), FakePersons(), FakePPE()),
                          evidence_dir=tmp_path / "evidence")
    yield svc
    svc.close()


@pytest.fixture
def client(service):
    app = FastAPI()
    app.include_router(router)
    app.dependency_overrides[get_service] = lambda: service
    return TestClient(app)


def jpeg(image=IMAGE) -> bytes:
    return cv2.imencode(".jpg", image)[1].tobytes()


def write_video(path, seconds=4.0, fps=25):
    writer = cv2.VideoWriter(str(path), cv2.VideoWriter_fourcc(*"mp4v"), fps, (640, 480))
    for _ in range(int(seconds * fps)):
        writer.write(IMAGE)
    writer.release()
    return path


def wait_done(client, session_id, timeout=30.0):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        body = client.get(f"/api/analysis/{session_id}").json()
        if body["status"] != "processing":
            return body
        time.sleep(0.05)
    raise TimeoutError(session_id)


def test_image_analysis_returns_summary_results_and_alerts(client):
    r = client.post("/api/analysis/image", files={"file": ("photo.jpg", jpeg(), "image/jpeg")},
                    data={"zone_id": "chantier"})
    assert r.status_code == 200
    body = r.json()
    assert set(body) == {"summary", "results", "alerts"}
    assert body["summary"]["source_type"] == "image" and body["summary"]["n_non_compliant"] == 1
    assert body["results"][0]["ppe_missing"] == ["helmet"]
    assert [a["ppe"] for a in body["alerts"]] == ["helmet"]

    # La session image reste consultable
    sid = body["summary"]["session_id"]
    got = client.get(f"/api/analysis/{sid}").json()
    assert got["status"] == "done" and got["progress"] == 1.0 and len(got["alerts"]) == 1


def test_image_compliant_in_other_zone(client):
    r = client.post("/api/analysis/image", files={"file": ("photo.png", cv2.imencode(".png", IMAGE)[1].tobytes(),
                                                           "image/png")}, data={"zone_id": "entrepot"})
    assert r.status_code == 200
    assert r.json()["summary"]["n_compliant"] == 1 and r.json()["alerts"] == []


def test_unknown_zone_is_404(client):
    r = client.post("/api/analysis/image", files={"file": ("photo.jpg", jpeg(), "image/jpeg")},
                    data={"zone_id": "parking"})
    assert r.status_code == 404


@pytest.mark.parametrize("name, content, mime", [
    ("notes.txt", b"bonjour", "text/plain"),
    ("photo.gif", b"GIF89a", "image/gif"),
    ("photo.jpg", b"pas une image", "image/jpeg"),
])
def test_unsupported_image_is_415(client, name, content, mime):
    r = client.post("/api/analysis/image", files={"file": (name, content, mime)}, data={"zone_id": "chantier"})
    assert r.status_code == 415


def test_unknown_session_is_404(client):
    assert client.get("/api/analysis/inconnue").status_code == 404
    assert client.get("/api/analysis/inconnue/results").status_code == 404


def test_video_is_processed_in_background(client, tmp_path):
    video = write_video(tmp_path / "test.mp4")
    with open(video, "rb") as f:
        r = client.post("/api/analysis/video", files={"file": ("test.mp4", f, "video/mp4")},
                        data={"zone_id": "chantier"})
    assert r.status_code == 202
    sid = r.json()["session_id"]
    assert r.json()["status"] == "processing"

    body = wait_done(client, sid)
    assert body["status"] == "done" and body["progress"] == 1.0
    summary = body["summary"]
    assert summary["source_type"] == "video" and summary["ended_at"]
    assert 18 <= summary["n_frames"] <= 21  # 4 s de vidéo à environ 5 img/s
    # Casque absent pendant 4 s, persistance 2 s : une seule alerte
    assert [a["ppe"] for a in body["alerts"]] == ["helmet"]
    assert 2.0 <= body["alerts"][0]["video_time_s"] <= 2.6

    results = client.get(f"/api/analysis/{sid}/results").json()
    assert len(results) == summary["n_frames"]
    assert client.get(f"/api/analysis/{sid}/results", params={"track_id": 1}).json() == results
    assert client.get(f"/api/analysis/{sid}/results", params={"track_id": 2}).json() == []


def test_unsupported_or_broken_video_is_415(client):
    r = client.post("/api/analysis/video", files={"file": ("clip.avi", b"xx", "video/x-msvideo")},
                    data={"zone_id": "chantier"})
    assert r.status_code == 415
    r = client.post("/api/analysis/video", files={"file": ("clip.mp4", b"pas une video", "video/mp4")},
                    data={"zone_id": "chantier"})
    assert r.status_code == 415


def test_failed_video_is_reported(service, tmp_path):
    class Broken(FakePersons):
        def update(self, image, time_s=None):
            raise RuntimeError("modèle indisponible")

    service._components = Components(FakePersons(), Broken(), FakePPE())
    job = service.submit_video(write_video(tmp_path / "v.mp4", seconds=1.0), ZONES["chantier"])
    end = time.monotonic() + 10
    while job.status == "processing" and time.monotonic() < end:
        time.sleep(0.05)
    body = job.to_dict()
    assert body["status"] == "failed" and "modèle indisponible" in body["error"]
    assert not (tmp_path / "v.mp4").exists()  # fichier temporaire supprimé
