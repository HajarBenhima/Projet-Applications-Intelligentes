"""Routes des alertes : consultation, validation et images justificatives (ADR 023, ADR 025).

Toutes réservées au **responsable HSE** (CDC §2) : `401` sans connexion, `403` pour un administrateur.

- `GET    /api/alerts`                         : liste filtrée et paginée
- `GET    /api/alerts/{alert_id}`              : détail + historique des décisions
- `POST   /api/alerts/{alert_id}/validations`  : confirmer, rejeter (avec motif) ou corriger l'EPI
- `GET    /api/alerts/{alert_id}/evidence`     : image justificative (JPEG, accès protégé)
- `DELETE /api/alerts/{alert_id}/evidence`     : suppression manuelle de l'image
- `PUT    /api/alerts/{alert_id}/evidence/hold`: mise sous conservation pour incident
- `DELETE /api/alerts/{alert_id}/evidence/hold`: levée de la conservation

La documentation interactive est générée par FastAPI dans `/docs`.
"""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query, status
from fastapi.responses import FileResponse
from pydantic import BaseModel, ConfigDict, Field, model_validator
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from src.business import alerts as service
from src.business.auth import require_hse
from src.business.db import get_db
from src.business.models import User

router = APIRouter(prefix="/api/alerts", tags=["alerts"])

Ppe = Literal["helmet", "vest"]
Status = Literal["pending", "confirmed", "rejected", "corrected"]
Decision = Literal["confirmed", "rejected", "corrected"]
RejectReason = Literal["ppe_worn_not_detected", "wrong_association", "not_a_person", "other"]

EXAMPLE_ALERT = {
    "alert_id": "b71e0c4a-2f6d-4a8e-9d0b-5c3e7a91f4d2", "session_id": "3f2b9c1e-8a47-4d1b-9c55-0e6a1f2d7b10",
    "zone_id": "chantier", "track_id": 2, "person_label": "Person 2", "ppe": "helmet", "corrected_ppe": None,
    "effective_ppe": "helmet", "confidence": 0.86, "timestamp": "2026-12-14T10:32:07.480Z", "frame_idx": 139,
    "video_time_s": 4.63, "status": "pending", "evidence_available": True, "evidence_deleted_at": None,
    "evidence_held": False,
}
EXAMPLE_DETAIL = {
    **EXAMPLE_ALERT, "status": "rejected",
    "session": {"source_type": "video", "started_at": "2026-12-14T10:32:00.950Z",
                "zone_rules": {"zone_id": "chantier", "name": "Chantier - gros oeuvre",
                               "required_ppe": ["helmet", "vest"], "conf_threshold": 0.4,
                               "persistence_s": 2.0, "cooldown_s": 60.0}},
    "validations": [
        {"decision": "confirmed", "corrected_ppe": None, "reject_reason": None, "comment": None,
         "validated_by": "hse.dupont", "validated_at": "2026-12-14T11:02:10.000Z"},
        {"decision": "rejected", "corrected_ppe": None, "reject_reason": "ppe_worn_not_detected",
         "comment": "Casque visible sur la vidéo complète", "validated_by": "hse.dupont",
         "validated_at": "2026-12-14T11:20:41.000Z"},
    ],
    "evidence_hold": None,
}
HSE_ERRORS = {
    401: {"description": "Non connecté.", "content": {"application/json": {"example": {"detail": "Connexion requise"}}}},
    403: {"description": "Réservé au responsable HSE (un administrateur ne consulte ni ne valide les alertes).",
          "content": {"application/json": {"example": {"detail": "Accès réservé au rôle : hse"}}}},
    503: {"description": "Base de données indisponible (PostgreSQL arrêté)."},
}
NOT_FOUND = {404: {"description": "Alerte inconnue.",
                   "content": {"application/json": {"example": {"detail": "Alerte inconnue : b71e0c4a-…"}}}}}


