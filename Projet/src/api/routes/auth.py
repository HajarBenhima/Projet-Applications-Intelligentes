"""Connexion, déconnexion et compte courant (docs/auth.md, ADR 022).

- `POST /api/auth/login`  : vérifie l'identifiant et le mot de passe, dépose le cookie de session
- `POST /api/auth/logout` : supprime le cookie
- `GET  /api/auth/me`     : compte connecté (401 sinon)

La documentation interactive (entrées, réponses, codes d'erreur) est générée par FastAPI
dans `/docs` à partir des modèles et des exemples ci-dessous.
"""

from __future__ import annotations

import time

from fastapi import APIRouter, Depends, HTTPException, Response, status
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session

from src.business import auth
from src.business.db import get_db
from src.business.models import User

router = APIRouter(prefix="/api/auth", tags=["auth"])

FAILED_LOGIN_DELAY_S = 1.0  # ralentit les essais de mots de passe en série

EXAMPLE_USER = {"id": 3, "username": "hse.dupont", "role": "hse"}
ERROR_401_LOGIN = {"detail": auth.LOGIN_ERROR}
ERROR_401 = {"detail": "Connexion requise"}


class LoginRequest(BaseModel):
    """Identifiants saisis dans la page de connexion."""

    username: str = Field(..., min_length=1, max_length=50, description="Identifiant du compte.")
    password: str = Field(..., min_length=1, max_length=200, description="Mot de passe (jamais journalisé).")

    model_config = ConfigDict(
        json_schema_extra={"examples": [{"username": "hse.dupont", "password": "mot-de-passe-hse"}]}
    )


class UserOut(BaseModel):
    """Compte connecté, sans aucune donnée sensible."""

    id: int = Field(..., description="Identifiant interne du compte.")
    username: str = Field(..., description="Identifiant de connexion.")
    role: str = Field(..., description="`hse` (responsable HSE) ou `admin` (administrateur).")

    model_config = ConfigDict(json_schema_extra={"examples": [EXAMPLE_USER]})

    @classmethod
    def of(cls, user: User) -> "UserOut":
        return cls(id=user.id, username=user.username, role=user.role)


@router.post(
    "/login",
    response_model=UserOut,
    summary="Se connecter",
    description=(
        "Vérifie l'identifiant et le mot de passe (bcrypt), puis dépose le cookie de session "
        f"`{auth.COOKIE_NAME}` : jeton JWT signé, `HttpOnly`, `SameSite=Lax`, valable 8 h "
        "(`SAFETY_SESSION_HOURS`). Le navigateur le renvoie ensuite seul, y compris pour les images "
        "justificatives et le WebSocket de la webcam.\n\n"
        "- **Refus** : toujours le même message, que le compte n'existe pas, que le mot de passe soit faux "
        "ou que le compte soit désactivé, avec une pause d'une seconde (essais en série ralentis).\n"
        "- **Durée** : ≈ 260 ms en cas de succès (vérification bcrypt)."
    ),
    responses={
        200: {
            "description": "Connecté : cookie `safety_session` déposé (en-tête `Set-Cookie`).",
            "content": {"application/json": {"example": EXAMPLE_USER}},
        },
        401: {
            "description": "Identifiant ou mot de passe incorrect, ou compte désactivé.",
            "content": {"application/json": {"example": ERROR_401_LOGIN}},
        },
        422: {"description": "Identifiant ou mot de passe absent, vide ou trop long."},
        500: {"description": "`SAFETY_SECRET_KEY` absente ou trop courte dans `.env` (voir docs/auth.md)."},
        503: {"description": "Base de données indisponible (PostgreSQL arrêté)."},
    },
)
def login(body: LoginRequest, response: Response, db: Session = Depends(get_db)) -> UserOut:
    user = auth.authenticate(db, body.username.strip(), body.password)
    if user is None:
        time.sleep(FAILED_LOGIN_DELAY_S)
        # Même message que le compte existe ou non, que le mot de passe soit faux ou le compte désactivé
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, auth.LOGIN_ERROR)
    response.set_cookie(
        auth.COOKIE_NAME,
        auth.create_token(user),
        max_age=int(auth.session_duration().total_seconds()),
        httponly=True,
        samesite="lax",
        secure=auth.cookie_secure(),
        path="/",
    )
    return UserOut.of(user)


@router.post(
    "/logout",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Se déconnecter",
    description="Supprime le cookie de session. Sans effet si l'utilisateur n'était pas connecté.",
    responses={204: {"description": "Cookie supprimé (aucun contenu)."}},
)
def logout(response: Response) -> None:
    response.delete_cookie(auth.COOKIE_NAME, path="/", samesite="lax", httponly=True, secure=auth.cookie_secure())


@router.get(
    "/me",
    response_model=UserOut,
    summary="Compte connecté",
    description=(
        "Renvoie le compte associé au cookie de session. Sert à l'interface pour savoir si "
        "l'utilisateur est connecté et quel menu afficher selon son rôle. Le compte est relu en base : "
        "un compte désactivé reçoit `401` immédiatement, même avec un jeton encore valable."
    ),
    responses={
        200: {"description": "Compte connecté.", "content": {"application/json": {"example": EXAMPLE_USER}}},
        401: {
            "description": "Aucun cookie, jeton invalide ou expiré, ou compte désactivé.",
            "content": {"application/json": {"example": ERROR_401}},
        },
        503: {"description": "Base de données indisponible (PostgreSQL arrêté)."},
    },
)
def me(user: User = Depends(auth.get_current_user)) -> UserOut:
    return UserOut.of(user)
