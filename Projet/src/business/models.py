"""Modèles SQLAlchemy du schéma C6 (référence : docs/database.md).

Les noms de colonnes reprennent les champs JSON des contrats C2 et C3. Les règles
importantes sont des contraintes CHECK : la base refuse elle-même une donnée incohérente.
"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    DateTime,
    Double,
    ForeignKey,
    Index,
    Integer,
    MetaData,
    Text,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import ARRAY, JSONB, UUID
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship

# --- Valeurs autorisées (mêmes noms que les contrats) -------------------------------

PPE = ("helmet", "vest")                                   # classes C1
ROLES = ("hse", "admin")                                   # CDC §2
SOURCE_TYPES = ("image", "video", "webcam")                # C2
SESSION_STATUSES = ("processing", "done", "failed")        # C2
STATES = ("compliant", "non_compliant", "uncertain")       # C2
ALERT_STATUSES = ("pending", "confirmed", "rejected", "corrected")
DECISIONS = ("confirmed", "rejected", "corrected")
REJECT_REASONS = ("ppe_worn_not_detected", "wrong_association", "not_a_person", "other")
SESSION_COUNTS = ("n_frames", "n_persons", "n_compliant", "n_non_compliant", "n_uncertain", "n_alerts")

PPE_ARRAY = "ARRAY[" + ", ".join(f"'{p}'" for p in PPE) + "]::text[]"


def one_of(column: str, values: tuple[str, ...]) -> str:
    """Condition SQL : `column IN ('a', 'b')`."""
    return f"{column} IN (" + ", ".join(f"'{v}'" for v in values) + ")"


# Noms de contraintes stables : indispensables pour que les migrations Alembic restent lisibles.
NAMING_CONVENTION = {
    "ix": "ix_%(column_0_label)s",
    "uq": "uq_%(table_name)s_%(column_0_name)s",
    "ck": "ck_%(table_name)s_%(constraint_name)s",
    "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
    "pk": "pk_%(table_name)s",
}


class Base(DeclarativeBase):
    metadata = MetaData(naming_convention=NAMING_CONVENTION)


TZ = DateTime(timezone=True)  # timestamptz : dates en UTC avec fuseau


# --- users ----------------------------------------------------------------------------


class User(Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    username: Mapped[str] = mapped_column(Text, unique=True)
    password_hash: Mapped[str] = mapped_column(Text)  # bcrypt, jamais le mot de passe en clair
    role: Mapped[str] = mapped_column(Text)
    active: Mapped[bool] = mapped_column(Boolean, server_default=text("true"))
    created_at: Mapped[datetime] = mapped_column(TZ, server_default=func.now())

    __table_args__ = (
        CheckConstraint("char_length(username) BETWEEN 3 AND 50", name="username_length"),
        CheckConstraint(one_of("role", ROLES), name="role"),
    )


# --- zones (C3) -------------------------------------------------------------------------


class Zone(Base):
    __tablename__ = "zones"

    zone_id: Mapped[str] = mapped_column(Text, primary_key=True)
    name: Mapped[str] = mapped_column(Text)
    required_ppe: Mapped[list[str]] = mapped_column(ARRAY(Text))
    conf_threshold: Mapped[float] = mapped_column(Double)
    persistence_s: Mapped[float] = mapped_column(Double)
    cooldown_s: Mapped[float] = mapped_column(Double)
    active: Mapped[bool] = mapped_column(Boolean, server_default=text("true"))
    updated_at: Mapped[datetime] = mapped_column(TZ, server_default=func.now())
    updated_by: Mapped[int | None] = mapped_column(ForeignKey("users.id"))

    __table_args__ = (
        CheckConstraint("zone_id ~ '^[a-z0-9-]{2,32}$'", name="zone_id_format"),
        CheckConstraint("char_length(name) BETWEEN 1 AND 80", name="name_length"),
        CheckConstraint(
            f"cardinality(required_ppe) >= 1 AND required_ppe <@ {PPE_ARRAY}", name="required_ppe"
        ),
        CheckConstraint("conf_threshold > 0 AND conf_threshold < 1", name="conf_threshold"),
        CheckConstraint("persistence_s >= 0 AND cooldown_s >= 0", name="durations"),
    )


# --- analysis_sessions (C2 : résumé de session) ----------------------------------------


class AnalysisSession(Base):
    __tablename__ = "analysis_sessions"

    session_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True)
    source_type: Mapped[str] = mapped_column(Text)
    zone_id: Mapped[str] = mapped_column(ForeignKey("zones.zone_id"))
    zone_rules: Mapped[dict[str, Any]] = mapped_column(JSONB)  # copie des 6 champs C3 au démarrage
    status: Mapped[str] = mapped_column(Text, server_default=text("'processing'"))
    error: Mapped[str | None] = mapped_column(Text)
    started_at: Mapped[datetime] = mapped_column(TZ)
    ended_at: Mapped[datetime | None] = mapped_column(TZ)
    n_frames: Mapped[int | None] = mapped_column(Integer)
    n_persons: Mapped[int | None] = mapped_column(Integer)
    n_compliant: Mapped[int | None] = mapped_column(Integer)
    n_non_compliant: Mapped[int | None] = mapped_column(Integer)
    n_uncertain: Mapped[int | None] = mapped_column(Integer)
    n_alerts: Mapped[int | None] = mapped_column(Integer)
    created_by: Mapped[int | None] = mapped_column(ForeignKey("users.id"))

    results: Mapped[list[PersonResult]] = relationship(back_populates="session", passive_deletes=True)
    alerts: Mapped[list[Alert]] = relationship(back_populates="session")

    __table_args__ = (
        CheckConstraint(one_of("source_type", SOURCE_TYPES), name="source_type"),
        CheckConstraint(one_of("status", SESSION_STATUSES), name="status"),
        CheckConstraint("status = 'failed' OR error IS NULL", name="error_only_if_failed"),
        CheckConstraint("ended_at IS NULL OR ended_at >= started_at", name="ended_after_started"),
        CheckConstraint(
            " AND ".join(f"({c} IS NULL OR {c} >= 0)" for c in SESSION_COUNTS), name="counts_positive"
        ),
        Index("ix_analysis_sessions_started_at", "started_at"),
        Index("ix_analysis_sessions_zone_id", "zone_id"),
    )


# --- person_results (C2 : résultat par personne) ---------------------------------------


class PersonResult(Base):
    __tablename__ = "person_results"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    session_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("analysis_sessions.session_id", ondelete="CASCADE")
    )
    frame_idx: Mapped[int] = mapped_column(Integer)
    timestamp: Mapped[datetime] = mapped_column(TZ)
    video_time_s: Mapped[float] = mapped_column(Double)
    track_id: Mapped[int] = mapped_column(Integer)
    bbox: Mapped[list[float]] = mapped_column(ARRAY(Double))
    person_conf: Mapped[float] = mapped_column(Double)
    state: Mapped[str] = mapped_column(Text)
    ppe_detected: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, server_default=text("'[]'::jsonb"))
    ppe_missing: Mapped[list[str]] = mapped_column(ARRAY(Text), server_default=text("'{}'::text[]"))
    ppe_uncertain: Mapped[list[str]] = mapped_column(ARRAY(Text), server_default=text("'{}'::text[]"))
    reason: Mapped[str] = mapped_column(Text, server_default=text("''"))

    session: Mapped[AnalysisSession] = relationship(back_populates="results")

    __table_args__ = (
        CheckConstraint("frame_idx >= 0 AND video_time_s >= 0", name="positions"),
        CheckConstraint("track_id >= 1", name="track_id"),
        CheckConstraint("cardinality(bbox) = 4", name="bbox"),
        CheckConstraint("person_conf >= 0 AND person_conf <= 1", name="person_conf"),
        CheckConstraint(one_of("state", STATES), name="state"),
        CheckConstraint(f"ppe_missing <@ {PPE_ARRAY} AND ppe_uncertain <@ {PPE_ARRAY}", name="ppe_lists"),
        Index("ix_person_results_session_track", "session_id", "track_id"),
        Index("ix_person_results_session_frame", "session_id", "frame_idx"),
    )


# --- alerts (C2 : événement d'alerte) ----------------------------------------------------


class Alert(Base):
    __tablename__ = "alerts"

    alert_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True)
    session_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("analysis_sessions.session_id", ondelete="RESTRICT")
    )
    zone_id: Mapped[str] = mapped_column(ForeignKey("zones.zone_id"))
    track_id: Mapped[int] = mapped_column(Integer)
    ppe: Mapped[str] = mapped_column(Text)  # EPI signalé par le système, jamais modifié
    confidence: Mapped[float] = mapped_column(Double)
    timestamp: Mapped[datetime] = mapped_column(TZ)
    frame_idx: Mapped[int] = mapped_column(Integer)
    video_time_s: Mapped[float] = mapped_column(Double)
    evidence_path: Mapped[str] = mapped_column(Text)
    evidence_deleted_at: Mapped[datetime | None] = mapped_column(TZ)
    # Conservation pour incident (ADR 025) : image exclue de la purge tant que la conservation n'est pas levée
    evidence_hold_reason: Mapped[str | None] = mapped_column(Text)
    evidence_hold_by: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    evidence_hold_at: Mapped[datetime | None] = mapped_column(TZ)
    evidence_hold_released_at: Mapped[datetime | None] = mapped_column(TZ)
    status: Mapped[str] = mapped_column(Text, server_default=text("'pending'"))
    corrected_ppe: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(TZ, server_default=func.now())

    session: Mapped[AnalysisSession] = relationship(back_populates="alerts")
    validations: Mapped[list[AlertValidation]] = relationship(
        back_populates="alert", order_by="AlertValidation.validated_at"
    )

    __table_args__ = (
        CheckConstraint("track_id >= 1", name="track_id"),
        CheckConstraint(one_of("ppe", PPE), name="ppe"),
        CheckConstraint("confidence >= 0 AND confidence <= 1", name="confidence"),
        CheckConstraint("frame_idx >= 0 AND video_time_s >= 0", name="positions"),
        CheckConstraint(one_of("status", ALERT_STATUSES), name="status"),
        CheckConstraint(f"corrected_ppe IS NULL OR {one_of('corrected_ppe', PPE)}", name="corrected_ppe"),
        CheckConstraint("(status = 'corrected') = (corrected_ppe IS NOT NULL)", name="corrected_iff_ppe"),
        CheckConstraint("corrected_ppe IS NULL OR corrected_ppe <> ppe", name="corrected_ppe_differs"),
        CheckConstraint(
            "(evidence_hold_at IS NULL) = (evidence_hold_reason IS NULL) "
            "AND (evidence_hold_at IS NULL) = (evidence_hold_by IS NULL)",
            name="hold_fields",
        ),
        CheckConstraint(
            "evidence_hold_reason IS NULL OR char_length(btrim(evidence_hold_reason)) BETWEEN 1 AND 500",
            name="hold_reason",
        ),
        CheckConstraint(
            "evidence_hold_released_at IS NULL "
            "OR (evidence_hold_at IS NOT NULL AND evidence_hold_released_at >= evidence_hold_at)",
            name="hold_release",
        ),
        # Une image sous conservation ne peut pas être supprimée (vérifié par la base elle-même)
        CheckConstraint(
            "evidence_deleted_at IS NULL OR evidence_hold_at IS NULL OR evidence_hold_released_at IS NOT NULL",
            name="no_delete_while_held",
        ),
        Index("ix_alerts_timestamp", "timestamp"),
        Index("ix_alerts_zone_timestamp", "zone_id", "timestamp"),
        Index("ix_alerts_status", "status"),
        Index("ix_alerts_ppe", "ppe"),
        Index("ix_alerts_session_id", "session_id"),
    )


# --- alert_validations (historique, en ajout seul) ---------------------------------------


class AlertValidation(Base):
    __tablename__ = "alert_validations"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    alert_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("alerts.alert_id", ondelete="RESTRICT"))
    decision: Mapped[str] = mapped_column(Text)
    corrected_ppe: Mapped[str | None] = mapped_column(Text)
    reject_reason: Mapped[str | None] = mapped_column(Text)
    comment: Mapped[str | None] = mapped_column(Text)
    validated_by: Mapped[int] = mapped_column(ForeignKey("users.id"))
    validated_at: Mapped[datetime] = mapped_column(TZ, server_default=func.now())

    alert: Mapped[Alert] = relationship(back_populates="validations")

    __table_args__ = (
        CheckConstraint(one_of("decision", DECISIONS), name="decision"),
        CheckConstraint(f"corrected_ppe IS NULL OR {one_of('corrected_ppe', PPE)}", name="corrected_ppe"),
        CheckConstraint(
            f"reject_reason IS NULL OR {one_of('reject_reason', REJECT_REASONS)}", name="reject_reason"
        ),
        CheckConstraint("(decision = 'corrected') = (corrected_ppe IS NOT NULL)", name="corrected_iff_ppe"),
        CheckConstraint("(decision = 'rejected') = (reject_reason IS NOT NULL)", name="rejected_iff_reason"),
        CheckConstraint(
            "reject_reason IS DISTINCT FROM 'other' OR char_length(btrim(coalesce(comment, ''))) > 0",
            name="other_needs_comment",
        ),
        CheckConstraint("comment IS NULL OR char_length(comment) <= 1000", name="comment_length"),
        Index("ix_alert_validations_alert_id", "alert_id"),
    )
