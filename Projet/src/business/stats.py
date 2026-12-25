"""Statistiques de conformité (dashboard et Data Assistant), en lecture seule (ADR 026).

Chaque fonction est une **requête prédéfinie** : le dashboard (`GET /api/stats`) et le Data
Assistant appellent les mêmes fonctions, donc affichent toujours les mêmes chiffres.

Sources et règles (docs/database.md, « Définition des statistiques ») :
- **personnes** (détectées, conformes, non conformes, incertaines) : résumés des sessions d'analyse
  terminées (`done`). `n_persons` est une estimation (identifiants temporaires du tracking) ;
- **taux de conformité** = conformes ÷ (conformes + non conformes) ; les incertains sont exclus du
  taux et comptés à part (CDC §6) ;
- **alertes** : EPI effectif = EPI corrigé s'il existe, sinon EPI signalé. Les alertes
  `confirmed` et `corrected` sont des **non-conformités validées** ; les `pending` sont comptées à
  part ; les `rejected` sont des fausses alertes, exclues des non-conformités ;
- **une personne** = (session, `track_id`) : une personne sans casque ni gilet a deux alertes mais
  compte une seule fois ;
- **taux de non-conformité par EPI** = personnes avec une alerte validée pour cet EPI ÷ personnes
  analysées dans les sessions où cet EPI était obligatoire (règles copiées au démarrage, C3).

Filtres : période `[start, end[` (date de début des sessions, date des alertes), zone, EPI.
Le filtre EPI s'applique aux indicateurs issus des alertes ; les résumés de session ne détaillent
pas les EPI, donc les comptes de personnes et le taux global ne sont pas filtrés par EPI.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from datetime import datetime
from functools import lru_cache
from importlib import resources
from typing import Any
from zoneinfo import ZoneInfo

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from src.business.alerts import effective_ppe
from src.business.models import PPE, Alert, AlertValidation, AnalysisSession, Zone

VALIDATED = ("confirmed", "corrected")
DEFAULT_TIMEZONE = "Africa/Casablanca"


@dataclass
class StatsFilters:
    start: datetime | None = None   # inclus
    end: datetime | None = None     # exclu
    zone_id: str | None = None
    ppe: str | None = None          # EPI effectif


def timezone_name() -> str:
    """Fuseau utilisé pour découper les journées (`SAFETY_TIMEZONE`, défaut Africa/Casablanca)."""
    return os.getenv("SAFETY_TIMEZONE", DEFAULT_TIMEZONE)


def local_zone() -> ZoneInfo:
    """Fuseau `SAFETY_TIMEZONE`, lu dans le paquet Python `tzdata`.

    Les règles des fuseaux changent : le Maroc est revenu à UTC+0 le 20/09/2026 (décret 2.26.530).
    Le paquet `tzdata` (version minimale dans requirements.txt) est à jour, alors que les fichiers du
    système ou de PostgreSQL peuvent être anciens ; toutes les journées sont donc calculées en Python.
    """
    return _zone(timezone_name())


@lru_cache(maxsize=8)
def _zone(name: str) -> ZoneInfo:
    try:
        with resources.files("tzdata").joinpath("zoneinfo", *name.split("/")).open("rb") as f:
            return ZoneInfo.from_file(f, key=name)
    except (ModuleNotFoundError, FileNotFoundError, IsADirectoryError, ValueError):
        return ZoneInfo(name)       # sans le paquet tzdata : base du système


def _rate(part: int, total: int) -> float | None:
    return round(part / total, 4) if total else None


def _session_conditions(f: StatsFilters) -> list:
    conditions = [AnalysisSession.status == "done"]
    if f.start is not None:
        conditions.append(AnalysisSession.started_at >= f.start)
    if f.end is not None:
        conditions.append(AnalysisSession.started_at < f.end)
    if f.zone_id:
        conditions.append(AnalysisSession.zone_id == f.zone_id)
    return conditions


def _alert_conditions(f: StatsFilters, with_ppe: bool = True) -> list:
    conditions = []
    if f.start is not None:
        conditions.append(Alert.timestamp >= f.start)
    if f.end is not None:
        conditions.append(Alert.timestamp < f.end)
    if f.zone_id:
        conditions.append(Alert.zone_id == f.zone_id)
    if with_ppe and f.ppe:
        conditions.append(effective_ppe() == f.ppe)
    return conditions


# --- Requêtes prédéfinies (aussi utilisées par le Data Assistant) ------------------------------


def people_summary(db: Session, f: StatsFilters) -> dict[str, Any]:
    """Personnes détectées, conformes, non conformes, incertaines et taux de conformité global."""
    row = db.execute(select(
        func.count(),
        func.coalesce(func.sum(AnalysisSession.n_persons), 0),
        func.coalesce(func.sum(AnalysisSession.n_compliant), 0),
        func.coalesce(func.sum(AnalysisSession.n_non_compliant), 0),
        func.coalesce(func.sum(AnalysisSession.n_uncertain), 0),
    ).where(*_session_conditions(f))).one()
    sessions, persons, compliant, non_compliant, uncertain = (int(v) for v in row)
    return {
        "sessions": sessions,
        "persons": persons,
        "compliant": compliant,
        "non_compliant": non_compliant,
        "uncertain": uncertain,
        "compliance_rate": _rate(compliant, compliant + non_compliant),
    }


def alert_counts(db: Session, f: StatsFilters) -> dict[str, int]:
    """Nombre d'alertes par statut et nombre de personnes concernées par une alerte validée (filtre EPI appliqué)."""
    counts = dict(db.execute(
        select(Alert.status, func.count()).where(*_alert_conditions(f)).group_by(Alert.status)
    ).tuples().all())
    result = {s: int(counts.get(s, 0)) for s in ("pending", "confirmed", "corrected", "rejected")}
    result["total"] = sum(result.values())
    result["validated"] = result["confirmed"] + result["corrected"]
    # Personnes différentes (session, track_id) avec au moins une alerte validée : une personne sans
    # casque ni gilet a 2 alertes (une par EPI, C2) mais compte pour 1 personne.
    persons = select(Alert.session_id, Alert.track_id).where(
        *_alert_conditions(f), Alert.status.in_(VALIDATED)).distinct().subquery()
    result["persons_validated"] = int(db.scalar(select(func.count()).select_from(persons)) or 0)
    return result


