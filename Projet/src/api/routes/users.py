"""Gestion des comptes, réservée à l'administrateur (CDC §2, docs/auth.md).

- `GET   /api/users`       : liste des comptes (jamais les mots de passe)
- `POST  /api/users`       : crée un compte `hse` ou `admin`
- `PATCH /api/users/{id}`  : active / désactive un compte, ou change son mot de passe

Toutes ces routes exigent un compte `admin` : `401` sans connexion, `403` pour un compte `hse`.
La documentation interactive est générée par FastAPI dans `/docs`.
"""

from __future__ import annotations

from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, ConfigDict, Field, field_validator
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from src.business import auth
from src.business.db import get_db
from src.business.models import ROLES, User

router = APIRouter(prefix="/api/users", tags=["users"], dependencies=[Depends(auth.require_admin)])

USERNAME_PATTERN = r"^[A-Za-z0-9._-]{3,50}$"

EXAMPLE_ACCOUNT = {"id": 3, "username": "hse.dupont", "role": "hse", "active": True,
                   "created_at": "2026-12-21T09:15:00Z"}
ROLE_ERRORS = {
    401: {"description": "Non connecté.", "content": {"application/json": {"example": {"detail": "Connexion requise"}}}},
    403: {"description": "Compte connecté, mais pas administrateur.",
          "content": {"application/json": {"example": {"detail": "Accès réservé au rôle : admin"}}}},
    503: {"description": "Base de données indisponible (PostgreSQL arrêté)."},
}


def _password_rule(value: str | None) -> str | None:
    if value is not None:
        auth.check_password_policy(value)  # ValueError → 422 avec le message
    return value


class UserCreate(BaseModel):
    """Nouveau compte créé par l'administrateur."""

    username: str = Field(..., pattern=USERNAME_PATTERN,
                          description="3 à 50 caractères : lettres, chiffres, `.`, `_` ou `-`.")
    password: str = Field(..., description="10 caractères minimum, 72 octets maximum (limite de bcrypt).")
    role: str = Field(..., description="`hse` (responsable HSE) ou `admin` (administrateur).")

    model_config = ConfigDict(json_schema_extra={"examples": [
        {"username": "hse.dupont", "password": "mot-de-passe-hse", "role": "hse"}]})

    _check_password = field_validator("password")(_password_rule)

    @field_validator("role")
    @classmethod
    def known_role(cls, value: str) -> str:
        if value not in ROLES:
            raise ValueError(f"rôle inconnu (attendu : {', '.join(ROLES)})")
        return value


class UserUpdate(BaseModel):
    """Champs à modifier ; un champ absent n'est pas changé."""

    active: bool | None = Field(None, description="`false` désactive le compte : il perd l'accès immédiatement.")
    password: str | None = Field(None, description="Nouveau mot de passe (même politique qu'à la création).")

    model_config = ConfigDict(json_schema_extra={"examples": [{"active": False}, {"password": "nouveau-mdp-123"}]})

    _check_password = field_validator("password")(_password_rule)


class UserAdminOut(BaseModel):
    """Compte vu par l'administrateur. Le mot de passe (même chiffré) n'est jamais renvoyé."""

    id: int = Field(..., description="Identifiant interne du compte.")
    username: str = Field(..., description="Identifiant de connexion.")
    role: str = Field(..., description="`hse` ou `admin`.")
    active: bool = Field(..., description="Un compte inactif ne peut plus se connecter.")
    created_at: datetime = Field(..., description="Date de création (UTC).")

    model_config = ConfigDict(json_schema_extra={"examples": [EXAMPLE_ACCOUNT]})

    @classmethod
    def of(cls, user: User) -> "UserAdminOut":
        return cls(id=user.id, username=user.username, role=user.role, active=user.active,
                   created_at=user.created_at)


@router.get(
    "",
    response_model=list[UserAdminOut],
    summary="Lister les comptes",
    description="Tous les comptes, actifs et inactifs, triés par identifiant. Aucun mot de passe n'est renvoyé.",
    responses={200: {"description": "Liste des comptes.",
                     "content": {"application/json": {"example": [EXAMPLE_ACCOUNT]}}}, **ROLE_ERRORS},
)
def list_users(db: Session = Depends(get_db)) -> list[UserAdminOut]:
    return [UserAdminOut.of(u) for u in db.scalars(select(User).order_by(User.username))]


@router.post(
    "",
    response_model=UserAdminOut,
    status_code=status.HTTP_201_CREATED,
    summary="Créer un compte",
    description=(
        "Crée un compte `hse` ou `admin`. Le mot de passe est chiffré avec bcrypt avant d'être enregistré. "
        "Le premier administrateur est créé hors de l'application : `python -m src.business.create_admin`."
    ),
    responses={
        201: {"description": "Compte créé.", "content": {"application/json": {"example": EXAMPLE_ACCOUNT}}},
        **ROLE_ERRORS,
        409: {"description": "Identifiant déjà pris.",
              "content": {"application/json": {"example": {"detail": "L'identifiant « hse.dupont » est déjà pris"}}}},
        422: {"description": "Identifiant mal formé, mot de passe trop court ou trop long, ou rôle inconnu."},
    },
)
def create_user(body: UserCreate, db: Session = Depends(get_db)) -> UserAdminOut:
    user = User(username=body.username, password_hash=auth.hash_password(body.password), role=body.role)
    db.add(user)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status.HTTP_409_CONFLICT, f"L'identifiant « {body.username} » est déjà pris")
    db.refresh(user)
    return UserAdminOut.of(user)


@router.patch(
    "/{user_id}",
    response_model=UserAdminOut,
    summary="Activer, désactiver un compte ou changer son mot de passe",
    description=(
        "Un compte désactivé perd l'accès **immédiatement** (le compte est relu en base à chaque requête). "
        "L'historique des validations qu'il a faites est conservé. Pas de « mot de passe oublié » : "
        "c'est l'administrateur qui en redéfinit un."
    ),
    responses={
        200: {"description": "Compte modifié.", "content": {"application/json": {"example": EXAMPLE_ACCOUNT}}},
        **ROLE_ERRORS,
        404: {"description": "Compte inconnu.", "content": {"application/json": {"example": {"detail": "Compte inconnu"}}}},
        409: {"description": "L'administrateur tente de désactiver son propre compte.",
              "content": {"application/json": {"example": {"detail": "Impossible de désactiver son propre compte"}}}},
        422: {"description": "Mot de passe ne respectant pas la politique."},
    },
)
def update_user(
    user_id: int,
    body: UserUpdate,
    db: Session = Depends(get_db),
    admin: User = Depends(auth.require_admin),
) -> UserAdminOut:
    user = db.get(User, user_id)
    if user is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Compte inconnu")
    if body.active is False and user.id == admin.id:
        # Sinon plus personne ne pourrait gérer les comptes
        raise HTTPException(status.HTTP_409_CONFLICT, "Impossible de désactiver son propre compte")
    if body.active is not None:
        user.active = body.active
    if body.password is not None:
        user.password_hash = auth.hash_password(body.password)
    db.commit()
    db.refresh(user)
    return UserAdminOut.of(user)
