"""Tests des zones (contrat C3) : fonctions pour le pipeline et routes /api/zones.

Base PostgreSQL temporaire (tests/pg_fixtures.py) : ignorés si PostgreSQL n'est pas joignable.
"""

from __future__ import annotations

import uuid
from datetime import datetime, timezone

import pytest
from fastapi.testclient import TestClient
from pg_fixtures import alembic_config, db, db_url, engine  # noqa: F401  (fixtures pytest)
from sqlalchemy.orm import sessionmaker

from src.api import main
from src.api.routes import auth as auth_routes
from src.business import auth, zones
from src.business.db import get_db
from src.business.models import AnalysisSession, User
from src.vision.compliance import Zone as VisionZone

SECRET = "cle-de-test-" + "x" * 40
PASSWORD = "mot-de-passe-test"
ATELIER = {"zone_id": "atelier", "name": "Atelier", "required_ppe": ["helmet"], "conf_threshold": 0.5,
           "persistence_s": 1.0, "cooldown_s": 30.0}


@pytest.fixture(autouse=True)
def config(monkeypatch):
    monkeypatch.setenv("SAFETY_SECRET_KEY", SECRET)
    monkeypatch.setattr(auth_routes, "FAILED_LOGIN_DELAY_S", 0)
    gensalt = auth.bcrypt.gensalt
    monkeypatch.setattr(auth.bcrypt, "gensalt", lambda: gensalt(rounds=4))


@pytest.fixture
def users(db):
    hse = User(username="hse1", password_hash=auth.hash_password(PASSWORD), role="hse")
    admin = User(username="admin1", password_hash=auth.hash_password(PASSWORD), role="admin")
    db.add_all([hse, admin])
    db.flush()
    return {"hse": hse, "admin": admin}


@pytest.fixture
def client(db):
    main.app.dependency_overrides[get_db] = lambda: db
    try:
        yield TestClient(main.app)
    finally:
        main.app.dependency_overrides.clear()


def login(client, username):
    assert client.post("/api/auth/login", json={"username": username, "password": PASSWORD}).status_code == 200


@pytest.fixture
def own_sessions(db, monkeypatch):
    """Les fonctions appelées sans session (comme le pipeline) travaillent dans la base de test."""
    factory = sessionmaker(bind=db.connection(), join_transaction_mode="create_savepoint", expire_on_commit=False)
    monkeypatch.setattr(zones, "session_factory", lambda: factory)


def used_by_a_session(db, zone_id):
    db.add(AnalysisSession(session_id=uuid.uuid4(), source_type="image", zone_id=zone_id, zone_rules={},
                           started_at=datetime.now(timezone.utc)))
    db.flush()


# --- Fonctions pour le pipeline (C3 : appel Python direct) ------------------------------------


def test_get_zone_format_c3_compatible_avec_le_pipeline(db, own_sessions):
    data = zones.get_zone("chantier", active_only=True)   # sans session, comme le pipeline
    assert set(data) == {"zone_id", "name", "required_ppe", "conf_threshold", "persistence_s", "cooldown_s",
                         "active", "updated_at", "updated_by"}
    zone = VisionZone.from_dict(data)                        # le code de Manal accepte le format tel quel
    assert zone.required_ppe == ("helmet", "vest") and zone.persistence_s == 2.0 and zone.cooldown_s == 60.0


def test_list_zones_actives_seulement(db, own_sessions):
    db.get(zones.Zone, "entrepot").active = False
    db.flush()
    assert [z["zone_id"] for z in zones.list_zones()] == ["chantier", "entrepot"]
    assert [z["zone_id"] for z in zones.list_zones(active_only=True)] == ["chantier"]


def test_zone_inconnue_ou_inactive_leve_zonenotfound(db, own_sessions):
    with pytest.raises(zones.ZoneNotFound, match="inconnue"):
        zones.get_zone("atelier")
    db.get(zones.Zone, "entrepot").active = False
    db.flush()
    assert zones.get_zone("entrepot")["active"] is False          # lisible pour l'historique
    with pytest.raises(zones.ZoneNotFound, match="inactive") as exc:
        zones.get_zone("entrepot", active_only=True)               # refusée pour une nouvelle analyse
    assert isinstance(exc.value, KeyError)


# --- Lecture : HSE et admin ---------------------------------------------------------------------