def missing_ppe(db: Session, f: StatsFilters) -> list[dict[str, Any]]:
    """EPI les plus manquants : non-conformités validées par EPI effectif, alertes en attente à part."""
    ppe = effective_ppe().label("ppe")
    rows = db.execute(
        select(ppe,
               func.count().filter(Alert.status.in_(VALIDATED)),
               func.count().filter(Alert.status == "pending"))
        .where(*_alert_conditions(f)).group_by(ppe)
    ).tuples().all()
    found = {p: (int(v), int(w)) for p, v, w in rows}
    listed = [f.ppe] if f.ppe else list(PPE)
    items = [{"ppe": p, "validated": found.get(p, (0, 0))[0], "pending": found.get(p, (0, 0))[1]} for p in listed]
    return sorted(items, key=lambda i: (-i["validated"], -i["pending"], i["ppe"]))


def ppe_non_compliance(db: Session, f: StatsFilters) -> list[dict[str, Any]]:
    """Taux de non-conformité par EPI : personnes avec une alerte validée pour cet EPI ÷ personnes
    analysées dans les sessions où cet EPI était obligatoire."""
    results = []
    for p in ([f.ppe] if f.ppe else list(PPE)):
        required = AnalysisSession.zone_rules.contains({"required_ppe": [p]})
        analysed = int(db.scalar(
            select(func.coalesce(func.sum(AnalysisSession.n_persons), 0))
            .where(*_session_conditions(f), required)
        ))
        persons = select(Alert.session_id, Alert.track_id).where(
            *_alert_conditions(StatsFilters(f.start, f.end, f.zone_id, None), with_ppe=False),
            effective_ppe() == p, Alert.status.in_(VALIDATED),
        ).distinct().subquery()
        with_alert = int(db.scalar(select(func.count()).select_from(persons)))
        results.append({"ppe": p, "persons_with_alert": with_alert, "persons_analysed": analysed,
                        "non_compliance_rate": _rate(with_alert, analysed)})
    return results


