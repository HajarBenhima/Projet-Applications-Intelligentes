"""Tests du schéma C6 (docs/database.md) sur un vrai PostgreSQL.

Une base temporaire `safety_test_xxxxxxxx` est créée sur le serveur de DATABASE_URL,
construite avec les migrations Alembic, puis supprimée à la fin. La base de travail
n'est jamais touchée. Chaque test s'exécute dans une transaction annulée à la fin.

Ces tests sont ignorés (skip) si PostgreSQL n'est pas joignable : `docker compose up -d`.
"""

from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, inspect, select, text
from sqlalchemy.engine import URL, make_url
from sqlalchemy.exc import DBAPIError, IntegrityError, OperationalError
from sqlalchemy.orm import Session

from src.business.db import database_url
from src.business.models import Alert, AlertValidation, AnalysisSession, PersonResult, User, Zone

ROOT = Path(__file__).resolve().parents[1]
NOW = datetime(2026, 12, 20, 10, 0, tzinfo=timezone.utc)
TABLES = {"users", "zones", "analysis_sessions", "person_results", "alerts", "alert_validations"}
CHANTIER_RULES = {
    "zone_id": "chantier", "name": "Chantier - gros oeuvre", "required_ppe": ["helmet", "vest"],
    "conf_threshold": 0.4, "persistence_s": 2.0, "cooldown_s": 60.0,
}


# --- Base temporaire ---------------------------------------------------------------------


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
        session = Session(bind=conn, join_transaction_mode="create_savepoint")
        try:
            yield session
        finally:
            session.close()
            trans.rollback()


# --- Aides -------------------------------------------------------------------------------


def assert_refused(db: Session, *objects) -> None:
    """La base doit refuser l'enregistrement (contrainte CHECK, clé étrangère, NOT NULL…)."""
    nested = db.begin_nested()
    db.add_all(objects)
    with pytest.raises(IntegrityError):
        db.flush()
    nested.rollback()


def assert_sql_refused(db: Session, sql: str, match: str | None = None) -> None:
    nested = db.begin_nested()
    with pytest.raises(DBAPIError, match=match):
        db.execute(text(sql))
    nested.rollback()


def make_user(db: Session, role: str = "hse", username: str = "hse-test") -> User:
    user = User(username=username, password_hash="$2b$12$hash", role=role)
    db.add(user)
    db.flush()
    return user


def make_session(db: Session, **fields) -> AnalysisSession:
    values = dict(
        session_id=uuid.uuid4(), source_type="video", zone_id="chantier",
        zone_rules=CHANTIER_RULES, started_at=NOW,
    )
    values.update(fields)
    session = AnalysisSession(**values)
    db.add(session)
    db.flush()
    return session


def alert_for(session: AnalysisSession, **fields) -> Alert:
    values = dict(
        alert_id=uuid.uuid4(), session_id=session.session_id, zone_id=session.zone_id, track_id=2,
        ppe="helmet", confidence=0.86, timestamp=NOW, frame_idx=139, video_time_s=4.63,
        evidence_path=f"data/evidence/{session.session_id}/alerte.jpg",
    )
    values.update(fields)
    return Alert(**values)


def result_for(session: AnalysisSession, **fields) -> PersonResult:
    values = dict(
        session_id=session.session_id, frame_idx=125, timestamp=NOW, video_time_s=4.17, track_id=2,
        bbox=[412.0, 96.5, 590.3, 640.0], person_conf=0.88, state="non_compliant",
        ppe_detected=[{"ppe": "vest", "conf": 0.81}], ppe_missing=["helmet"], ppe_uncertain=[],
        reason="helmet absent, tête visible",
    )
    values.update(fields)
    return PersonResult(**values)


# --- Migrations ----------------------------------------------------------------------------


def test_migrations_creent_les_six_tables(engine):
    assert TABLES <= set(inspect(engine).get_table_names())


def test_modeles_et_migrations_synchronises(db_url):
    # Échoue si models.py a changé sans nouvelle migration (`alembic revision --autogenerate`).
    command.check(alembic_config(db_url))


