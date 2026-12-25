"""Statistiques du dashboard (CDC §6, ADR 026).

- `GET /api/stats` : tous les indicateurs pour une période, une zone et un EPI

Réservé au responsable HSE (CDC §2). Les calculs sont dans `src/business/stats.py`, réutilisés
par le Data Assistant. La documentation interactive est générée par FastAPI dans `/docs`.
"""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session

from src.business import stats as service
from src.business.auth import require_hse
from src.business.db import get_db
from src.business.models import User

router = APIRouter(prefix="/api/stats", tags=["stats"])


class People(BaseModel):
    sessions: int = Field(..., description="Sessions d'analyse terminées.")
    persons: int = Field(..., description="Personnes détectées (estimation : identifiants temporaires du tracking).")
    compliant: int
    non_compliant: int
    uncertain: int = Field(..., description="Comptées à part, exclues du taux (CDC §6).")
    compliance_rate: float | None = Field(..., description="conformes ÷ (conformes + non conformes), entre 0 et 1 ; vide sans données.")


class AlertCounts(BaseModel):
    pending: int = Field(..., description="Alertes automatiques, pas encore vérifiées.")
    confirmed: int
    corrected: int
    rejected: int = Field(..., description="Fausses alertes.")
    total: int
    validated: int = Field(..., description="Non-conformités validées : confirmées + corrigées.")
    persons_validated: int = Field(..., description="Personnes différentes (session, track_id) avec au moins une alerte validée : une personne sans casque ni gilet compte une fois.")


class MissingPpe(BaseModel):
    ppe: str
    validated: int = Field(..., description="Non-conformités validées pour cet EPI (EPI effectif).")
    pending: int = Field(..., description="Alertes encore en attente pour cet EPI.")


class PpeNonCompliance(BaseModel):
    ppe: str
    persons_with_alert: int = Field(..., description="Personnes différentes avec une alerte validée pour cet EPI.")
    persons_analysed: int = Field(..., description="Personnes analysées dans les zones où cet EPI était obligatoire.")
    non_compliance_rate: float | None


class FalseAlerts(BaseModel):
    reject_reason: str | None
    zone_id: str
    count: int


class DayCount(BaseModel):
    day: str = Field(..., description="Journée (AAAA-MM-JJ) dans le fuseau `timezone`.")
    total: int
    validated: int
    pending: int
    rejected: int


class ZoneStats(BaseModel):
    zone_id: str
    name: str
    persons: int
    compliant: int
    non_compliant: int
    uncertain: int
    compliance_rate: float | None
    alerts_total: int
    alerts_validated: int
    alerts_pending: int


class Filters(BaseModel):
    start: str | None
    end: str | None
    zone_id: str | None
    ppe: str | None


class Dashboard(BaseModel):
    filters: Filters
    ppe_filter_applies_to: list[str] = Field(
        ..., description="Indicateurs concernés par le filtre EPI. Les comptes de personnes et le taux global "
                         "viennent des résumés de session, qui ne détaillent pas les EPI.")
    people: People
    alerts: AlertCounts
    missing_ppe: list[MissingPpe] = Field(..., description="EPI les plus manquants, du plus au moins fréquent.")
    ppe_non_compliance: list[PpeNonCompliance]
    false_alerts: list[FalseAlerts] = Field(..., description="Alertes rejetées par motif et par zone.")
    alerts_per_day: list[DayCount]
    per_zone: list[ZoneStats]
    timezone: str

    model_config = ConfigDict(json_schema_extra={"examples": [{
        "filters": {"start": "2026-12-01T00:00:00+00:00", "end": None, "zone_id": None, "ppe": None},
        "ppe_filter_applies_to": ["alerts", "missing_ppe", "ppe_non_compliance", "false_alerts",
                                  "alerts_per_day", "per_zone.alerts"],
        "people": {"sessions": 4, "persons": 20, "compliant": 13, "non_compliant": 5, "uncertain": 2,
                   "compliance_rate": 0.7222},
        "alerts": {"pending": 2, "confirmed": 4, "corrected": 1, "rejected": 2, "total": 9, "validated": 5},
        "missing_ppe": [{"ppe": "helmet", "validated": 3, "pending": 1}, {"ppe": "vest", "validated": 2, "pending": 1}],
        "ppe_non_compliance": [{"ppe": "helmet", "persons_with_alert": 3, "persons_analysed": 12,
                                "non_compliance_rate": 0.25}],
        "false_alerts": [{"reject_reason": "ppe_worn_not_detected", "zone_id": "chantier", "count": 2}],
        "alerts_per_day": [{"day": "2026-12-22", "total": 5, "validated": 3, "pending": 1, "rejected": 1}],
        "per_zone": [{"zone_id": "chantier", "name": "Chantier - gros oeuvre", "persons": 12, "compliant": 6,
                      "non_compliant": 5, "uncertain": 1, "compliance_rate": 0.5455, "alerts_total": 8,
                      "alerts_validated": 5, "alerts_pending": 2}],
        "timezone": "Africa/Casablanca",
    }]})


@router.get(
    "",
    response_model=Dashboard,
    summary="Statistiques du dashboard",
    description=(
        "Tous les indicateurs du dashboard pour une période (`start` inclus, `end` exclu), une zone et un EPI.\n\n"
        "- **Personnes et taux de conformité** : résumés des sessions terminées ; taux = conformes ÷ "
        "(conformes + non conformes), les **incertains sont exclus du taux** et comptés à part.\n"
        "- **Alertes** : EPI effectif (EPI corrigé s'il existe). Confirmées + corrigées = non-conformités "
        "validées ; en attente comptées à part ; rejetées = fausses alertes.\n"
        "- **Filtre EPI** : appliqué aux indicateurs issus des alertes (voir `ppe_filter_applies_to`).\n"
        "- Les mêmes calculs servent au Data Assistant."
    ),
    responses={
        401: {"description": "Non connecté."},
        403: {"description": "Réservé au responsable HSE."},
        422: {"description": "EPI inconnu, date mal formée, ou fin avant le début."},
        503: {"description": "Base de données indisponible (PostgreSQL arrêté)."},
    },
)
def get_stats(
    start: datetime | None = Query(None, description="Début de période (ISO 8601), inclus."),
    end: datetime | None = Query(None, description="Fin de période (ISO 8601), exclue."),
    zone_id: str | None = Query(None),
    ppe: Literal["helmet", "vest"] | None = Query(None, description="EPI effectif."),
    db: Session = Depends(get_db),
    _: User = Depends(require_hse),
) -> dict:
    if start and end and end <= start:
        raise HTTPException(422, "La fin de période doit être après le début")
    return service.dashboard(db, service.StatsFilters(start=start, end=end, zone_id=zone_id, ppe=ppe))
