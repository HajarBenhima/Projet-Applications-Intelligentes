"""Routes des zones (contrat C3, docs/contracts.md).

- `GET    /api/zones`            : liste (HSE et admin) — `?active=true` pour les zones actives seules
- `GET    /api/zones/{zone_id}`  : une zone (HSE et admin)
- `POST   /api/zones`            : création (admin)
- `PUT    /api/zones/{zone_id}`  : remplacement de tous les champs modifiables (admin)
- `DELETE /api/zones/{zone_id}`  : suppression d'une zone jamais utilisée (admin), sinon 409

La documentation interactive est générée par FastAPI dans `/docs`.
"""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, ConfigDict, Field, field_validator
from sqlalchemy.orm import Session

from src.business import zones as service
from src.business.auth import get_current_user, require_admin
from src.business.db import get_db
from src.business.models import PPE, User

router = APIRouter(prefix="/api/zones", tags=["zones"])

ZONE_ID_PATTERN = r"^[a-z0-9-]{2,32}$"

EXAMPLE_RULES = {"name": "Chantier - gros oeuvre", "required_ppe": ["helmet", "vest"], "conf_threshold": 0.40,
                 "persistence_s": 2.0, "cooldown_s": 60.0}
EXAMPLE_ZONE = {"zone_id": "chantier", **EXAMPLE_RULES, "active": True,
                "updated_at": "2026-12-20T09:15:00.000Z", "updated_by": "admin"}
ERRORS = {
    401: {"description": "Non connecté.", "content": {"application/json": {"example": {"detail": "Connexion requise"}}}},
    503: {"description": "Base de données indisponible (PostgreSQL arrêté)."},
}
ADMIN_ERRORS = {
    **ERRORS,
    403: {"description": "Réservé à l'administrateur.",
          "content": {"application/json": {"example": {"detail": "Accès réservé au rôle : admin"}}}},
}
NOT_FOUND = {404: {"description": "Zone inconnue.",
                   "content": {"application/json": {"example": {"detail": "Zone inconnue : atelier"}}}}}


