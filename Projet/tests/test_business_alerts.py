"""Tests des alertes : liste et filtres, validation (ADR 023), images justificatives et
conservation pour incident (ADR 025), purge.

Les alertes sont enregistrées par `recording` (B2) au format C2, avec de vraies images sur le disque
dans un dossier temporaire. Base PostgreSQL temporaire (tests/pg_fixtures.py) : ignorés si
PostgreSQL n'est pas joignable.
"""

from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient
from pg_fixtures import alembic_config, db, db_url, engine  # noqa: F401  (fixtures pytest)
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError

from src.api import main
from src.api.routes import auth as auth_routes
from src.business import alerts, auth, recording
from src.business import purge_evidence as purge_command
from src.business.db import get_db
from src.business.models import Alert, User

SECRET = "cle-de-test-" + "x" * 40
PASSWORD = "mot-de-passe-test"
NOW = datetime.now(timezone.utc).replace(microsecond=0)
JPEG = b"\xff\xd8\xff\xe0" + b"image-de-test" + b"\xff\xd9"


@pytest.fixture(autouse=True)
def config(monkeypatch, tmp_path):
    monkeypatch.setenv("SAFETY_SECRET_KEY", SECRET)
    monkeypatch.setenv("SAFETY_EVIDENCE_DIR", str(tmp_path / "evidence"))
    monkeypatch.delenv("SAFETY_EVIDENCE_RETENTION_DAYS", raising=False)
    monkeypatch.setattr(auth_routes, "FAILED_LOGIN_DELAY_S", 0)
    gensalt = auth.bcrypt.gensalt
    monkeypatch.setattr(auth.bcrypt, "gensalt", lambda: gensalt(rounds=4))


@pytest.fixture
def users(db):
    made = {}
    for name, role in [("hse1", "hse"), ("admin1", "admin")]:
        made[role] = User(username=name, password_hash=auth.hash_password(PASSWORD), role=role)
    db.add_all(made.values())
    db.flush()
    return made


@pytest.fixture
def client(db):
    main.app.dependency_overrides[get_db] = lambda: db
    try:
        yield TestClient(main.app)
    finally:
        main.app.dependency_overrides.clear()


def login(client, username="hse1"):
    assert client.post("/api/auth/login", json={"username": username, "password": PASSWORD}).status_code == 200


def make_alert(db, tmp_path, zone_id="chantier", ppe="helmet", when=NOW, session_id=None, write_file=True):
    """Enregistre une alerte C2 (comme le pipeline, via `recording`) avec son image sur le disque."""
    session_id = session_id or str(uuid.uuid4())
    recording.start_session(session_id, "video", zone_id, when - timedelta(seconds=10), db=db)
    alert_id = str(uuid.uuid4())
    path = tmp_path / "evidence" / session_id / f"{alert_id}.jpg"
    if write_file:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(JPEG)
    recording.record_alert({
        "alert_id": alert_id, "session_id": session_id, "zone_id": zone_id, "track_id": 2, "ppe": ppe,
        "confidence": 0.86, "timestamp": when.isoformat(), "frame_idx": 139, "video_time_s": 4.63,
        "evidence_path": str(path), "status": "pending",
    }, db=db)
    return alert_id, path


# --- Accès ---------------------------------------------------------------------------------------


def test_alertes_reservees_au_hse(client, users, db, tmp_path):
    alert_id, _ = make_alert(db, tmp_path)
    assert client.get("/api/alerts").status_code == 401
    login(client, "admin1")
    assert client.get("/api/alerts").status_code == 403                       # l'admin ne voit pas les alertes
    assert client.post(f"/api/alerts/{alert_id}/validations", json={"decision": "confirmed"}).status_code == 403
    assert client.get(f"/api/alerts/{alert_id}/evidence").status_code == 403


# --- Liste et filtres ----------------------------------------------------------------------------


