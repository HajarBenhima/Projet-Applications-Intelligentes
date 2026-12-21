"""Crée le premier compte administrateur à partir de .env (aucun mot de passe dans le code).

Usage (depuis Projet/, après `alembic upgrade head`) :
    python -m src.business.create_admin

Lit SAFETY_ADMIN_USERNAME et SAFETY_ADMIN_PASSWORD. Si le compte existe déjà, ne change rien
(on peut relancer la commande sans risque). Les autres comptes se créent ensuite dans
l'application, par l'administrateur.
"""

from __future__ import annotations

import os
import sys

from sqlalchemy import select
from sqlalchemy.orm import Session

from src.business import auth
from src.business.db import get_engine
from src.business.models import User


def create_admin(db: Session, username: str, password: str) -> bool:
    """Crée le compte admin. Renvoie False s'il existait déjà (rien n'est modifié)."""
    if db.scalar(select(User).where(User.username == username)) is not None:
        return False
    db.add(User(username=username, password_hash=auth.hash_password(password), role="admin"))
    db.commit()
    return True


def main() -> int:
    username = os.getenv("SAFETY_ADMIN_USERNAME", "").strip()
    password = os.getenv("SAFETY_ADMIN_PASSWORD", "")
    if not username or not password:
        print("SAFETY_ADMIN_USERNAME et SAFETY_ADMIN_PASSWORD doivent être définis dans .env", file=sys.stderr)
        return 1
    try:
        auth.check_password_policy(password)
    except ValueError as exc:
        print(f"SAFETY_ADMIN_PASSWORD refusé : {exc}", file=sys.stderr)
        return 1
    with Session(get_engine()) as db:
        created = create_admin(db, username, password)
    print(f"Compte administrateur « {username} » créé." if created
          else f"Le compte « {username} » existe déjà : rien n'a été modifié.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
