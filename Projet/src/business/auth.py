"""Authentification de Safety : mots de passe, jeton de connexion et contrôle des rôles.

Choix (docs/auth.md) :
- mots de passe chiffrés avec bcrypt, jamais stockés ni journalisés en clair ;
- après connexion, un jeton JWT signé (compte, expiration) est rangé dans un cookie
  `httpOnly` : illisible par le JavaScript, envoyé automatiquement par le navigateur,
  y compris pour les images justificatives (`<img>`) et le WebSocket de la webcam ;
- à chaque requête, le compte est relu en base : un compte désactivé ou dont le rôle
  change est pris en compte immédiatement, sans attendre l'expiration du jeton.

Rôles (CDC §2) : `hse` (analyses, alertes, dashboard, assistant) et `admin` (zones et
comptes uniquement).
"""

from __future__ import annotations

import os
from collections.abc import Callable
from datetime import datetime, timedelta, timezone
from functools import lru_cache

import bcrypt
import jwt
from fastapi import Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session
from starlette.requests import HTTPConnection

from src.business.db import get_db
from src.business.models import User

COOKIE_NAME = "safety_session"
JWT_ALGORITHM = "HS256"
MIN_PASSWORD_LENGTH = 10
MAX_PASSWORD_BYTES = 72        # limite de bcrypt : au-delà, le mot de passe serait tronqué
MIN_SECRET_LENGTH = 32
LOGIN_ERROR = "Identifiant ou mot de passe incorrect"


# --- Configuration (lue à l'utilisation, pas à l'import) -----------------------------------


def secret_key() -> str:
    key = os.getenv("SAFETY_SECRET_KEY", "")
    if len(key) < MIN_SECRET_LENGTH:
        raise RuntimeError(
            f"SAFETY_SECRET_KEY absente ou trop courte (≥ {MIN_SECRET_LENGTH} caractères). "
            'Générer une clé : python -c "import secrets; print(secrets.token_urlsafe(48))"'
        )
    return key


def session_duration() -> timedelta:
    return timedelta(hours=float(os.getenv("SAFETY_SESSION_HOURS", "8")))


def cookie_secure() -> bool:
    # À activer uniquement derrière HTTPS : en local (http://), le navigateur refuserait le cookie.
    return os.getenv("SAFETY_COOKIE_SECURE", "0").strip().lower() in {"1", "true", "yes"}


# --- Mots de passe -------------------------------------------------------------------------


def check_password_policy(password: str) -> None:
    """Lève ValueError si le mot de passe ne respecte pas la politique."""
    if len(password) < MIN_PASSWORD_LENGTH:
        raise ValueError(f"le mot de passe doit contenir au moins {MIN_PASSWORD_LENGTH} caractères")
    if len(password.encode("utf-8")) > MAX_PASSWORD_BYTES:
        raise ValueError(f"le mot de passe ne doit pas dépasser {MAX_PASSWORD_BYTES} octets")


def hash_password(password: str) -> str:
    check_password_policy(password)
    return bcrypt.hashpw(password.encode("utf-8"), bcrypt.gensalt()).decode("ascii")


def verify_password(password: str, password_hash: str) -> bool:
    try:
        return bcrypt.checkpw(password.encode("utf-8"), password_hash.encode("ascii"))
    except ValueError:  # mot de passe trop long ou empreinte invalide : simple refus
        return False


@lru_cache
def _dummy_hash() -> str:
    return bcrypt.hashpw(b"compte-inexistant", bcrypt.gensalt()).decode("ascii")


def authenticate(db: Session, username: str, password: str) -> User | None:
    """Renvoie le compte si l'identifiant, le mot de passe et l'état actif sont corrects.

    Le temps de réponse est le même que le compte existe ou non (un faux hash est vérifié),
    pour ne pas révéler quels identifiants existent.
    """
    user = db.scalar(select(User).where(User.username == username))
    if user is None:
        verify_password(password, _dummy_hash())
        return None
    if not verify_password(password, user.password_hash) or not user.active:
        return None
    return user


# --- Jeton de connexion --------------------------------------------------------------------


def create_token(user: User, duration: timedelta | None = None) -> str:
    now = datetime.now(timezone.utc)
    payload = {"sub": str(user.id), "iat": now, "exp": now + (duration or session_duration())}
    return jwt.encode(payload, secret_key(), algorithm=JWT_ALGORITHM)


def user_id_from_token(token: str) -> int | None:
    """Identifiant du compte si le jeton est valide (signature, expiration), sinon None."""
    try:
        payload = jwt.decode(
            token, secret_key(), algorithms=[JWT_ALGORITHM], options={"require": ["sub", "exp", "iat"]}
        )
        return int(payload["sub"])
    except (jwt.InvalidTokenError, ValueError):
        return None


# --- Dépendances FastAPI (requêtes HTTP et WebSocket) --------------------------------------


def _unauthorized() -> HTTPException:
    return HTTPException(status.HTTP_401_UNAUTHORIZED, "Connexion requise")


def get_current_user(conn: HTTPConnection, db: Session = Depends(get_db)) -> User:
    """Compte connecté, lu depuis le cookie puis relu en base. Sinon 401."""
    token = conn.cookies.get(COOKIE_NAME)
    user_id = user_id_from_token(token) if token else None
    user = db.get(User, user_id) if user_id is not None else None
    if user is None or not user.active:
        raise _unauthorized()
    return user


def require_role(*roles: str) -> Callable[..., User]:
    """Dépendance : compte connecté ET de l'un des rôles donnés. Sinon 401 ou 403."""

    def dependency(user: User = Depends(get_current_user)) -> User:
        if user.role not in roles:
            raise HTTPException(status.HTTP_403_FORBIDDEN, "Accès réservé au rôle : " + ", ".join(roles))
        return user

    return dependency


require_hse = require_role("hse")
require_admin = require_role("admin")
