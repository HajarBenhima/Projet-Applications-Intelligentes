"""Fixtures PostgreSQL partagées par les tests de la piste métier.

Une base temporaire `safety_test_xxxxxxxx` est créée sur le serveur de DATABASE_URL,
construite avec les migrations Alembic, puis supprimée à la fin du module de test.
La base de travail n'est jamais touchée. La fixture `db` donne une session dont tout
le travail (y compris les `commit()` du code testé) est annulé à la fin du test.

Les tests qui les utilisent sont ignorés (skip) si PostgreSQL n'est pas joignable :
`docker compose up -d`.

Usage dans un fichier de test :
    from pg_fixtures import alembic_config, db, db_url, engine  # noqa: F401
"""

from __future__ import annotations

import uuid
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, text
from sqlalchemy.engine import URL, make_url
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session

from src.business.db import database_url

ROOT = Path(__file__).resolve().parents[1]


def alembic_config(url: URL) -> Config:
    cfg = Config(str(ROOT / "alembic.ini"))
    cfg.set_main_option("script_location", str(ROOT / "src" / "business" / "migrations"))
    # `%` doit être doublé dans la configuration Alembic (mot de passe avec caractères spéciaux)
    cfg.set_main_option("sqlalchemy.url", url.render_as_string(hide_password=False).replace("%", "%%"))
    cfg.attributes["configure_logger"] = False
    return cfg


@pytest.fixture(scope="module")
def db_url():
    try:
        base = make_url(database_url())
    except RuntimeError:
        pytest.skip("DATABASE_URL non défini (copier .env.example en .env)")

    admin = create_engine(base.set(database="postgres"), isolation_level="AUTOCOMMIT")
    name = f"safety_test_{uuid.uuid4().hex[:8]}"
    try:
        with admin.connect() as conn:
            conn.execute(text(f'CREATE DATABASE "{name}"'))
    except OperationalError as exc:
        admin.dispose()
        pytest.skip(f"PostgreSQL injoignable ({exc.orig}) : lancer `docker compose up -d`")

    url = base.set(database=name)
    try:
        command.upgrade(alembic_config(url), "head")
        yield url
    finally:
        with admin.connect() as conn:
            conn.execute(text(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)'))
        admin.dispose()


@pytest.fixture(scope="module")
def engine(db_url):
    eng = create_engine(db_url)
    yield eng
    eng.dispose()


@pytest.fixture
def db(engine):
    """Session dans une transaction annulée à la fin du test : la base reste vide."""
    with engine.connect() as conn:
        trans = conn.begin()
        session = Session(bind=conn, join_transaction_mode="create_savepoint", expire_on_commit=False)
        try:
            yield session
        finally:
            session.close()
            trans.rollback()