def test_liste_filtres_et_pages(client, users, db, tmp_path):
    a1, _ = make_alert(db, tmp_path, "chantier", "helmet", NOW - timedelta(hours=3))
    a2, _ = make_alert(db, tmp_path, "chantier", "vest", NOW - timedelta(hours=2))
    a3, _ = make_alert(db, tmp_path, "entrepot", "vest", NOW - timedelta(hours=1))
    login(client)

    body = client.get("/api/alerts").json()
    assert body["total"] == 3 and [a["alert_id"] for a in body["items"]] == [a3, a2, a1]   # plus récente d'abord
    assert body["items"][0]["person_label"] == "Person 2" and body["items"][0]["status"] == "pending"

    assert [a["alert_id"] for a in client.get("/api/alerts?zone_id=chantier").json()["items"]] == [a2, a1]
    assert client.get("/api/alerts?ppe=helmet").json()["total"] == 1
    start = (NOW - timedelta(hours=2, minutes=30)).isoformat()
    end = (NOW - timedelta(minutes=30)).isoformat()
    assert [a["alert_id"] for a in client.get("/api/alerts", params={"start": start, "end": end}).json()["items"]] == [a3, a2]

    page2 = client.get("/api/alerts?page=2&page_size=2").json()
    assert page2["total"] == 3 and [a["alert_id"] for a in page2["items"]] == [a1]
    assert client.get("/api/alerts?status=confirmed").json()["total"] == 0
    assert client.get("/api/alerts?ppe=gloves").status_code == 422


def test_filtre_sur_l_epi_effectif(client, users, db, tmp_path):
    alert_id, _ = make_alert(db, tmp_path, ppe="helmet")
    login(client)
    client.post(f"/api/alerts/{alert_id}/validations", json={"decision": "corrected", "corrected_ppe": "vest"})
    assert client.get("/api/alerts?ppe=vest").json()["total"] == 1      # l'EPI corrigé compte
    assert client.get("/api/alerts?ppe=helmet").json()["total"] == 0


# --- Détail et validation -------------------------------------------------------------------------


def test_detail(client, users, db, tmp_path):
    alert_id, _ = make_alert(db, tmp_path)
    login(client)
    body = client.get(f"/api/alerts/{alert_id}").json()
    assert body["session"]["zone_rules"]["required_ppe"] == ["helmet", "vest"]
    assert body["validations"] == [] and body["evidence_hold"] is None and body["evidence_available"] is True
    assert client.get(f"/api/alerts/{uuid.uuid4()}").status_code == 404
    assert client.get("/api/alerts/pas-un-uuid").status_code == 404


def test_confirmer_rejeter_puis_historique(client, users, db, tmp_path):
    alert_id, _ = make_alert(db, tmp_path)
    login(client)
    first = client.post(f"/api/alerts/{alert_id}/validations", json={"decision": "confirmed"})
    assert first.status_code == 201 and first.json()["status"] == "confirmed"
    second = client.post(f"/api/alerts/{alert_id}/validations", json={
        "decision": "rejected", "reject_reason": "ppe_worn_not_detected", "comment": "  Casque visible  "}).json()
    assert second["status"] == "rejected"
    history = second["validations"]
    assert [v["decision"] for v in history] == ["confirmed", "rejected"]          # rien n'est effacé
    assert history[1]["validated_by"] == "hse1" and history[1]["comment"] == "Casque visible"


def test_corriger_puis_confirmer(client, users, db, tmp_path):
    alert_id, _ = make_alert(db, tmp_path, ppe="helmet")
    login(client)
    body = client.post(f"/api/alerts/{alert_id}/validations",
                       json={"decision": "corrected", "corrected_ppe": "vest"}).json()
    assert (body["status"], body["ppe"], body["corrected_ppe"], body["effective_ppe"]) == ("corrected", "helmet", "vest", "vest")
    body = client.post(f"/api/alerts/{alert_id}/validations", json={"decision": "confirmed"}).json()
    assert (body["status"], body["corrected_ppe"], body["effective_ppe"]) == ("confirmed", None, "helmet")