class AlertOut(BaseModel):
    alert_id: str
    session_id: str
    zone_id: str
    track_id: int = Field(..., description="Identifiant temporaire, valable dans la session seulement (aucune identité).")
    person_label: str = Field(..., description="Libellé affiché : « Person 2 ».")
    ppe: str = Field(..., description="EPI signalé par le système (jamais modifié).")
    corrected_ppe: str | None = Field(None, description="EPI réellement manquant, si l'alerte a été corrigée.")
    effective_ppe: str = Field(..., description="EPI retenu pour les statistiques : `corrected_ppe`, sinon `ppe`.")
    confidence: float
    timestamp: str = Field(..., description="Moment de l'alerte (ISO 8601, UTC).")
    frame_idx: int
    video_time_s: float
    status: str = Field(..., description="`pending` (automatique, à vérifier), `confirmed`, `rejected` ou `corrected`.")
    evidence_available: bool = Field(..., description="Faux si l'image a été supprimée (durée de conservation ou suppression manuelle).")
    evidence_deleted_at: str | None = None
    evidence_held: bool = Field(..., description="Vrai si l'image est sous conservation pour incident.")

    model_config = ConfigDict(json_schema_extra={"examples": [EXAMPLE_ALERT]})


class AlertPage(BaseModel):
    items: list[AlertOut]
    total: int = Field(..., description="Nombre total d'alertes correspondant aux filtres.")
    page: int
    page_size: int


class ValidationOut(BaseModel):
    decision: str
    corrected_ppe: str | None
    reject_reason: str | None
    comment: str | None
    validated_by: str | None = Field(None, description="Identifiant du compte HSE.")
    validated_at: str


class SessionInfo(BaseModel):
    source_type: str
    started_at: str
    zone_rules: dict = Field(..., description="Règles de la zone au démarrage de l'analyse (copie C3).")


class HoldOut(BaseModel):
    reason: str
    held_by: str | None
    held_at: str
    released_at: str | None = Field(None, description="Rempli quand la conservation a été levée.")


class AlertDetail(AlertOut):
    session: SessionInfo
    validations: list[ValidationOut] = Field(..., description="Historique complet des décisions, du plus ancien au plus récent.")
    evidence_hold: HoldOut | None

    model_config = ConfigDict(json_schema_extra={"examples": [EXAMPLE_DETAIL]})


class ValidationIn(BaseModel):
    """Décision du responsable HSE (docs/database.md, ADR 023)."""

    decision: Decision = Field(..., description="`confirmed` : l'EPI manque vraiment · `rejected` : fausse alerte · "
                                                "`corrected` : non-conformité réelle, mais mauvais EPI signalé.")
    corrected_ppe: Ppe | None = Field(None, description="Obligatoire pour `corrected`, interdit sinon.")
    reject_reason: RejectReason | None = Field(None, description="Obligatoire pour `rejected`, interdit sinon.")
    comment: str | None = Field(None, max_length=1000, description="Obligatoire si `reject_reason = other`.")

    model_config = ConfigDict(json_schema_extra={"examples": [
        {"decision": "confirmed"},
        {"decision": "rejected", "reject_reason": "ppe_worn_not_detected", "comment": "Casque visible sur la vidéo complète"},
        {"decision": "corrected", "corrected_ppe": "vest"},
    ]})

    @model_validator(mode="after")
    def consistent(self) -> "ValidationIn":
        if self.comment is not None:
            self.comment = self.comment.strip() or None
        if (self.decision == "corrected") != (self.corrected_ppe is not None):
            raise ValueError("`corrected_ppe` est obligatoire pour une correction, et seulement pour elle")
        if (self.decision == "rejected") != (self.reject_reason is not None):
            raise ValueError("`reject_reason` est obligatoire pour un rejet, et seulement pour lui")
        if self.reject_reason == "other" and not self.comment:
            raise ValueError("un commentaire est obligatoire pour le motif « other »")
        return self


