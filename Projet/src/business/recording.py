"""Enregistrement en base des objets produits par le pipeline vision (contrat C2 → schéma C6).

Le pipeline (piste Manal) garde ses sessions en mémoire ; ces fonctions les rendent durables.
Elles reçoivent **les dictionnaires C2 tels quels** (`VisionSession.results`, `.alerts`,
`.summary()`) et sont appelées par appel Python direct, sans HTTP (backend unique, ADR 020) :

    from src.business import recording

    recording.start_session(session.session_id, "video", zone.zone_id, session.started_at)
    recording.record_results(out.results)          # à chaque frame gardée (out.stored)
    for alert in out.alerts:
        recording.record_alert(alert)              # dès qu'une alerte est émise
    recording.finish_session(session.finish())     # résumé C2 en fin d'analyse
    # en cas d'erreur :  recording.fail_session(session.session_id, str(exc))

    recording.record_image_analysis(summary, results, alerts)   # image fixe : tout d'un coup

Règles :
- la session copie les règles de la zone **au démarrage** (`zone_rules`, C3) : une zone modifiée
  ensuite ne change pas l'interprétation des alertes déjà produites ;
- une zone inconnue ou inactive est refusée (ZoneNotFound, C3) ;
- chaque fonction est **idempotente** : rappeler `start_session` ou `record_alert` avec le même
  identifiant ne crée pas de doublon (utile si le pipeline réessaie après une erreur réseau) ;
- les alertes arrivent toujours avec `status = "pending"` : seul le responsable HSE les valide.
"""

from __future__ import annotations

import uuid
from collections.abc import Generator, Iterable
from contextlib import contextmanager
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import insert
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session

from src.business.db import session_factory
from src.business.models import Alert, AnalysisSession, PersonResult
from src.business.zones import ZoneNotFound, get_zone_row, zone_rules  # noqa: F401 (ZoneNotFound réexportée)

SUMMARY_COUNTS = ("n_frames", "n_persons", "n_compliant", "n_non_compliant", "n_uncertain", "n_alerts")


class SessionNotFound(KeyError):
    """Session d'analyse absente de la base (start_session n'a pas été appelé)."""

    def __str__(self) -> str:
        return self.args[0]


@contextmanager
def _transaction(db: Session | None) -> Generator[Session, None, None]:
    """Une transaction : tout est enregistré, ou rien (rollback en cas d'erreur)."""
    if db is not None:
        try:
            yield db
            db.commit()
        except Exception:
            db.rollback()
            raise
    else:
        with session_factory()() as own, own.begin():
            yield own


def parse_time(value: str | datetime) -> datetime:
    """Date ISO 8601 de C2 (`2026-12-14T10:32:05.120Z`) → datetime UTC."""
    if isinstance(value, datetime):
        return value if value.tzinfo else value.replace(tzinfo=timezone.utc)
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


def _uuid(value: str | uuid.UUID) -> uuid.UUID:
    return value if isinstance(value, uuid.UUID) else uuid.UUID(str(value))


def _session_row(db: Session, session_id: str | uuid.UUID) -> AnalysisSession:
    row = db.get(AnalysisSession, _uuid(session_id))
    if row is None:
        raise SessionNotFound(f"Session d'analyse inconnue : {session_id} (appeler start_session d'abord)")
    return row


def _result_values(result: dict[str, Any]) -> dict[str, Any]:
    # Conversion explicite en types Python : le pipeline peut fournir des nombres numpy
    return {
        "session_id": _uuid(result["session_id"]),
        "frame_idx": int(result["frame_idx"]),
        "timestamp": parse_time(result["timestamp"]),
        "video_time_s": float(result["video_time_s"]),
        "track_id": int(result["track_id"]),
        "bbox": [float(v) for v in result["bbox"]],
        "person_conf": float(result["person_conf"]),
        "state": result["state"],
        "ppe_detected": [{"ppe": d["ppe"], "conf": float(d["conf"])} for d in result["ppe_detected"]],
        "ppe_missing": list(result["ppe_missing"]),
        "ppe_uncertain": list(result["ppe_uncertain"]),
        "reason": result["reason"],
    }


def _alert_values(alert: dict[str, Any]) -> dict[str, Any]:
    if alert.get("status", "pending") != "pending":
        raise ValueError("une alerte du pipeline arrive toujours avec status = pending")
    return {
        "alert_id": _uuid(alert["alert_id"]),
        "session_id": _uuid(alert["session_id"]),
        "zone_id": alert["zone_id"],
        "track_id": int(alert["track_id"]),
        "ppe": alert["ppe"],
        "confidence": float(alert["confidence"]),
        "timestamp": parse_time(alert["timestamp"]),
        "frame_idx": int(alert["frame_idx"]),
        "video_time_s": float(alert["video_time_s"]),
        "evidence_path": alert["evidence_path"],
    }


