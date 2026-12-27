"""Compliance Checking : conforme / non conforme / incertain selon la zone.

Règle du CDC : une personne est non conforme seulement si un EPI obligatoire
manque alors que la région du corps concernée est visible. Elle est incertaine
si la visibilité, la confiance ou l'association sont insuffisantes.

Les zones (format C3) viennent de PostgreSQL dans l'application (`src/api/routes/analysis.py`),
ou de `config/zones_dev.yaml` pour les outils et les tests qui tournent sans base.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import yaml

from src.vision.association import PPE_REGION, PersonPPE, associate

ZONES_FILE = Path("config/zones_dev.yaml")
PPE_LABELS = {"helmet": "casque", "vest": "gilet"}
REGION_LABELS = {"head": "tête", "torso": "torse"}


@dataclass(frozen=True)
class Zone:
    zone_id: str
    name: str
    required_ppe: tuple[str, ...]
    conf_threshold: float
    persistence_s: float
    cooldown_s: float

    @classmethod
    def from_dict(cls, d: dict) -> "Zone":
        zone = cls(
            zone_id=str(d["zone_id"]),
            name=str(d["name"]),
            required_ppe=tuple(d["required_ppe"]),
            conf_threshold=float(d["conf_threshold"]),
            persistence_s=float(d["persistence_s"]),
            cooldown_s=float(d["cooldown_s"]),
        )
        unknown = set(zone.required_ppe) - set(PPE_REGION)
        if not zone.required_ppe or unknown:
            raise ValueError(f"Zone {zone.zone_id} : EPI requis invalides {sorted(unknown) or '(liste vide)'}")
        if not 0 < zone.conf_threshold < 1:
            raise ValueError(f"Zone {zone.zone_id} : conf_threshold doit être entre 0 et 1")
        if zone.persistence_s < 0 or zone.cooldown_s < 0:
            raise ValueError(f"Zone {zone.zone_id} : durées négatives")
        return zone


def load_zones(path: str | Path = ZONES_FILE) -> dict[str, Zone]:
    data = yaml.safe_load(Path(path).read_text(encoding="utf-8"))
    zones = [Zone.from_dict(d) for d in data["zones"]]
    ids = [z.zone_id for z in zones]
    if len(ids) != len(set(ids)):
        raise ValueError("zone_id en double dans le fichier de zones")
    return {z.zone_id: z for z in zones}


def check_person(pp: PersonPPE, zone: Zone) -> dict:
    """Renvoie l'état d'une personne avec les champs du contrat C2."""
    thr = zone.conf_threshold
    person_conf = pp.person["conf"]
    detected = [
        {"ppe": m.ppe, "conf": round(m.conf, 3)} for m in pp.matches.values() if m.conf >= thr
    ]
    detected_names = {d["ppe"] for d in detected}
    missing, uncertain, reasons = [], [], []

    for ppe in zone.required_ppe:
        if ppe in detected_names:
            continue
        label, region = PPE_LABELS[ppe], PPE_REGION[ppe]
        match = pp.matches.get(ppe)
        if pp.too_small:
            why = "personne trop petite dans l'image"
        elif not pp.visible[region]:
            why = f"{REGION_LABELS[region]} non visible"
        elif pp.occluded:
            why = "personne partiellement masquée"
        elif ppe in pp.ambiguous:
            why = f"{label} ambigu (plusieurs personnes proches)"
        elif match is not None:
            why = f"{label} peu sûr ({match.conf:.2f})"
        elif person_conf < thr:
            why = f"personne peu sûre ({person_conf:.2f})"
        else:
            missing.append(ppe)
            reasons.append(f"{label} absent, {REGION_LABELS[region]} visible")
            continue
        uncertain.append(ppe)
        reasons.append(f"{label} non vérifiable : {why}")

    state = "non_compliant" if missing else "uncertain" if uncertain else "compliant"
    return {
        "track_id": pp.person["track_id"],
        "bbox": pp.person["bbox"],
        "person_conf": person_conf,
        "state": state,
        "ppe_detected": detected,
        "ppe_missing": missing,
        "ppe_uncertain": uncertain,
        "reason": "; ".join(reasons) or "EPI obligatoires détectés",
    }


def check_frame(persons: list[dict], ppe_detections: list[dict], zone: Zone, scale: float = 1.0) -> list[dict]:
    """Association puis conformité pour toutes les personnes d'une frame.

    `scale` : voir `association.model_scale` (taille des personnes vue par le modèle).
    """
    return [check_person(pp, zone) for pp in associate(persons, ppe_detections, scale)]