@pytest.mark.parametrize(
    "decision",
    [
        {"decision": "rejected"},                                                  # rejet sans motif
        {"decision": "rejected", "reject_reason": "other"},                        # « other » sans commentaire
        {"decision": "rejected", "reject_reason": "other", "comment": "   "},
        {"decision": "rejected", "reject_reason": "il pleuvait"},
        {"decision": "corrected"},                                                 # correction sans EPI
        {"decision": "corrected", "corrected_ppe": "helmet"},                      # même EPI que l'alerte
        {"decision": "corrected", "corrected_ppe": "gloves"},
        {"decision": "confirmed", "reject_reason": "not_a_person"},
        {"decision": "confirmed", "corrected_ppe": "vest"},
        {"decision": "pending"},
        {"decision": "confirmed", "comment": "x" * 1001},
    ],
)
def test_decision_incoherente_refusee(client, users, db, tmp_path, decision):
    alert_id, _ = make_alert(db, tmp_path, ppe="helmet")
    login(client)
    assert client.post(f"/api/alerts/{alert_id}/validations", json=decision).status_code == 422
    assert client.get(f"/api/alerts/{alert_id}").json()["validations"] == []      # rien n'a été enregistré


# --- Image justificative --------------------------------------------------------------------------


def test_image_servie_au_hse_sans_cache(client, users, db, tmp_path):
    alert_id, _ = make_alert(db, tmp_path)
    login(client)
    response = client.get(f"/api/alerts/{alert_id}/evidence")
    assert response.status_code == 200 and response.content == JPEG
    assert response.headers["content-type"] == "image/jpeg"
    assert "no-store" in response.headers["cache-control"]


@pytest.mark.parametrize("target", ["outside", "absolute", "not_jpeg"])
def test_chemin_hors_du_dossier_des_images_refuse(client, users, db, tmp_path, target):
    """Traversée de répertoire : un chemin modifié en base ne doit jamais exposer un autre fichier."""
    secret = tmp_path / ".env"
    secret.write_text("SAFETY_SECRET_KEY=ne-doit-jamais-sortir")
    alert_id, _ = make_alert(db, tmp_path)
    paths = {
        "outside": str(tmp_path / "evidence" / ".." / ".env"),     # ../.env
        "absolute": str(secret),
        "not_jpeg": str(tmp_path / "evidence" / "notes.txt"),
    }
    (tmp_path / "evidence" / "notes.txt").write_text("pas une image")
    db.get(Alert, uuid.UUID(alert_id)).evidence_path = paths[target]
    db.flush()
    login(client)
    response = client.get(f"/api/alerts/{alert_id}/evidence")
    assert response.status_code == 410
    assert b"ne-doit-jamais-sortir" not in response.content and b"pas une image" not in response.content


def test_image_absente_du_disque(client, users, db, tmp_path):
    alert_id, _ = make_alert(db, tmp_path, write_file=False)
    login(client)
    assert client.get(f"/api/alerts/{alert_id}/evidence").status_code == 410


def test_suppression_manuelle_garde_l_alerte(client, users, db, tmp_path):
    alert_id, path = make_alert(db, tmp_path)
    login(client)
    client.post(f"/api/alerts/{alert_id}/validations", json={"decision": "confirmed"})
    assert client.delete(f"/api/alerts/{alert_id}/evidence").status_code == 204
    assert not path.exists()
    body = client.get(f"/api/alerts/{alert_id}").json()
    assert body["evidence_available"] is False and body["evidence_deleted_at"] is not None
    assert body["status"] == "confirmed" and len(body["validations"]) == 1          # l'alerte reste
    assert client.get(f"/api/alerts/{alert_id}/evidence").status_code == 410
    assert client.delete(f"/api/alerts/{alert_id}/evidence").status_code == 204      # sans effet


def test_suppression_ne_touche_jamais_un_fichier_hors_du_dossier(client, users, db, tmp_path):
    secret = tmp_path / "important.jpg"
    secret.write_bytes(JPEG)
    alert_id, _ = make_alert(db, tmp_path)
    db.get(Alert, uuid.UUID(alert_id)).evidence_path = str(secret)
    db.flush()
    login(client)
    client.delete(f"/api/alerts/{alert_id}/evidence")
    assert secret.exists()


# --- Conservation pour incident (ADR 025) ---------------------------------------------------------


