"""Connexion à PostgreSQL (contrat C6).

L'adresse de la base vient de `DATABASE_URL` (fichier `.env`, voir `.env.example`).
Le moteur est créé une seule fois, à la première utilisation : importer ce module
ne se connecte pas à la base.
"""

from __future__ import annotations

import os
from collections.abc import Iterator
from functools import lru_cache

from dotenv import load_dotenv
from sqlalchemy import create_engine
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session, sessionmaker

# Lit Projet/.env s'il existe, sans écraser les variables déjà définies.
load_dotenv()


def database_url() -> str:
    url = os.getenv("DATABASE_URL", "").strip()
    if not url:
        raise RuntimeError("DATABASE_URL n'est pas défini : copier .env.example en .env")
    return url


@lru_cache
def get_engine() -> Engine:
    # pool_pre_ping : vérifie la connexion avant usage (base redémarrée, conteneur relancé…)
    # connect_timeout : une base arrêtée est signalée en 3 s au lieu de bloquer la requête
    return create_engine(database_url(), pool_pre_ping=True, connect_args={"connect_timeout": 3})


@lru_cache
def session_factory() -> sessionmaker[Session]:
    """Fabrique de sessions SQLAlchemy (pour les fonctions appelées hors d'une requête, ex. le pipeline)."""
    return sessionmaker(bind=get_engine(), expire_on_commit=False)


def get_db() -> Iterator[Session]:
    """Dépendance FastAPI : une session SQLAlchemy par requête, fermée à la fin.

    (« Session » désigne ici une connexion de travail à la base, à ne pas confondre
    avec une session d'analyse.)
    """
    with session_factory()() as db:
        yield db
