"""Tests de l'enregistrement en base des objets du pipeline (C2 → C6).

Les objets ne sont pas écrits à la main : une vraie `VisionSession` (code de Manal) tourne avec un
faux analyseur (même principe que tests/test_vision_alerts.py), puis ses résultats, alertes et
résumé sont enregistrés. Cela vérifie la compatibilité réelle C2 ↔ base, avant l'intégration.

Base PostgreSQL temporaire (tests/pg_fixtures.py) : ignorés si PostgreSQL n'est pas joignable.
"""

from __future__ import annotations

import uuid

import numpy as np
import pytest
from pg_fixtures import alembic_config, db, db_url, engine  # noqa: F401  (fixtures pytest)
from sqlalchemy import func, select
from sqlalchemy.orm import sessionmaker

from src.business import recording, zones
from src.business.models import Alert, AnalysisSession, PersonResult
from src.vision.compliance import Zone as VisionZone
from src.vision.pipeline import FrameAnalysis
from src.vision.session import VisionSession

IMAGE = np.full((480, 640, 3), 120, dtype=np.uint8)


def person(track_id, state):
    return {"track_id": track_id, "bbox": [100.0, 50.0, 300.0, 450.0], "person_conf": np.float32(0.9),
            "state": state, "ppe_detected": [{"ppe": "vest", "conf": np.float64(0.81)}],
            "ppe_missing": ["helmet"] if state == "non_compliant" else [],
            "ppe_uncertain": ["helmet"] if state == "uncertain" else [], "reason": "test"}


def candidate(track_id, ppe="helmet"):
    return {"track_id": track_id, "ppe": ppe, "confidence": 0.87, "video_time_s": 0.2, "frame_idx": 1,
            "bbox": [100, 50, 300, 450]}


class FakeAnalyzer:
    def __init__(self, frames):
        self.frames = list(frames)

    def analyze(self, image, time_s=None, frame_idx=0):
        persons, alerts = self.frames.pop(0)
        return FrameAnalysis(persons, [], {}, [], 1.0, alerts)


@pytest.fixture(autouse=True)
def own_sessions(db, monkeypatch):
    """Les fonctions appelées sans session (comme le pipeline) travaillent dans la base de test."""
    factory = sessionmaker(bind=db.connection(), join_transaction_mode="create_savepoint", expire_on_commit=False)
    monkeypatch.setattr(recording, "session_factory", lambda: factory)
    monkeypatch.setattr(zones, "session_factory", lambda: factory)


def video_session(tmp_path, zone_id="chantier"):
    """Une vraie VisionSession sur la zone lue en base, comme le fera le pipeline (C3)."""
    zone = VisionZone.from_dict(zones.get_zone(zone_id, active_only=True))
    frames = [
        ([person(1, "non_compliant"), person(2, "compliant")], []),
        ([person(1, "non_compliant"), person(2, "compliant")], [candidate(1, "helmet")]),
        ([person(1, "compliant"), person(2, "uncertain")], []),
    ]
    return VisionSession(zone, "video", analyzer=FakeAnalyzer(frames), evidence_dir=tmp_path)


def count(db, model, session_id):
    return db.scalar(select(func.count()).select_from(model).where(model.session_id == uuid.UUID(session_id)))


# --- Parcours complet d'une vidéo ---------------------------------------------------------------


def test_video_enregistree_de_bout_en_bout(db, tmp_path):
    session = video_session(tmp_path)
    recording.start_session(session.session_id, "video", session.zone.zone_id, session.started_at)
    for i, t in enumerate([0.0, 0.2, 0.4]):
        out = session.process(IMAGE, t, i)
        if out.stored:
            recording.record_results(out.results)
        for alert in out.alerts:
            assert recording.record_alert(alert) is True
    recording.finish_session(session.finish())

    row = db.get(AnalysisSession, uuid.UUID(session.session_id))
    assert row.status == "done" and row.error is None and row.ended_at >= row.started_at
    assert row.zone_rules == {"zone_id": "chantier", "name": "Chantier - gros oeuvre",
                              "required_ppe": ["helmet", "vest"], "conf_threshold": 0.4,
                              "persistence_s": 2.0, "cooldown_s": 60.0}
    assert (row.n_frames, row.n_persons, row.n_compliant, row.n_non_compliant, row.n_uncertain, row.n_alerts) \
        == (3, 2, 1, 1, 0, 1)
    assert count(db, PersonResult, session.session_id) == 6
    alert = db.scalars(select(Alert)).one()
    assert (alert.status, alert.ppe, alert.track_id, alert.zone_id) == ("pending", "helmet", 1, "chantier")
    assert alert.evidence_path == session.alerts[0]["evidence_path"]
    assert alert.timestamp.tzinfo is not None


