"""Zones et leurs règles (contrat C3, docs/contracts.md).

Fonctions utilisées par :
- l'API (`src/api/routes/zones.py`), avec la session SQLAlchemy de la requête ;
- le pipeline vision à l'intégration, par appel Python direct (C3) :

    from src.business.zones import ZoneNotFound, get_zone, list_zones
    from src.vision.compliance import Zone

    zone = Zone.from_dict(get_zone("chantier", active_only=True))

Sans session fournie, chaque fonction ouvre et ferme la sienne.
Les dictionnaires renvoyés suivent exactement le format C3.
"""

from __future__ import annotations

from collections.abc import Generator
from contextlib import contextmanager
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import exists, select
from sqlalchemy.orm import Session

from src.business.db import session_factory
from src.business.models import Alert, AnalysisSession, User, Zone

# Les 6 champs de C3, les seuls dont le pipeline a besoin (et ceux copiés dans chaque session d'analyse)
RULE_FIELDS = ("zone_id", "name", "required_ppe", "conf_threshold", "persistence_s", "cooldown_s")
EDITABLE_FIELDS = ("name", "required_ppe", "conf_threshold", "persistence_s", "cooldown_s", "active")


class ZoneNotFound(KeyError):
    """Zone inconnue, ou inactive alors qu'une zone active est demandée (C3)."""

    def __init__(self, zone_id: str, inactive: bool = False) -> None:
        self.zone_id = zone_id
        self.inactive = inactive
        super().__init__(f"Zone {'inactive' if inactive else 'inconnue'} : {zone_id}")

    def __str__(self) -> str:  # KeyError affiche sinon le message entre guillemets
        return self.args[0]


class ZoneAlreadyExists(ValueError):
    """`zone_id` déjà pris (C3 : 409)."""


class ZoneInUse(ValueError):
    """Zone déjà utilisée par des sessions ou des alertes : la désactiver au lieu de la supprimer (C3 : 409)."""


@contextmanager
def _session(db: Session | None) -> Generator[Session, None, None]:
    if db is not None:
        yield db
    else:
        with session_factory()() as own:
            yield own


def _iso_utc(value: datetime) -> str:
    return value.astimezone(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def zone_to_dict(zone: Zone, updated_by: str | None = None) -> dict[str, Any]:
    """Format C3 complet : les 6 règles + `active`, `updated_at`, `updated_by` (identifiant du compte)."""
    return {
        "zone_id": zone.zone_id,
        "name": zone.name,
        "required_ppe": list(zone.required_ppe),
        "conf_threshold": zone.conf_threshold,
        "persistence_s": zone.persistence_s,
        "cooldown_s": zone.cooldown_s,
        "active": zone.active,
        "updated_at": _iso_utc(zone.updated_at),
        "updated_by": updated_by,
    }


def zone_rules(zone: Zone) -> dict[str, Any]:
    """Les 6 champs C3 seuls : copiés dans chaque session d'analyse (`analysis_sessions.zone_rules`)."""
    return {k: v for k, v in zone_to_dict(zone).items() if k in RULE_FIELDS}


def _with_author(db: Session, zones: list[Zone]) -> list[dict[str, Any]]:
    ids = {z.updated_by for z in zones if z.updated_by is not None}
    names = dict(db.execute(select(User.id, User.username).where(User.id.in_(ids))).tuples().all()) if ids else {}
    return [zone_to_dict(z, names.get(z.updated_by)) for z in zones]


def get_zone_row(db: Session, zone_id: str, active_only: bool = False) -> Zone:
    """Ligne SQLAlchemy de la zone ; ZoneNotFound si inconnue (ou inactive avec active_only)."""
    zone = db.get(Zone, zone_id)
    if zone is None:
        raise ZoneNotFound(zone_id)
    if active_only and not zone.active:
        raise ZoneNotFound(zone_id, inactive=True)
    return zone


# --- Lecture (HSE, admin, pipeline) ----------------------------------------------------------


def list_zones(active_only: bool = False, db: Session | None = None) -> list[dict[str, Any]]:
    """Toutes les zones (C3 : inactives comprises par défaut, pour l'historique du dashboard)."""
    with _session(db) as s:
        query = select(Zone).order_by(Zone.zone_id)
        if active_only:
            query = query.where(Zone.active.is_(True))
        return _with_author(s, list(s.scalars(query)))


def get_zone(zone_id: str, active_only: bool = False, db: Session | None = None) -> dict[str, Any]:
    """Une zone au format C3. Lève ZoneNotFound si elle n'existe pas (ou est inactive avec active_only)."""
    with _session(db) as s:
        return _with_author(s, [get_zone_row(s, zone_id, active_only)])[0]


# --- Écriture (administrateur, via l'API) ----------------------------------------------------


def create_zone(db: Session, data: dict[str, Any], author: User) -> dict[str, Any]:
    if db.get(Zone, data["zone_id"]) is not None:
        raise ZoneAlreadyExists(f"zone_id déjà pris : {data['zone_id']}")
    zone = Zone(**{k: data[k] for k in RULE_FIELDS}, active=data.get("active", True),
                updated_by=author.id, updated_at=datetime.now(timezone.utc))
    db.add(zone)
    db.commit()
    return zone_to_dict(zone, author.username)


def update_zone(db: Session, zone_id: str, data: dict[str, Any], author: User) -> dict[str, Any]:
    """Remplace tous les champs modifiables (C3 : PUT). `zone_id` n'est jamais modifié."""
    zone = get_zone_row(db, zone_id)
    for field in EDITABLE_FIELDS:
        setattr(zone, field, data[field])
    zone.updated_by = author.id
    zone.updated_at = datetime.now(timezone.utc)
    db.commit()
    return zone_to_dict(zone, author.username)


def is_used(db: Session, zone_id: str) -> bool:
    return bool(db.scalar(select(
        exists().where(AnalysisSession.zone_id == zone_id) | exists().where(Alert.zone_id == zone_id)
    )))


def delete_zone(db: Session, zone_id: str) -> None:
    """Supprime une zone jamais utilisée ; sinon ZoneInUse (la désactiver avec `active = false`)."""
    zone = get_zone_row(db, zone_id)
    if is_used(db, zone_id):
        raise ZoneInUse(f"La zone « {zone_id} » a des sessions ou des alertes : la désactiver au lieu de la supprimer")
    db.delete(zone)
    db.commit()
