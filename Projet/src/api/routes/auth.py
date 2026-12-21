"""Connexion, déconnexion et compte courant (docs/auth.md).

- `POST /api/auth/login`  : vérifie l'identifiant et le mot de passe, dépose le cookie de session
- `POST /api/auth/logout` : supprime le cookie
- `GET  /api/auth/me`     : compte connecté (401 sinon)
"""

from __future__ import annotations

import time

from fastapi import APIRouter, Depends, HTTPException, Response, status
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from src.business import auth
from src.business.db import get_db
from src.business.models import User

router = APIRouter(prefix="/api/auth", tags=["auth"])

FAILED_LOGIN_DELAY_S = 1.0  # ralentit les essais de mots de passe en série


class LoginRequest(BaseModel):
    username: str = Field(..., min_length=1, max_length=50)
    password: str = Field(..., min_length=1, max_length=200)


class UserOut(BaseModel):
    id: int
    username: str
    role: str

    @classmethod
    def of(cls, user: User) -> "UserOut":
        return cls(id=user.id, username=user.username, role=user.role)


@router.post("/login", response_model=UserOut)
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


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
def logout(response: Response) -> None:
    response.delete_cookie(auth.COOKIE_NAME, path="/", samesite="lax", httponly=True, secure=auth.cookie_secure())


@router.get("/me", response_model=UserOut)
def me(user: User = Depends(auth.get_current_user)) -> UserOut:
    return UserOut.of(user)
