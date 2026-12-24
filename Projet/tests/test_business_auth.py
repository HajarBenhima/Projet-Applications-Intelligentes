"""Tests de l'authentification (docs/auth.md) : mots de passe, connexion par cookie,
rôles, gestion des comptes, protection des routes des autres pistes, commande create_admin.

Utilise une base PostgreSQL temporaire (tests/pg_fixtures.py) : ignorés si PostgreSQL
n'est pas joignable (`docker compose up -d`).
"""

from __future__ import annotations

from datetime import timedelta

import pytest
from fastapi.testclient import TestClient
from pg_fixtures import alembic_config, db, db_url, engine  # noqa: F401  (fixtures pytest)
from sqlalchemy import select

from src.api import main
from src.api.routes import analysis
from src.api.routes import auth as auth_routes
from src.business import auth
from src.business.create_admin import create_admin
from src.business.db import get_db
from src.business.models import User

SECRET = "cle-de-test-" + "x" * 40
HSE_PASSWORD = "mot-de-passe-hse"
ADMIN_PASSWORD = "mot-de-passe-admin"


@pytest.fixture(autouse=True)
def config(monkeypatch):
    monkeypatch.setenv("SAFETY_SECRET_KEY", SECRET)
    monkeypatch.setattr(auth_routes, "FAILED_LOGIN_DELAY_S", 0)
    # bcrypt rapide pour les tests seulement (coût 4 au lieu de 12 par défaut)
    gensalt = auth.bcrypt.gensalt
    monkeypatch.setattr(auth.bcrypt, "gensalt", lambda: gensalt(rounds=4))


@pytest.fixture
def users(db):
    hse = User(username="hse1", password_hash=auth.hash_password(HSE_PASSWORD), role="hse")
    admin = User(username="admin1", password_hash=auth.hash_password(ADMIN_PASSWORD), role="admin")
    off = User(username="ancien", password_hash=auth.hash_password(HSE_PASSWORD), role="hse", active=False)
    db.add_all([hse, admin, off])
    db.flush()
    return {"hse": hse, "admin": admin, "off": off}


@pytest.fixture
def client(db):
    """Client de l'API qui utilise la base de test (tout est annulé à la fin du test)."""
    main.app.dependency_overrides[get_db] = lambda: db
    try:
        yield TestClient(main.app)
    finally:
        main.app.dependency_overrides.clear()


def login(client: TestClient, username: str, password: str):
    return client.post("/api/auth/login", json={"username": username, "password": password})


# --- Mots de passe ---------------------------------------------------------------------------


def test_mot_de_passe_chiffre_et_verifie():
    hashed = auth.hash_password("un-mot-de-passe")
    assert hashed.startswith("$2") and "un-mot-de-passe" not in hashed
    assert auth.verify_password("un-mot-de-passe", hashed)
    assert not auth.verify_password("un-autre-mot", hashed)


@pytest.mark.parametrize("password", ["court", "x" * 9, "é" * 37])  # 37 « é » = 74 octets
def test_politique_mot_de_passe(password):
    with pytest.raises(ValueError):
        auth.hash_password(password)


def test_cle_secrete_obligatoire(monkeypatch):
    monkeypatch.setenv("SAFETY_SECRET_KEY", "trop-courte")
    with pytest.raises(RuntimeError, match="SAFETY_SECRET_KEY"):
        auth.secret_key()


# --- Connexion -------------------------------------------------------------------------------


def test_connexion_depose_un_cookie_httponly(client, users):
    response = login(client, "hse1", HSE_PASSWORD)
    assert response.status_code == 200
    assert response.json() == {"id": users["hse"].id, "username": "hse1", "role": "hse"}
    cookie = response.headers["set-cookie"].lower()
    assert auth.COOKIE_NAME in cookie and "httponly" in cookie and "samesite=lax" in cookie
    assert client.get("/api/auth/me").json()["username"] == "hse1"


@pytest.mark.parametrize(
    "username, password",
    [("hse1", "mauvais-mot-de-passe"), ("inconnu", HSE_PASSWORD), ("ancien", HSE_PASSWORD)],
)
def test_connexion_refusee_meme_message(client, users, username, password):
    # Mauvais mot de passe, compte inexistant, compte désactivé : même réponse
    response = login(client, username, password)
    assert response.status_code == 401
    assert response.json()["detail"] == auth.LOGIN_ERROR
    assert "set-cookie" not in response.headers


def test_sans_cookie_401(client):
    assert client.get("/api/auth/me").status_code == 401


def test_cookie_falsifie_ou_signe_avec_une_autre_cle(client, users, monkeypatch):
    client.cookies.set(auth.COOKIE_NAME, "pas-un-jeton")
    assert client.get("/api/auth/me").status_code == 401

    client.cookies.set(auth.COOKIE_NAME, auth.create_token(users["hse"]))
    assert client.get("/api/auth/me").status_code == 200
    # Le serveur change de clé : les jetons signés avec l'ancienne ne valent plus rien
    monkeypatch.setenv("SAFETY_SECRET_KEY", "une-autre-cle-" + "y" * 40)
    assert client.get("/api/auth/me").status_code == 401


def test_jeton_expire(client, users):
    client.cookies.set(auth.COOKIE_NAME, auth.create_token(users["hse"], duration=timedelta(seconds=-1)))
    assert client.get("/api/auth/me").status_code == 401


def test_compte_desactive_apres_connexion(client, users, db):
    login(client, "hse1", HSE_PASSWORD)
    users["hse"].active = False
    db.flush()
    assert client.get("/api/auth/me").status_code == 401


