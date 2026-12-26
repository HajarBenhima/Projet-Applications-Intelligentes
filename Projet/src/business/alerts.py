"""Alertes : consultation, validation par le responsable HSE, images justificatives (ADR 023, ADR 025).

- Validation : chaque décision (confirmer, rejeter avec motif, corriger l'EPI) est **ajoutée** à
  `alert_validations` (historique en ajout seul) et le statut de l'alerte est mis à jour **dans la
  même transaction**.
- Images justificatives : servies seulement si elles sont dans le dossier des images
  (`SAFETY_EVIDENCE_DIR`, défaut `data/evidence`) ; conservées `SAFETY_EVIDENCE_RETENTION_DAYS`
  jours (défaut 365), sauf si elles sont mises sous conservation pour incident.
"""

from __future__ import annotations

import os
import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from src.business.models import Alert, AlertValidation, AnalysisSession, User

DEFAULT_EVIDENCE_DIR = "data/evidence"
DEFAULT_RETENTION_DAYS = 365
MAX_PAGE_SIZE = 100


class AlertNotFound(KeyError):
    def __str__(self) -> str:
        return self.args[0]


class EvidenceUnavailable(Exception):
    """Image justificative supprimée (purge ou suppression manuelle), absente du disque, ou hors du
    dossier des images (refusée par sécurité)."""


class EvidenceHeld(Exception):
    """Image sous conservation pour incident : elle ne peut pas être supprimée."""


class InvalidDecision(ValueError):
    """Décision incohérente avec l'alerte (ex. EPI corrigé identique à l'EPI signalé)."""


# --- Configuration ---------------------------------------------------------------------------


def evidence_dir() -> Path:
    return Path(os.getenv("SAFETY_EVIDENCE_DIR", DEFAULT_EVIDENCE_DIR))