def test_image_enregistree_en_une_transaction(db, tmp_path):
    zone = VisionZone.from_dict(zones.get_zone("chantier", active_only=True))
    session = VisionSession(zone, "image", evidence_dir=tmp_path,
                            analyzer=FakeAnalyzer([([person(1, "non_compliant")], [candidate(1)])]))
    session.process(IMAGE, None, 0)
    summary = session.finish()
    recording.record_image_analysis(summary, session.results, session.alerts)   # = réponse de /api/analysis/image
    row = db.get(AnalysisSession, uuid.UUID(session.session_id))
    assert (row.source_type, row.status, row.n_alerts) == ("image", "done", 1)
    assert count(db, PersonResult, session.session_id) == 1 and count(db, Alert, session.session_id) == 1


def test_image_rien_n_est_enregistre_si_une_alerte_est_invalide(db, tmp_path):
    zone = VisionZone.from_dict(zones.get_zone("chantier", active_only=True))
    session = VisionSession(zone, "image", evidence_dir=tmp_path,
                            analyzer=FakeAnalyzer([([person(1, "non_compliant")], [candidate(1)])]))
    session.process(IMAGE, None, 0)
    bad = {**session.alerts[0], "zone_id": "entrepot"}
    with pytest.raises(ValueError, match="zone de l'alerte"):
        recording.record_image_analysis(session.finish(), session.results, [bad])
    assert db.get(AnalysisSession, uuid.UUID(session.session_id)) is None   # tout ou rien


# --- Règles -------------------------------------------------------------------------------------


def test_regles_figees_au_demarrage(db, tmp_path):
    session = video_session(tmp_path)
    recording.start_session(session.session_id, "video", "chantier", session.started_at)
    db.get(zones.Zone, "chantier").conf_threshold = 0.6          # l'admin modifie la zone ensuite
    db.flush()
    assert db.get(AnalysisSession, uuid.UUID(session.session_id)).zone_rules["conf_threshold"] == 0.4


def test_zone_inconnue_ou_inactive_refusee(db):
    with pytest.raises(zones.ZoneNotFound):
        recording.start_session(uuid.uuid4(), "video", "inconnue", "2026-12-23T10:00:00.000Z")
    db.get(zones.Zone, "entrepot").active = False
    db.flush()
    with pytest.raises(zones.ZoneNotFound):
        recording.start_session(uuid.uuid4(), "video", "entrepot", "2026-12-23T10:00:00.000Z")


def test_appels_repetes_sans_doublon(db, tmp_path):
    session = video_session(tmp_path)
    for _ in range(2):
        recording.start_session(session.session_id, "video", "chantier", session.started_at)
    session.process(IMAGE, 0.0, 0)
    out = session.process(IMAGE, 0.2, 1)
    alert = out.alerts[0]
    assert recording.record_alert(alert) is True
    assert recording.record_alert(alert) is False                  # même alert_id : ignorée
    assert count(db, Alert, session.session_id) == 1
    assert db.scalar(select(func.count()).select_from(AnalysisSession)) == 1


def test_session_inconnue(db, tmp_path):
    session = video_session(tmp_path)
    out = session.process(IMAGE, 0.0, 0)
    with pytest.raises(recording.SessionNotFound):
        recording.record_results(out.results)
    with pytest.raises(recording.SessionNotFound):
        recording.finish_session(session.finish())


def test_alerte_deja_validee_refusee(db, tmp_path):
    session = video_session(tmp_path)
    recording.start_session(session.session_id, "video", "chantier", session.started_at)
    session.process(IMAGE, 0.0, 0)
    alert = session.process(IMAGE, 0.2, 1).alerts[0]
    with pytest.raises(ValueError, match="pending"):
        recording.record_alert({**alert, "status": "confirmed"})


def test_echec_de_l_analyse(db, tmp_path):
    session = video_session(tmp_path)
    recording.start_session(session.session_id, "video", "chantier", session.started_at)
    recording.fail_session(session.session_id, "Vidéo illisible")
    row = db.get(AnalysisSession, uuid.UUID(session.session_id))
    assert (row.status, row.error) == ("failed", "Vidéo illisible") and row.ended_at is not None


def test_dates_c2_converties_en_utc():
    parsed = recording.parse_time("2026-12-14T10:32:05.120Z")
    assert parsed.utcoffset().total_seconds() == 0 and parsed.microsecond == 120000
