"""Alertes au format C2 et images justificatives.

Une alerte candidate (produite par `temporal.py`) devient un événement C2 :
identifiant, session, zone, personne, EPI, confiance, date, image justificative
et statut « pending ». La validation (confirmer / rejeter / corriger) relève du
module métier.

Confidentialité (CDC §9) : seules ces images justificatives sont conservées, dans
`data/evidence/` (ignoré par Git). Le module métier en gère l'accès et la suppression.
"""

from __future__ import annotations

import uuid
from datetime import datetime, timezone
from pathlib import Path

import cv2
import numpy as np

from src.vision.compliance import PPE_LABELS, Zone
from src.vision.draw import FONT, STATE_COLORS

EVIDENCE_DIR = Path("data/evidence")
EVIDENCE_MAX_SIDE = 1280   # px : on réduit les grandes images pour limiter le stockage
JPEG_QUALITY = 85


def utc_now() -> str:
    """Date et heure ISO 8601 en UTC, à la milliseconde (`2026-12-14T10:32:05.120Z`)."""
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def draw_evidence(image: np.ndarray, candidate: dict, zone: Zone, timestamp: str) -> np.ndarray:
    """Image annotée : boîte de la personne concernée, EPI manquant, zone et date."""
    out = image.copy()
    color = STATE_COLORS["non_compliant"]
    x1, y1, x2, y2 = (int(v) for v in candidate["bbox"])
    thickness = max(2, round(max(out.shape[:2]) / 400))
    cv2.rectangle(out, (x1, y1), (x2, y2), color, thickness)
    label = f"Person {candidate['track_id']} - {PPE_LABELS[candidate['ppe']]} manquant"
    scale = max(0.6, max(out.shape[:2]) / 1500)
    (w, h), base = cv2.getTextSize(label, FONT, scale, 2)
    ty = max(y1, h + base + 4)
    cv2.rectangle(out, (x1, ty - h - base - 4), (x1 + w + 6, ty), color, -1)
    cv2.putText(out, label, (x1 + 3, ty - base - 2), FONT, scale, (255, 255, 255), 2, cv2.LINE_AA)
    footer = f"Zone {zone.zone_id} - {timestamp} - confiance {candidate['confidence']:.2f}"
    cv2.rectangle(out, (0, out.shape[0] - h - 2 * base - 8), (out.shape[1], out.shape[0]), (30, 30, 30), -1)
    cv2.putText(out, footer, (6, out.shape[0] - base - 4), FONT, scale, (255, 255, 255), 2, cv2.LINE_AA)
    return out


def save_evidence(image: np.ndarray, path: Path) -> None:
    longest = max(image.shape[:2])
    if longest > EVIDENCE_MAX_SIDE:
        f = EVIDENCE_MAX_SIDE / longest
        image = cv2.resize(image, (round(image.shape[1] * f), round(image.shape[0] * f)), interpolation=cv2.INTER_AREA)
    path.parent.mkdir(parents=True, exist_ok=True)
    if not cv2.imwrite(str(path), image, [cv2.IMWRITE_JPEG_QUALITY, JPEG_QUALITY]):
        raise OSError(f"Impossible d'écrire l'image justificative : {path}")


def build_alert(
    candidate: dict,
    image: np.ndarray,
    session_id: str,
    zone: Zone,
    evidence_dir: Path = EVIDENCE_DIR,
) -> dict:
    """Crée l'événement d'alerte C2 et écrit son image justificative."""
    alert_id = str(uuid.uuid4())
    timestamp = utc_now()
    path = Path(evidence_dir) / session_id / f"{alert_id}.jpg"
    save_evidence(draw_evidence(image, candidate, zone, timestamp), path)
    return {
        "alert_id": alert_id,
        "session_id": session_id,
        "zone_id": zone.zone_id,
        "track_id": candidate["track_id"],
        "ppe": candidate["ppe"],
        "confidence": candidate["confidence"],
        "timestamp": timestamp,
        "frame_idx": candidate["frame_idx"],
        "video_time_s": candidate["video_time_s"],
        "evidence_path": path.as_posix(),
        "status": "pending",
    }