def test_lecture_reservee_aux_comptes_connectes(client, users):
    assert client.get("/api/zones").status_code == 401
    login(client, "hse1")
    body = client.get("/api/zones").json()
    assert [z["zone_id"] for z in body] == ["chantier", "entrepot"]
    assert client.get("/api/zones/chantier").json()["required_ppe"] == ["helmet", "vest"]
    assert client.get("/api/zones/inconnue").status_code == 404


def test_le_hse_ne_modifie_pas_les_zones(client, users):
    login(client, "hse1")
    assert client.post("/api/zones", json=ATELIER).status_code == 403
    assert client.put("/api/zones/chantier", json={**ATELIER, "active": True}).status_code == 403
    assert client.delete("/api/zones/chantier").status_code == 403


# --- Écriture : admin ---------------------------------------------------------------------------


def test_admin_cree_une_zone(client, users):
    login(client, "admin1")
    response = client.post("/api/zones", json=ATELIER)
    assert response.status_code == 201
    body = response.json()
    assert body["updated_by"] == "admin1" and body["active"] is True and body["updated_at"].endswith("Z")
    assert client.post("/api/zones", json=ATELIER).status_code == 409   # zone_id déjà pris


@pytest.mark.parametrize(
    "changes",
    [
        {"zone_id": "Atelier 2"},
        {"zone_id": "a"},
        {"name": "   "},
        {"required_ppe": []},
        {"required_ppe": ["gloves"]},
        {"required_ppe": ["helmet", "helmet"]},
        {"conf_threshold": 0},
        {"conf_threshold": 1},
        {"persistence_s": -1},
        {"cooldown_s": -5},
    ],
)
def test_zone_invalide_refusee(client, users, changes):
    login(client, "admin1")
    assert client.post("/api/zones", json={**ATELIER, **changes}).status_code == 422


def test_put_remplace_tous_les_champs(client, users):
    login(client, "admin1")
    new = {**ATELIER, "name": "Chantier B", "required_ppe": ["vest"], "conf_threshold": 0.45, "active": True}
    new.pop("zone_id")
    body = client.put("/api/zones/chantier", json=new).json()
    assert body["zone_id"] == "chantier" and body["name"] == "Chantier B" and body["required_ppe"] == ["vest"]
    assert body["updated_by"] == "admin1"


def test_auteur_affiche_apres_modification(client, users):
    """La liste et le détail affichent l'identifiant du compte qui a modifié la zone."""
    login(client, "admin1")
    rules = {k: v for k, v in ATELIER.items() if k != "zone_id"}
    client.put("/api/zones/chantier", json={**rules, "active": True})
    listed = {z["zone_id"]: z["updated_by"] for z in client.get("/api/zones").json()}
    assert listed == {"chantier": "admin1", "entrepot": None}
    assert client.get("/api/zones/chantier").json()["updated_by"] == "admin1"


def test_put_incomplet_ou_zone_id_different(client, users):
    login(client, "admin1")
    rules = {k: v for k, v in ATELIER.items() if k != "zone_id"}
    assert client.put("/api/zones/chantier", json=rules).status_code == 422                  # `active` manque
    assert client.put("/api/zones/chantier", json={**rules, "active": True, "zone_id": "autre"}).status_code == 422
    assert client.put("/api/zones/inconnue", json={**rules, "active": True}).status_code == 404


def test_desactiver_une_zone(client, users, db, own_sessions):
    login(client, "admin1")
    rules = {k: v for k, v in ATELIER.items() if k != "zone_id"}
    client.put("/api/zones/entrepot", json={**rules, "active": False})
    assert [z["zone_id"] for z in client.get("/api/zones?active=true").json()] == ["chantier"]
    with pytest.raises(zones.ZoneNotFound):
        zones.get_zone("entrepot", active_only=True)


def test_supprimer_une_zone_jamais_utilisee(client, users):
    login(client, "admin1")
    client.post("/api/zones", json=ATELIER)
    assert client.delete("/api/zones/atelier").status_code == 204
    assert client.get("/api/zones/atelier").status_code == 404
    assert client.delete("/api/zones/atelier").status_code == 404


def test_zone_utilisee_non_supprimable(client, users, db):
    used_by_a_session(db, "chantier")
    login(client, "admin1")
    response = client.delete("/api/zones/chantier")
    assert response.status_code == 409 and "désactiver" in response.json()["detail"]