class ZoneRules(BaseModel):
    """Champs modifiables d'une zone (C3). Plages conseillées, non bloquantes : seuil 0,25–0,60,
    persistance 1–5 s, délai ≥ 30 s."""

    name: str = Field(..., min_length=1, max_length=80, description="Nom affiché dans l'interface.")
    required_ppe: list[str] = Field(..., min_length=1,
                                    description="EPI obligatoires, au moins un, parmi `helmet` et `vest` (classes C1).")
    conf_threshold: float = Field(..., gt=0, lt=1,
                                  description="Confiance minimale d'une détection (personne ou EPI), strictement entre 0 et 1.")
    persistence_s: float = Field(..., ge=0, description="Durée de non-conformité avant une alerte (vidéo, webcam), en secondes.")
    cooldown_s: float = Field(..., ge=0, description="Délai avant une nouvelle alerte pour la même personne et le même EPI, en secondes.")

    @field_validator("name")
    @classmethod
    def strip_name(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("le nom est vide")
        return value

    @field_validator("required_ppe")
    @classmethod
    def known_ppe(cls, value: list[str]) -> list[str]:
        unknown = sorted(set(value) - set(PPE))
        if unknown:
            raise ValueError(f"EPI inconnus : {', '.join(unknown)} (attendus : {', '.join(PPE)})")
        if len(set(value)) != len(value):
            raise ValueError("EPI en double")
        return value


class ZoneCreate(ZoneRules):
    zone_id: str = Field(..., pattern=ZONE_ID_PATTERN,
                         description="Identifiant définitif : minuscules, chiffres et `-`, 2 à 32 caractères.")
    active: bool = Field(True, description="Une zone inactive ne peut plus être choisie pour une nouvelle analyse.")

    model_config = ConfigDict(json_schema_extra={"examples": [{"zone_id": "atelier", **EXAMPLE_RULES, "active": True}]})


class ZoneUpdate(ZoneRules):
    active: bool = Field(..., description="`false` désactive la zone (au lieu de la supprimer).")
    zone_id: str | None = Field(None, description="Facultatif ; s'il est donné, il doit être celui de l'adresse.")

    model_config = ConfigDict(json_schema_extra={"examples": [{**EXAMPLE_RULES, "conf_threshold": 0.45, "active": True}]})


class ZoneOut(BaseModel):
    zone_id: str
    name: str
    required_ppe: list[str]
    conf_threshold: float
    persistence_s: float
    cooldown_s: float
    active: bool
    updated_at: str = Field(..., description="Dernière modification (ISO 8601, UTC).")
    updated_by: str | None = Field(None, description="Compte auteur de la dernière modification ; vide pour les zones initiales.")

    model_config = ConfigDict(json_schema_extra={"examples": [EXAMPLE_ZONE]})


def _not_found(exc: service.ZoneNotFound) -> HTTPException:
    return HTTPException(status.HTTP_404_NOT_FOUND, str(exc))


@router.get(
    "",
    response_model=list[ZoneOut],
    summary="Lister les zones",
    description=(
        "Toutes les zones, **inactives comprises** : le dashboard doit pouvoir filtrer l'historique sur une "
        "ancienne zone. La page Analyse et la vue webcam utilisent `?active=true`."
    ),
    responses={200: {"content": {"application/json": {"example": [EXAMPLE_ZONE]}}}, **ERRORS},
)
def list_zones(
    active: bool = Query(False, description="`true` : seulement les zones actives."),
    db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
) -> list[dict]:
    return service.list_zones(active_only=active, db=db)


@router.get(
    "/{zone_id}",
    response_model=ZoneOut,
    summary="Lire une zone",
    description="Une zone au format C3, même inactive.",
    responses={200: {"content": {"application/json": {"example": EXAMPLE_ZONE}}}, **ERRORS, **NOT_FOUND},
)
def get_zone(zone_id: str, db: Session = Depends(get_db), _: User = Depends(get_current_user)) -> dict:
    try:
        return service.get_zone(zone_id, db=db)
    except service.ZoneNotFound as exc:
        raise _not_found(exc) from exc


@router.post(
    "",
    response_model=ZoneOut,
    status_code=status.HTTP_201_CREATED,
    summary="Créer une zone",
    description="`updated_at` et `updated_by` sont remplis par le serveur. Le `zone_id` ne pourra plus être modifié.",
    responses={
        201: {"content": {"application/json": {"example": EXAMPLE_ZONE}}},
        **ADMIN_ERRORS,
        409: {"description": "`zone_id` déjà pris."},
        422: {"description": "Identifiant mal formé, nom vide, EPI inconnu ou en double, liste vide, seuil hors ]0, 1[ ou durée négative."},
    },
)
def create_zone(body: ZoneCreate, db: Session = Depends(get_db), admin: User = Depends(require_admin)) -> dict:
    try:
        return service.create_zone(db, body.model_dump(), admin)
    except service.ZoneAlreadyExists as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, str(exc)) from exc


@router.put(
    "/{zone_id}",
    response_model=ZoneOut,
    summary="Modifier une zone",
    description=(
        "Remplace **tous** les champs modifiables (nom, EPI obligatoires, seuil, persistance, délai, état actif). "
        "Le `zone_id` ne change jamais. La modification vaut pour les **sessions d'analyse suivantes** : "
        "une analyse en cours garde les règles de son démarrage."
    ),
    responses={
        200: {"content": {"application/json": {"example": EXAMPLE_ZONE}}},
        **ADMIN_ERRORS,
        **NOT_FOUND,
        422: {"description": "Données invalides, champ manquant, ou `zone_id` du corps différent de celui de l'adresse."},
    },
)
def update_zone(zone_id: str, body: ZoneUpdate, db: Session = Depends(get_db),
                admin: User = Depends(require_admin)) -> dict:
    if body.zone_id is not None and body.zone_id != zone_id:
        raise HTTPException(422, "Le zone_id ne peut pas être modifié")
    try:
        return service.update_zone(db, zone_id, body.model_dump(exclude={"zone_id"}), admin)
    except service.ZoneNotFound as exc:
        raise _not_found(exc) from exc


@router.delete(
    "/{zone_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Supprimer une zone jamais utilisée",
    description=(
        "Supprime une zone **qui n'a ni session ni alerte**. Sinon `409` : la désactiver (`PUT` avec "
        "`active = false`) pour garder l'historique et le dashboard intacts."
    ),
    responses={204: {"description": "Zone supprimée."}, **ADMIN_ERRORS, **NOT_FOUND,
               409: {"description": "Zone déjà utilisée : la désactiver au lieu de la supprimer."}},
)
def delete_zone(zone_id: str, db: Session = Depends(get_db), _: User = Depends(require_admin)) -> None:
    try:
        service.delete_zone(db, zone_id)
    except service.ZoneNotFound as exc:
        raise _not_found(exc) from exc
    except service.ZoneInUse as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, str(exc)) from exc