class HoldIn(BaseModel):
    reason: str = Field(..., min_length=1, max_length=500,
                        description="Motif de la conservation (ex. « accident du 22/12, enquête en cours »).")

    model_config = ConfigDict(json_schema_extra={"examples": [{"reason": "Accident du 22/12, enquête en cours"}]})


def _not_found(exc: Exception) -> HTTPException:
    return HTTPException(status.HTTP_404_NOT_FOUND, str(exc))


@router.get(
    "",
    response_model=AlertPage,
    summary="Lister les alertes",
    description=(
        "Alertes de la plus récente à la plus ancienne, avec filtres combinables : période "
        "(`start` inclus, `end` exclu), zone, **EPI effectif** (l'EPI corrigé s'il existe) et statut. "
        "`page_size` : 100 au maximum."
    ),
    responses={200: {"content": {"application/json": {"example": {"items": [EXAMPLE_ALERT], "total": 1,
                                                                    "page": 1, "page_size": 20}}}},
               **HSE_ERRORS},
)
def list_alerts(
    start: datetime | None = Query(None, description="Début de période (ISO 8601), inclus."),
    end: datetime | None = Query(None, description="Fin de période (ISO 8601), exclue."),
    zone_id: str | None = Query(None),
    ppe: Ppe | None = Query(None, description="EPI effectif."),
    status_: Status | None = Query(None, alias="status"),
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=service.MAX_PAGE_SIZE),
    db: Session = Depends(get_db),
    _: User = Depends(require_hse),
) -> dict:
    filters = service.AlertFilters(start=start, end=end, zone_id=zone_id, ppe=ppe, status=status_)
    return service.list_alerts(db, filters, page, page_size)


@router.get(
    "/{alert_id}",
    response_model=AlertDetail,
    summary="Détail d'une alerte",
    description="L'alerte, sa session d'analyse (avec les règles de la zone au démarrage), l'historique "
                "complet des décisions et l'éventuelle conservation pour incident.",
    responses={**HSE_ERRORS, **NOT_FOUND},
)
def get_alert(alert_id: str, db: Session = Depends(get_db), _: User = Depends(require_hse)) -> dict:
    try:
        return service.get_alert(db, alert_id)
    except service.AlertNotFound as exc:
        raise _not_found(exc) from exc


@router.post(
    "/{alert_id}/validations",
    response_model=AlertDetail,
    status_code=status.HTTP_201_CREATED,
    summary="Valider une alerte (confirmer, rejeter ou corriger)",
    description=(
        "Ajoute une décision à l'historique (jamais modifié ni supprimé) et met à jour le statut, "
        "**dans la même transaction**. On peut changer d'avis : une nouvelle décision s'ajoute, l'ancienne reste.\n\n"
        "- `confirmed` : l'EPI manque vraiment.\n"
        "- `rejected` : fausse alerte, avec un motif (`ppe_worn_not_detected`, `wrong_association`, "
        "`not_a_person`, ou `other` + commentaire). Les alertes rejetées sont exclues des statistiques.\n"
        "- `corrected` : non-conformité réelle, mais mauvais EPI signalé : `corrected_ppe` devient l'EPI retenu."
    ),
    responses={201: {"content": {"application/json": {"example": EXAMPLE_DETAIL}}}, **HSE_ERRORS, **NOT_FOUND,
               422: {"description": "Décision incohérente : motif ou EPI corrigé manquant ou en trop, commentaire "
                                    "manquant pour « other », EPI corrigé identique à l'EPI signalé."}},
)
def validate_alert(alert_id: str, body: ValidationIn, db: Session = Depends(get_db),
                   user: User = Depends(require_hse)) -> dict:
    try:
        return service.validate_alert(db, alert_id, user, body.decision, body.corrected_ppe,
                                      body.reject_reason, body.comment)
    except service.AlertNotFound as exc:
        raise _not_found(exc) from exc
    except service.InvalidDecision as exc:
        raise HTTPException(422, str(exc)) from exc
    except IntegrityError as exc:  # filet de sécurité : contraintes CHECK de la base
        db.rollback()
        raise HTTPException(422, "Décision refusée par les règles de cohérence de la base") from exc