def test_conservation_pour_incident(client, users, db, tmp_path):
    alert_id, path = make_alert(db, tmp_path, when=NOW - timedelta(days=400))
    login(client)
    held = client.put(f"/api/alerts/{alert_id}/evidence/hold", json={"reason": "Accident du 22/12, enquête"}).json()
    assert held["evidence_held"] is True
    assert held["evidence_hold"]["reason"] == "Accident du 22/12, enquête" and held["evidence_hold"]["held_by"] == "hse1"

    assert client.delete(f"/api/alerts/{alert_id}/evidence").status_code == 409      # suppression refusée
    assert alerts.purge_evidence(db) == 0 and path.exists()                            # purge ignorée

    released = client.delete(f"/api/alerts/{alert_id}/evidence/hold").json()
    assert released["evidence_held"] is False and released["evidence_hold"]["released_at"] is not None
    assert alerts.purge_evidence(db) == 1 and not path.exists()                        # cycle normal repris


def test_conservation_refusee(client, users, db, tmp_path):
    alert_id, _ = make_alert(db, tmp_path)
    login(client)
    assert client.put(f"/api/alerts/{alert_id}/evidence/hold", json={"reason": "   "}).status_code == 422
    assert client.put(f"/api/alerts/{alert_id}/evidence/hold", json={"reason": ""}).status_code == 422
    client.delete(f"/api/alerts/{alert_id}/evidence")
    assert client.put(f"/api/alerts/{alert_id}/evidence/hold", json={"reason": "trop tard"}).status_code == 410


def test_la_base_refuse_de_supprimer_une_image_conservee(db, users, tmp_path):
    alert_id, _ = make_alert(db, tmp_path)
    alerts.hold_evidence(db, alert_id, users["hse"], "Enquête")
    nested = db.begin_nested()
    with pytest.raises(IntegrityError, match="no_delete_while_held"):
        db.execute(text("UPDATE alerts SET evidence_deleted_at = now() WHERE alert_id = :id"), {"id": alert_id})
    nested.rollback()



def test_conservation_avec_un_compte_a_recharger(db, users, tmp_path):
    # Compte expiré (après un commit dans la même session) : son rechargement ne doit pas enregistrer
    # une alerte à moitié remplie, refusée par la règle de cohérence `hold_fields`.
    alert_id, _ = make_alert(db, tmp_path)
    db.expire(users["hse"])
    held = alerts.hold_evidence(db, alert_id, users["hse"], "Enquête")
    assert held["evidence_held"] is True and held["evidence_hold"]["held_by"] == "hse1"

# --- Purge (durée de conservation) -----------------------------------------------------------------


def test_purge_selon_la_duree(db, tmp_path, monkeypatch):
    old, old_path = make_alert(db, tmp_path, when=NOW - timedelta(days=366))
    recent, recent_path = make_alert(db, tmp_path, when=NOW - timedelta(days=364))
    assert alerts.retention_days() == 365                                     # valeur par défaut
    assert alerts.purge_evidence(db) == 1
    assert not old_path.exists() and recent_path.exists()
    assert db.get(Alert, uuid.UUID(old)).evidence_deleted_at is not None
    assert db.get(Alert, uuid.UUID(recent)).evidence_deleted_at is None

    monkeypatch.setenv("SAFETY_EVIDENCE_RETENTION_DAYS", "30")
    assert alerts.purge_evidence(db) == 1 and not recent_path.exists()       # durée réglable


def test_duree_de_conservation_invalide(monkeypatch):
    monkeypatch.setenv("SAFETY_EVIDENCE_RETENTION_DAYS", "0")
    with pytest.raises(ValueError):
        alerts.retention_days()


def test_commande_de_purge(db, tmp_path, monkeypatch, capsys):
    make_alert(db, tmp_path, when=NOW - timedelta(days=400))
    monkeypatch.setattr(purge_command, "get_engine", lambda: db.connection())
    assert purge_command.main() == 0
    assert "1 image(s) justificative(s) supprimée(s) (conservation : 365 jours)" in capsys.readouterr().out