# --- Opérations dans une transaction donnée (internes) ---------------------------------------


def _start(s: Session, session_id, source_type: str, zone_id: str, started_at, created_by: int | None) -> None:
    rules = zone_rules(get_zone_row(s, zone_id, active_only=True))   # ZoneNotFound si inconnue ou inactive
    s.execute(pg_insert(AnalysisSession).values(
        session_id=_uuid(session_id), source_type=source_type, zone_id=zone_id, zone_rules=rules,
        status="processing", started_at=parse_time(started_at), created_by=created_by,
    ).on_conflict_do_nothing(index_elements=["session_id"]))


def _results(s: Session, rows: list[dict[str, Any]]) -> None:
    for sid in {r["session_id"] for r in rows}:
        _session_row(s, sid)
    s.execute(insert(PersonResult), rows)


def _alert(s: Session, values: dict[str, Any]) -> bool:
    session = _session_row(s, values["session_id"])
    if values["zone_id"] != session.zone_id:
        raise ValueError(f"zone de l'alerte ({values['zone_id']}) différente de celle de la session "
                         f"({session.zone_id})")
    # RETURNING ne renvoie une ligne que si l'insertion a vraiment eu lieu (pas en cas de doublon)
    inserted = s.execute(pg_insert(Alert).values(**values)
                         .on_conflict_do_nothing(index_elements=["alert_id"])
                         .returning(Alert.alert_id)).first()
    return inserted is not None


def _finish(s: Session, summary: dict[str, Any]) -> None:
    session = _session_row(s, summary["session_id"])
    for field in SUMMARY_COUNTS:
        setattr(session, field, int(summary[field]))
    session.ended_at = parse_time(summary["ended_at"])
    session.status, session.error = "done", None


# --- API pour le pipeline (une transaction par appel) -----------------------------------------


def start_session(
    session_id: str | uuid.UUID,
    source_type: str,
    zone_id: str,
    started_at: str | datetime,
    created_by: int | None = None,
    db: Session | None = None,
) -> None:
    """Crée la session d'analyse (`processing`) avec la copie des règles de la zone active."""
    with _transaction(db) as s:
        _start(s, session_id, source_type, zone_id, started_at, created_by)


def record_results(results: Iterable[dict[str, Any]], db: Session | None = None) -> int:
    """Enregistre des résultats par personne (C2). Renvoie le nombre de lignes ajoutées."""
    rows = [_result_values(r) for r in results]
    if rows:
        with _transaction(db) as s:
            _results(s, rows)
    return len(rows)


def record_alert(alert: dict[str, Any], db: Session | None = None) -> bool:
    """Enregistre une alerte C2 (`pending`). Renvoie False si elle existait déjà (aucun doublon)."""
    values = _alert_values(alert)
    with _transaction(db) as s:
        return _alert(s, values)


def finish_session(summary: dict[str, Any], db: Session | None = None) -> None:
    """Complète la session avec le résumé C2 (`VisionSession.finish()`) et la passe à `done`."""
    with _transaction(db) as s:
        _finish(s, summary)


def fail_session(session_id: str | uuid.UUID, error: str, db: Session | None = None) -> None:
    """Marque la session `failed` avec son message d'erreur (C2)."""
    with _transaction(db) as s:
        session = _session_row(s, session_id)
        session.status, session.error = "failed", error[:2000]
        session.ended_at = session.ended_at or datetime.now(timezone.utc)


def record_image_analysis(
    summary: dict[str, Any],
    results: Iterable[dict[str, Any]],
    alerts: Iterable[dict[str, Any]],
    created_by: int | None = None,
    db: Session | None = None,
) -> None:
    """Image fixe : session, résultats, alertes et résumé enregistrés **en une seule transaction**
    (réponse `{summary, results, alerts}` de `POST /api/analysis/image`)."""
    rows = [_result_values(r) for r in results]
    alert_rows = [_alert_values(a) for a in alerts]
    with _transaction(db) as s:
        _start(s, summary["session_id"], summary["source_type"], summary["zone_id"], summary["started_at"],
               created_by)
        if rows:
            _results(s, rows)
        for values in alert_rows:
            _alert(s, values)
        _finish(s, summary)