def test_zones_initiales(db):
    zones = {z.zone_id: z for z in db.scalars(select(Zone))}
    assert set(zones) == {"chantier", "entrepot"}
    assert zones["chantier"].required_ppe == ["helmet", "vest"]
    assert (zones["chantier"].persistence_s, zones["chantier"].cooldown_s) == (2.0, 60.0)
    assert zones["entrepot"].required_ppe == ["vest"]
    assert (zones["entrepot"].persistence_s, zones["entrepot"].cooldown_s) == (3.0, 120.0)
    assert all(z.conf_threshold == 0.40 and z.active for z in zones.values())


# --- users et zones ------------------------------------------------------------------------


@pytest.mark.parametrize("fields", [{"role": "worker"}, {"username": "ab"}])
def test_compte_invalide_refuse(db, fields):
    values = dict(username="admin-test", password_hash="x", role="admin")
    values.update(fields)
    assert_refused(db, User(**values))


ZONE_OK = dict(zone_id="atelier-2", name="Atelier", required_ppe=["helmet"],
               conf_threshold=0.5, persistence_s=1.0, cooldown_s=30.0)


def test_zone_valide_acceptee(db):
    db.add(Zone(**ZONE_OK))
    db.flush()


@pytest.mark.parametrize(
    "fields",
    [
        {"zone_id": "Atelier 2"},          # majuscule et espace
        {"zone_id": "a"},                  # trop court
        {"name": ""},
        {"required_ppe": []},              # aucune zone sans EPI obligatoire
        {"required_ppe": ["gloves"]},      # EPI inconnu de C1
        {"conf_threshold": 0.0},
        {"conf_threshold": 1.0},
        {"persistence_s": -1.0},
        {"cooldown_s": -5.0},
    ],
)
def test_zone_invalide_refusee(db, fields):
    assert_refused(db, Zone(**{**ZONE_OK, **fields}))


def test_zone_utilisee_non_supprimable(db):
    make_session(db)
    assert_sql_refused(db, "DELETE FROM zones WHERE zone_id = 'chantier'")


# --- Sessions d'analyse et résultats --------------------------------------------------------


def test_chaine_complete_valide(db):
    hse = make_user(db)
    session = make_session(db, created_by=hse.id)
    alert = alert_for(session)
    db.add_all([result_for(session), alert])
    db.flush()
    db.add(AlertValidation(alert_id=alert.alert_id, decision="confirmed", validated_by=hse.id))
    alert.status = "confirmed"
    db.flush()
    db.refresh(alert)
    assert [v.decision for v in alert.validations] == ["confirmed"]
    assert len(session.results) == 1


@pytest.mark.parametrize(
    "fields",
    [
        {"source_type": "photo"},
        {"status": "running"},
        {"error": "plantage"},                               # error seulement si failed
        {"ended_at": NOW - timedelta(seconds=1)},           # fin avant le début
        {"n_persons": -1},
    ],
)
def test_session_invalide_refusee(db, fields):
    values = dict(session_id=uuid.uuid4(), source_type="video", zone_id="chantier",
                  zone_rules=CHANTIER_RULES, started_at=NOW)
    values.update(fields)
    assert_refused(db, AnalysisSession(**values))


def test_session_en_echec_avec_erreur_acceptee(db):
    make_session(db, status="failed", error="Vidéo illisible")


@pytest.mark.parametrize(
    "fields",
    [
        {"bbox": [1.0, 2.0, 3.0]},
        {"state": "ok"},
        {"ppe_missing": ["gloves"]},
        {"track_id": 0},
        {"person_conf": 1.2},
    ],
)
def test_resultat_invalide_refuse(db, fields):
    session = make_session(db)
    assert_refused(db, result_for(session, **fields))


def test_suppression_session_sans_alerte_supprime_ses_resultats(db):
    session = make_session(db)
    db.add(result_for(session))
    db.flush()
    db.execute(text("DELETE FROM analysis_sessions WHERE session_id = :id"), {"id": session.session_id})
    assert db.scalar(text("SELECT count(*) FROM person_results")) == 0


def test_session_avec_alerte_non_supprimable(db):
    session = make_session(db)
    db.add(alert_for(session))
    db.flush()
    assert_sql_refused(db, f"DELETE FROM analysis_sessions WHERE session_id = '{session.session_id}'")


