"""Tests des alertes C2, des images justificatives et de la session d'analyse."""

import re

import cv2
import numpy as np
import pytest

from src.vision.alerts import build_alert, utc_now
from src.vision.compliance import Zone
from src.vision.pipeline import FrameAnalysis
from src.vision.session import VisionSession

CHANTIER = Zone("chantier", "Chantier", ("helmet", "vest"), 0.40, 2.0, 60)
IMAGE = np.full((480, 640, 3), 120, dtype=np.uint8)
ISO_UTC = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}\.\d{3}Z$")

ALERT_FIELDS = {"alert_id", "session_id", "zone_id", "track_id", "ppe", "confidence", "timestamp",
                "frame_idx", "video_time_s", "evidence_path", "status"}
RESULT_FIELDS = {"session_id", "frame_idx", "timestamp", "video_time_s", "track_id", "bbox", "person_conf",
                 "state", "ppe_detected", "ppe_missing", "ppe_uncertain", "reason"}
SUMMARY_FIELDS = {"session_id", "source_type", "zone_id", "started_at", "ended_at", "n_frames", "n_persons",
                  "n_compliant", "n_non_compliant", "n_uncertain", "n_alerts"}


def candidate(track_id=1, ppe="helmet"):
    return {"track_id": track_id, "ppe": ppe, "confidence": 0.87, "video_time_s": 2.0, "frame_idx": 10,
            "bbox": [100, 50, 300, 450]}


def person_result(track_id, state):
    return {"track_id": track_id, "bbox": [100, 50, 300, 450], "person_conf": 0.9, "state": state,
            "ppe_detected": [], "ppe_missing": ["helmet"] if state == "non_compliant" else [],
            "ppe_uncertain": ["helmet"] if state == "uncertain" else [], "reason": "test"}


class FakeAnalyzer:
    """Renvoie à chaque frame les personnes et alertes candidates prévues."""

    def __init__(self, frames):
        self.frames = list(frames)

    def analyze(self, image, time_s=None, frame_idx=0):
        persons, alerts = self.frames.pop(0)
        return FrameAnalysis(persons, [], {}, [], 1.0, alerts)


def test_utc_now_format():
    assert ISO_UTC.match(utc_now())


def test_build_alert_has_c2_fields_and_writes_evidence(tmp_path):
    alert = build_alert(candidate(), IMAGE, "sess-1", CHANTIER, evidence_dir=tmp_path)
    assert set(alert) == ALERT_FIELDS
    assert alert["status"] == "pending" and alert["zone_id"] == "chantier" and alert["ppe"] == "helmet"
    assert ISO_UTC.match(alert["timestamp"])
    saved = cv2.imread(alert["evidence_path"])
    assert saved is not None and saved.shape == IMAGE.shape
    assert not np.array_equal(saved, IMAGE)  # l'image est annotée
    assert alert["evidence_path"].endswith(f"sess-1/{alert['alert_id']}.jpg")


def test_large_evidence_image_is_downscaled(tmp_path):
    big = np.zeros((3000, 4000, 3), dtype=np.uint8)
    alert = build_alert(candidate(), big, "s", CHANTIER, evidence_dir=tmp_path)
    assert max(cv2.imread(alert["evidence_path"]).shape[:2]) == 1280


def test_session_produces_c2_results_alerts_and_summary(tmp_path):
    frames = [
        ([person_result(1, "non_compliant"), person_result(2, "compliant")], []),
        ([person_result(1, "non_compliant"), person_result(2, "compliant")], [candidate(1, "helmet")]),
        ([person_result(1, "compliant"), person_result(2, "uncertain")], []),
        ([person_result(2, "compliant"), person_result(3, "uncertain")], []),
    ]
    session = VisionSession(CHANTIER, "video", analyzer=FakeAnalyzer(frames), evidence_dir=tmp_path)
    out = [session.process(IMAGE, t, i) for i, t in enumerate([0.0, 0.2, 0.4, 0.6])]

    assert set(out[0].results[0]) == RESULT_FIELDS
    assert out[0].results[0]["session_id"] == session.session_id
    assert len(out[1].alerts) == 1 and set(out[1].alerts[0]) == ALERT_FIELDS

    summary = session.finish()
    assert set(summary) == SUMMARY_FIELDS
    # Person 1 : alerte → non conforme, même si conforme à la fin ; Person 2 : plutôt conforme ; Person 3 : incertaine
    assert summary["n_persons"] == 3
    assert (summary["n_compliant"], summary["n_non_compliant"], summary["n_uncertain"]) == (1, 1, 1)
    assert summary["n_alerts"] == 1 and summary["n_frames"] == 4 and summary["ended_at"]


def test_session_keeps_about_five_results_per_second(tmp_path):
    frames = [([person_result(1, "compliant")], [])] * 20
    session = VisionSession(CHANTIER, "webcam", analyzer=FakeAnalyzer(frames), evidence_dir=tmp_path)
    for i in range(20):  # 20 frames en 1 s (20 img/s)
        session.process(IMAGE, i / 20, i)
    assert len(session.results) == 5


def test_session_keeps_every_frame_at_exactly_five_per_second(tmp_path):
    frames = [([person_result(1, "compliant")], [])] * 20
    session = VisionSession(CHANTIER, "video", analyzer=FakeAnalyzer(frames), evidence_dir=tmp_path)
    for i in range(20):  # vidéo à 25 img/s, une frame sur 5 : time_s = 0.0, 0.2, 0.4…
        session.process(IMAGE, i * 5 / 25, i * 5)
    assert len(session.results) == 20


def test_unknown_source_type_is_rejected():
    with pytest.raises(ValueError):
        VisionSession(CHANTIER, "camera", analyzer=FakeAnalyzer([]))