def false_alerts(db: Session, f: StatsFilters) -> list[dict[str, Any]]:
    """Fausses alertes : alertes rejetées, par motif (dernière décision de rejet) et par zone."""
    last = (select(AlertValidation.alert_id, func.max(AlertValidation.id).label("last_id"))
            .group_by(AlertValidation.alert_id).subquery())
    rows = db.execute(
        select(AlertValidation.reject_reason, Alert.zone_id, func.count())
        .select_from(Alert)
        .join(last, last.c.alert_id == Alert.alert_id)
        .join(AlertValidation, AlertValidation.id == last.c.last_id)
        .where(Alert.status == "rejected", *_alert_conditions(f))
        .group_by(AlertValidation.reject_reason, Alert.zone_id)
        .order_by(func.count().desc(), AlertValidation.reject_reason, Alert.zone_id)
    ).tuples().all()
    return [{"reject_reason": r, "zone_id": z, "count": int(c)} for r, z, c in rows]


def alerts_per_day(db: Session, f: StatsFilters) -> list[dict[str, Any]]:
    """Évolution des alertes jour par jour (journées du fuseau `SAFETY_TIMEZONE`)."""
    # Regroupement en Python avec `local_zone()` : ne dépend pas de la base de fuseaux de PostgreSQL.
    tz = local_zone()
    days: dict[str, dict[str, Any]] = {}
    for ts, status in db.execute(select(Alert.timestamp, Alert.status).where(*_alert_conditions(f))).tuples():
        d = ts.astimezone(tz).date().isoformat()
        c = days.setdefault(d, {"day": d, "total": 0, "validated": 0, "pending": 0, "rejected": 0})
        c["total"] += 1
        if status in VALIDATED:
            c["validated"] += 1
        elif status in ("pending", "rejected"):
            c[status] += 1
    return [days[d] for d in sorted(days)]


def per_zone(db: Session, f: StatsFilters) -> list[dict[str, Any]]:
    """Comparaison des zones : personnes, taux de conformité et alertes de chaque zone."""
    people = {z: tuple(int(v) for v in rest) for z, *rest in db.execute(
        select(AnalysisSession.zone_id,
               func.coalesce(func.sum(AnalysisSession.n_persons), 0),
               func.coalesce(func.sum(AnalysisSession.n_compliant), 0),
               func.coalesce(func.sum(AnalysisSession.n_non_compliant), 0),
               func.coalesce(func.sum(AnalysisSession.n_uncertain), 0))
        .where(*_session_conditions(f)).group_by(AnalysisSession.zone_id)
    ).tuples().all()}
    alerts = {z: tuple(int(v) for v in rest) for z, *rest in db.execute(
        select(Alert.zone_id, func.count(),
               func.count().filter(Alert.status.in_(VALIDATED)),
               func.count().filter(Alert.status == "pending"))
        .where(*_alert_conditions(f)).group_by(Alert.zone_id)
    ).tuples().all()}
    zones = db.execute(select(Zone.zone_id, Zone.name).order_by(Zone.zone_id)).tuples().all()
    items = []
    for zone_id, name in zones:
        if f.zone_id and zone_id != f.zone_id:
            continue
        persons, compliant, non_compliant, uncertain = people.get(zone_id, (0, 0, 0, 0))
        total, validated, pending = alerts.get(zone_id, (0, 0, 0))
        if persons == 0 and total == 0:
            continue
        items.append({"zone_id": zone_id, "name": name, "persons": persons, "compliant": compliant,
                      "non_compliant": non_compliant, "uncertain": uncertain,
                      "compliance_rate": _rate(compliant, compliant + non_compliant),
                      "alerts_total": total, "alerts_validated": validated, "alerts_pending": pending})
    return items


def dashboard(db: Session, f: StatsFilters) -> dict[str, Any]:
    """Toutes les statistiques du dashboard, pour les mêmes filtres."""
    return {
        "filters": {"start": f.start.isoformat() if f.start else None,
                    "end": f.end.isoformat() if f.end else None,
                    "zone_id": f.zone_id, "ppe": f.ppe},
        "ppe_filter_applies_to": ["alerts", "missing_ppe", "ppe_non_compliance", "false_alerts",
                                  "alerts_per_day", "per_zone.alerts"],
        "people": people_summary(db, f),
        "alerts": alert_counts(db, f),
        "missing_ppe": missing_ppe(db, f),
        "ppe_non_compliance": ppe_non_compliance(db, f),
        "false_alerts": false_alerts(db, f),
        "alerts_per_day": alerts_per_day(db, f),
        "per_zone": per_zone(db, f),
        "timezone": timezone_name(),
    }