# --- Alertes ------------------------------------------------------------------------------


@pytest.mark.parametrize(
    "fields",
    [
        {"ppe": "gloves"},
        {"confidence": 1.5},
        {"status": "closed"},
        {"status": "corrected"},                                # corrigée sans EPI corrigé
        {"status": "corrected", "corrected_ppe": "helmet"},     # même EPI que `ppe`
        {"status": "pending", "corrected_ppe": "vest"},         # EPI corrigé sans correction
        {"zone_id": "zone-inconnue"},
    ],
)
def test_alerte_invalide_refusee(db, fields):
    session = make_session(db)
    assert_refused(db, alert_for(session, **fields))


def test_alerte_corrigee_valide(db):
    session = make_session(db)
    db.add(alert_for(session, status="corrected", corrected_ppe="vest"))
    db.flush()


# --- Historique des validations ------------------------------------------------------------


@pytest.fixture
def alert_and_hse(db):
    hse = make_user(db)
    alert = alert_for(make_session(db))
    db.add(alert)
    db.flush()
    return alert, hse


@pytest.mark.parametrize(
    "fields",
    [
        {"decision": "rejected", "reject_reason": "ppe_worn_not_detected", "comment": "casque porté"},
        {"decision": "rejected", "reject_reason": "other", "comment": "reflet sur la vitre"},
        {"decision": "corrected", "corrected_ppe": "vest"},
        {"decision": "confirmed", "comment": "vérifié sur place"},
    ],
)
def test_decision_valide_acceptee(db, alert_and_hse, fields):
    alert, hse = alert_and_hse
    db.add(AlertValidation(alert_id=alert.alert_id, validated_by=hse.id, **fields))
    db.flush()


@pytest.mark.parametrize(
    "fields",
    [
        {"decision": "rejected"},                                          # rejet sans motif
        {"decision": "rejected", "reject_reason": "other"},                # « autre » sans commentaire
        {"decision": "rejected", "reject_reason": "other", "comment": "   "},
        {"decision": "rejected", "reject_reason": "il pleuvait"},          # motif inconnu
        {"decision": "corrected"},                                         # correction sans EPI
        {"decision": "confirmed", "reject_reason": "not_a_person"},        # motif sans rejet
        {"decision": "confirmed", "corrected_ppe": "vest"},                # EPI corrigé sans correction
        {"decision": "confirmed", "comment": "x" * 1001},
        {"decision": "pending"},
    ],
)
def test_decision_invalide_refusee(db, alert_and_hse, fields):
    alert, hse = alert_and_hse
    assert_refused(db, AlertValidation(alert_id=alert.alert_id, validated_by=hse.id, **fields))


def test_historique_en_ajout_seul(db, alert_and_hse):
    alert, hse = alert_and_hse
    db.add(AlertValidation(alert_id=alert.alert_id, decision="confirmed", validated_by=hse.id))
    db.flush()
    assert_sql_refused(db, "UPDATE alert_validations SET comment = 'modifié'", match="ajout seul")
    assert_sql_refused(db, "DELETE FROM alert_validations", match="ajout seul")


def test_changer_d_avis_ajoute_une_decision(db, alert_and_hse):
    alert, hse = alert_and_hse
    db.add(AlertValidation(alert_id=alert.alert_id, decision="confirmed", validated_by=hse.id,
                           validated_at=NOW))
    db.add(AlertValidation(alert_id=alert.alert_id, decision="rejected", validated_by=hse.id,
                           reject_reason="ppe_worn_not_detected", validated_at=NOW + timedelta(minutes=5)))
    alert.status = "rejected"
    db.flush()
    db.refresh(alert)
    assert [v.decision for v in alert.validations] == ["confirmed", "rejected"]


# --- Réversibilité (en dernier : défait puis refait tout le schéma) ------------------------


def test_migrations_reversibles(db_url, engine):
    cfg = alembic_config(db_url)
    command.downgrade(cfg, "base")
    assert not TABLES & set(inspect(engine).get_table_names())
    command.upgrade(cfg, "head")
    assert TABLES <= set(inspect(engine).get_table_names())