@router.get(
    "/{alert_id}/evidence",
    response_class=FileResponse,
    summary="Image justificative",
    description=(
        "Image JPEG annotée (boîte de la personne, EPI manquant, zone, date). Accès réservé au responsable "
        "HSE ; jamais mise en cache par le navigateur. Le fichier n'est envoyé que s'il se trouve dans le "
        "dossier des images justificatives."
    ),
    responses={200: {"content": {"image/jpeg": {}}, "description": "Image JPEG."}, **HSE_ERRORS, **NOT_FOUND,
               410: {"description": "Image supprimée (durée de conservation dépassée ou suppression manuelle), "
                                    "absente du disque, ou chemin refusé."}},
)
def get_evidence(alert_id: str, db: Session = Depends(get_db), _: User = Depends(require_hse)) -> FileResponse:
    try:
        path = service.evidence_file(service.get_alert_row(db, alert_id))
    except service.AlertNotFound as exc:
        raise _not_found(exc) from exc
    except service.EvidenceUnavailable as exc:
        raise HTTPException(status.HTTP_410_GONE, str(exc)) from exc
    return FileResponse(path, media_type="image/jpeg", headers={"Cache-Control": "private, no-store"})


@router.delete(
    "/{alert_id}/evidence",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Supprimer l'image justificative",
    description="Supprime le fichier ; l'alerte et son historique sont conservés. Refusé si l'image est sous "
                "conservation pour incident. Sans effet si l'image est déjà supprimée.",
    responses={204: {"description": "Image supprimée."}, **HSE_ERRORS, **NOT_FOUND,
               409: {"description": "Image sous conservation pour incident : lever la conservation d'abord."}},
)
def delete_evidence(alert_id: str, db: Session = Depends(get_db), _: User = Depends(require_hse)) -> None:
    try:
        service.delete_evidence(db, alert_id)
    except service.AlertNotFound as exc:
        raise _not_found(exc) from exc
    except service.EvidenceHeld as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, str(exc)) from exc


@router.put(
    "/{alert_id}/evidence/hold",
    response_model=AlertDetail,
    summary="Conserver l'image pour incident",
    description=(
        "Exclut l'image de la purge automatique (ADR 025), par exemple pour un accident ou une enquête. "
        "Le motif, l'auteur et la date sont enregistrés. Reste valable jusqu'à la levée de la conservation."
    ),
    responses={**HSE_ERRORS, **NOT_FOUND, 410: {"description": "Image déjà supprimée."},
               422: {"description": "Motif vide ou trop long."}},
)
def hold_evidence(alert_id: str, body: HoldIn, db: Session = Depends(get_db),
                  user: User = Depends(require_hse)) -> dict:
    if not body.reason.strip():
        raise HTTPException(422, "Le motif de conservation est vide")
    try:
        return service.hold_evidence(db, alert_id, user, body.reason)
    except service.AlertNotFound as exc:
        raise _not_found(exc) from exc
    except service.EvidenceUnavailable as exc:
        raise HTTPException(status.HTTP_410_GONE, str(exc)) from exc


@router.delete(
    "/{alert_id}/evidence/hold",
    response_model=AlertDetail,
    summary="Lever la conservation de l'image",
    description="L'image reprend la durée de conservation normale. Le motif et l'auteur de la conservation restent tracés.",
    responses={**HSE_ERRORS, **NOT_FOUND},
)
def release_evidence(alert_id: str, db: Session = Depends(get_db), _: User = Depends(require_hse)) -> dict:
    try:
        return service.release_evidence(db, alert_id)
    except service.AlertNotFound as exc:
        raise _not_found(exc) from exc