def retention_days() -> int:
    days = int(os.getenv("SAFETY_EVIDENCE_RETENTION_DAYS", str(DEFAULT_RETENTION_DAYS)))
    if days < 1:
        raise ValueError("SAFETY_EVIDENCE_RETENTION_DAYS doit être ≥ 1")
    return days


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _iso(value: datetime | None) -> str | None:
    if value is None:
        return None
    return value.astimezone(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")


# --- Lecture -----------------------------------------------------------------------------------


def effective_ppe():
    """EPI réellement en cause : l'EPI corrigé s'il existe, sinon l'EPI signalé (docs/database.md)."""
    return func.coalesce(Alert.corrected_ppe, Alert.ppe)


def is_held(alert: Alert) -> bool:
    return alert.evidence_hold_at is not None and alert.evidence_hold_released_at is None


def _alert_to_dict(alert: Alert) -> dict[str, Any]:
    return {
        "alert_id": str(alert.alert_id),
        "session_id": str(alert.session_id),
        "zone_id": alert.zone_id,
        "track_id": alert.track_id,
        "person_label": f"Person {alert.track_id}",
        "ppe": alert.ppe,
        "corrected_ppe": alert.corrected_ppe,
        "effective_ppe": alert.corrected_ppe or alert.ppe,
        "confidence": alert.confidence,
        "timestamp": _iso(alert.timestamp),
        "frame_idx": alert.frame_idx,
        "video_time_s": alert.video_time_s,
        "status": alert.status,
        "evidence_available": alert.evidence_deleted_at is None,
        "evidence_deleted_at": _iso(alert.evidence_deleted_at),
        "evidence_held": is_held(alert),
    }


@dataclass
class AlertFilters:
    start: datetime | None = None      # inclus
    end: datetime | None = None        # exclu
    zone_id: str | None = None
    ppe: str | None = None             # EPI effectif
    status: str | None = None


def list_alerts(db: Session, filters: AlertFilters, page: int = 1, page_size: int = 20) -> dict[str, Any]:
    """Alertes filtrées, de la plus récente à la plus ancienne, par pages."""
    conditions = []
    if filters.start is not None:
        conditions.append(Alert.timestamp >= filters.start)
    if filters.end is not None:
        conditions.append(Alert.timestamp < filters.end)
    if filters.zone_id:
        conditions.append(Alert.zone_id == filters.zone_id)
    if filters.ppe:
        conditions.append(effective_ppe() == filters.ppe)
    if filters.status:
        conditions.append(Alert.status == filters.status)
    page_size = max(1, min(page_size, MAX_PAGE_SIZE))
    total = db.scalar(select(func.count()).select_from(Alert).where(*conditions))
    rows = db.scalars(
        select(Alert).where(*conditions)
        .order_by(Alert.timestamp.desc(), Alert.alert_id)
        .offset((max(page, 1) - 1) * page_size).limit(page_size)
    )
    return {"items": [_alert_to_dict(a) for a in rows], "total": total, "page": max(page, 1), "page_size": page_size}


def get_alert_row(db: Session, alert_id: str | uuid.UUID) -> Alert:
    try:
        key = alert_id if isinstance(alert_id, uuid.UUID) else uuid.UUID(str(alert_id))
    except ValueError:
        raise AlertNotFound(f"Alerte inconnue : {alert_id}") from None
    alert = db.get(Alert, key)
    if alert is None:
        raise AlertNotFound(f"Alerte inconnue : {alert_id}")
    return alert


def get_alert(db: Session, alert_id: str | uuid.UUID) -> dict[str, Any]:
    """Détail : l'alerte, sa session d'analyse, l'historique des décisions et la conservation."""
    alert = get_alert_row(db, alert_id)
    session = db.get(AnalysisSession, alert.session_id)
    names = dict(db.execute(select(User.id, User.username)).tuples().all())
    history = db.scalars(
        select(AlertValidation).where(AlertValidation.alert_id == alert.alert_id)
        .order_by(AlertValidation.validated_at, AlertValidation.id)
    )
    return {
        **_alert_to_dict(alert),
        "session": {
            "source_type": session.source_type,
            "started_at": _iso(session.started_at),
            "zone_rules": session.zone_rules,
        },
        "validations": [
            {"decision": v.decision, "corrected_ppe": v.corrected_ppe, "reject_reason": v.reject_reason,
             "comment": v.comment, "validated_by": names.get(v.validated_by), "validated_at": _iso(v.validated_at)}
            for v in history
        ],
        "evidence_hold": None if alert.evidence_hold_at is None else {
            "reason": alert.evidence_hold_reason,
            "held_by": names.get(alert.evidence_hold_by),
            "held_at": _iso(alert.evidence_hold_at),
            "released_at": _iso(alert.evidence_hold_released_at),
        },
    }


# --- Validation par le responsable HSE (ADR 023) ----------------------------------------------


def validate_alert(
    db: Session,
    alert_id: str | uuid.UUID,
    user: User,
    decision: str,
    corrected_ppe: str | None = None,
    reject_reason: str | None = None,
    comment: str | None = None,
) -> dict[str, Any]:
    """Ajoute une décision à l'historique et met à jour le statut, dans une seule transaction.

    Les règles de cohérence (motif obligatoire pour un rejet, commentaire pour « other », EPI
    corrigé seulement pour une correction) sont aussi des contraintes CHECK de la base."""
    alert = get_alert_row(db, alert_id)
    if decision == "corrected" and corrected_ppe == alert.ppe:
        raise InvalidDecision(f"L'EPI corrigé doit être différent de l'EPI signalé ({alert.ppe})")
    db.add(AlertValidation(alert_id=alert.alert_id, decision=decision, corrected_ppe=corrected_ppe,
                           reject_reason=reject_reason, comment=comment or None, validated_by=user.id))
    alert.status = decision
    alert.corrected_ppe = corrected_ppe if decision == "corrected" else None
    db.commit()
    return get_alert(db, alert.alert_id)


# --- Images justificatives (CDC §9, ADR 025) ---------------------------------------------------


def evidence_file(alert: Alert) -> Path:
    """Chemin de l'image, **seulement** s'il est à l'intérieur du dossier des images.

    Protection contre la traversée de répertoire : un `evidence_path` modifié en base
    (`../../.env`, chemin absolu…) ne permet jamais de lire un autre fichier du serveur."""
    if alert.evidence_deleted_at is not None:
        raise EvidenceUnavailable("Image justificative supprimée (durée de conservation dépassée ou suppression manuelle)")
    root = evidence_dir().resolve()
    path = Path(alert.evidence_path).resolve()
    if not path.is_relative_to(root) or path.suffix.lower() not in {".jpg", ".jpeg"}:
        raise EvidenceUnavailable("Chemin d'image refusé : hors du dossier des images justificatives")
    if not path.is_file():
        raise EvidenceUnavailable("Image justificative introuvable sur le disque")
    return path


def _remove_file(alert: Alert) -> None:
    """Supprime le fichier s'il est bien dans le dossier des images (jamais ailleurs)."""
    root = evidence_dir().resolve()
    path = Path(alert.evidence_path).resolve()
    if path.is_relative_to(root):
        path.unlink(missing_ok=True)


def hold_evidence(db: Session, alert_id: str | uuid.UUID, user: User, reason: str) -> dict[str, Any]:
    """Met l'image sous conservation pour incident : exclue de la purge, suppression refusée."""
    user_id = user.id      # lu avant toute modification : son rechargement ne doit pas enregistrer une alerte à moitié remplie
    alert = get_alert_row(db, alert_id)
    if alert.evidence_deleted_at is not None:
        raise EvidenceUnavailable("Image déjà supprimée : impossible de la conserver")
    alert.evidence_hold_reason = reason.strip()
    alert.evidence_hold_by = user_id
    alert.evidence_hold_at = _now()
    alert.evidence_hold_released_at = None
    db.commit()
    return get_alert(db, alert.alert_id)


def release_evidence(db: Session, alert_id: str | uuid.UUID) -> dict[str, Any]:
    """Lève la conservation : l'image reprend la durée de conservation normale (le motif reste tracé)."""
    alert = get_alert_row(db, alert_id)
    if is_held(alert):
        alert.evidence_hold_released_at = _now()
        db.commit()
    return get_alert(db, alert.alert_id)


def delete_evidence(db: Session, alert_id: str | uuid.UUID) -> None:
    """Suppression manuelle de l'image (l'alerte et son historique restent). Refusée si conservée."""
    alert = get_alert_row(db, alert_id)
    if is_held(alert):
        raise EvidenceHeld("Image sous conservation pour incident : lever la conservation avant de la supprimer")
    if alert.evidence_deleted_at is None:
        _remove_file(alert)
        alert.evidence_deleted_at = _now()
        db.commit()


def purge_evidence(db: Session, now: datetime | None = None, days: int | None = None) -> int:
    """Supprime les images plus anciennes que la durée de conservation, sauf celles sous conservation.
    Renvoie le nombre d'images supprimées. Les alertes et leur historique sont conservés."""
    limit = (now or _now()) - timedelta(days=days if days is not None else retention_days())
    held = (Alert.evidence_hold_at.is_not(None)) & (Alert.evidence_hold_released_at.is_(None))
    expired = list(db.scalars(select(Alert).where(
        Alert.timestamp < limit, Alert.evidence_deleted_at.is_(None), ~held)))
    for alert in expired:
        _remove_file(alert)
        alert.evidence_deleted_at = _now()
    db.commit()
    return len(expired)