def test_deconnexion(client, users):
    login(client, "hse1", HSE_PASSWORD)
    assert client.post("/api/auth/logout").status_code == 204
    assert client.get("/api/auth/me").status_code == 401


# --- Rôles et gestion des comptes ------------------------------------------------------------


def test_comptes_reserves_a_l_admin(client, users):
    assert client.get("/api/users").status_code == 401
    login(client, "hse1", HSE_PASSWORD)
    assert client.get("/api/users").status_code == 403


def test_admin_liste_les_comptes_sans_mot_de_passe(client, users):
    login(client, "admin1", ADMIN_PASSWORD)
    body = client.get("/api/users").json()
    assert {u["username"] for u in body} == {"admin1", "ancien", "hse1"}
    assert all("password" not in key for u in body for key in u)


def test_admin_cree_un_compte_hse_qui_peut_se_connecter(client, users):
    login(client, "admin1", ADMIN_PASSWORD)
    response = client.post("/api/users", json={"username": "hse2", "password": "nouveau-mdp-1", "role": "hse"})
    assert response.status_code == 201 and response.json()["role"] == "hse"
    assert login(TestClient(main.app), "hse2", "nouveau-mdp-1").status_code == 200


@pytest.mark.parametrize(
    "body, code",
    [
        ({"username": "hse1", "password": "nouveau-mdp-1", "role": "hse"}, 409),     # déjà pris
        ({"username": "hse3", "password": "court", "role": "hse"}, 422),             # mot de passe
        ({"username": "hse3", "password": "nouveau-mdp-1", "role": "worker"}, 422),  # rôle inconnu
        ({"username": "h s", "password": "nouveau-mdp-1", "role": "hse"}, 422),      # identifiant
    ],
)
def test_creation_de_compte_refusee(client, users, body, code):
    login(client, "admin1", ADMIN_PASSWORD)
    assert client.post("/api/users", json=body).status_code == code


def test_admin_desactive_puis_reactive_un_compte(client, users):
    login(client, "admin1", ADMIN_PASSWORD)
    url = f"/api/users/{users['hse'].id}"
    assert client.patch(url, json={"active": False}).json()["active"] is False
    assert login(TestClient(main.app), "hse1", HSE_PASSWORD).status_code == 401
    assert client.patch(url, json={"active": True}).json()["active"] is True
    assert login(TestClient(main.app), "hse1", HSE_PASSWORD).status_code == 200


def test_admin_ne_peut_pas_se_desactiver(client, users):
    login(client, "admin1", ADMIN_PASSWORD)
    assert client.patch(f"/api/users/{users['admin'].id}", json={"active": False}).status_code == 409


def test_admin_change_un_mot_de_passe(client, users):
    login(client, "admin1", ADMIN_PASSWORD)
    assert client.patch(f"/api/users/{users['hse'].id}", json={"password": "change-par-admin"}).status_code == 200
    assert login(TestClient(main.app), "hse1", HSE_PASSWORD).status_code == 401
    assert login(TestClient(main.app), "hse1", "change-par-admin").status_code == 200


def test_compte_inconnu_404(client, users):
    login(client, "admin1", ADMIN_PASSWORD)
    assert client.patch("/api/users/999999", json={"active": False}).status_code == 404


# --- Protection des routes des autres pistes (dans main.py) ----------------------------------


@pytest.mark.parametrize(
    "method, path",
    [("post", "/api/analysis/image"), ("get", "/api/analysis/inconnue"), ("post", "/api/assistant/knowledge")],
)
def test_routes_hse_protegees(client, users, method, path):
    assert getattr(client, method)(path).status_code == 401
    login(client, "admin1", ADMIN_PASSWORD)
    assert getattr(client, method)(path).status_code == 403   # l'admin ne lance pas d'analyse


def test_route_hse_accessible_au_hse(client, users):
    service = analysis.AnalysisService()  # léger : les modèles ne sont chargés qu'à la première analyse
    main.app.dependency_overrides[analysis.get_service] = lambda: service
    try:
        login(client, "hse1", HSE_PASSWORD)
        # Authentification passée : c'est maintenant la route de Manal qui répond (session inconnue)
        assert client.get("/api/analysis/session-inconnue").status_code == 404
    finally:
        service.close()


def test_websocket_refuse_sans_connexion(client):
    from starlette.websockets import WebSocketDisconnect

    with pytest.raises(WebSocketDisconnect):
        with client.websocket_connect("/api/live/ws") as ws:
            ws.receive_json()


def test_health_reste_public(client):
    assert client.get("/health").status_code == 200


# --- Commande create_admin -------------------------------------------------------------------


def test_create_admin_une_seule_fois(db):
    assert create_admin(db, "chef", "mot-de-passe-chef") is True
    assert create_admin(db, "chef", "autre-mot-de-passe") is False      # rien n'est modifié
    admin = db.scalar(select(User).where(User.username == "chef"))
    assert admin.role == "admin" and auth.verify_password("mot-de-passe-chef", admin.password_hash)


def test_create_admin_refuse_un_mot_de_passe_faible(monkeypatch, capsys):
    from src.business import create_admin as command

    monkeypatch.setenv("SAFETY_ADMIN_USERNAME", "chef")
    monkeypatch.setenv("SAFETY_ADMIN_PASSWORD", "court")
    assert command.main() == 1
    assert "SAFETY_ADMIN_PASSWORD" in capsys.readouterr().err


def test_create_admin_variables_manquantes(monkeypatch):
    from src.business import create_admin as command

    monkeypatch.delenv("SAFETY_ADMIN_USERNAME", raising=False)
    monkeypatch.delenv("SAFETY_ADMIN_PASSWORD", raising=False)
    assert command.main() == 1
