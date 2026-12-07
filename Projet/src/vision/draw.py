"""Dessin des boîtes et des étiquettes (affichage et images justificatives)."""

from __future__ import annotations

import cv2
import numpy as np

# Couleurs BGR par état de conformité ; None = état pas encore calculé.
STATE_COLORS = {
    "compliant": (60, 170, 60),
    "non_compliant": (40, 40, 220),
    "uncertain": (0, 165, 255),
    None: (220, 160, 0),
}
FONT = cv2.FONT_HERSHEY_SIMPLEX


def _label(image: np.ndarray, text: str, x: int, y: int, color: tuple[int, int, int]) -> None:
    (w, h), base = cv2.getTextSize(text, FONT, 0.55, 1)
    y = max(y, h + base + 2)
    cv2.rectangle(image, (x, y - h - base - 2), (x + w + 4, y), color, -1)
    cv2.putText(image, text, (x + 2, y - base), FONT, 0.55, (255, 255, 255), 1, cv2.LINE_AA)


def draw_persons(image: np.ndarray, persons: list[dict]) -> np.ndarray:
    """Renvoie une copie de l'image avec une boîte et « Person N » par personne."""
    out = image.copy()
    for p in persons:
        x1, y1, x2, y2 = (int(v) for v in p["bbox"])
        color = STATE_COLORS.get(p.get("state"), STATE_COLORS[None])
        cv2.rectangle(out, (x1, y1), (x2, y2), color, 2)
        _label(out, f"Person {p['track_id']}", x1, y1, color)
    return out


def draw_status(image: np.ndarray, text: str) -> np.ndarray:
    """Bandeau « analyse en cours » visible en permanence (exigence du CDC)."""
    cv2.rectangle(image, (0, 0), (image.shape[1], 28), (30, 30, 30), -1)
    cv2.circle(image, (14, 14), 6, (40, 40, 220), -1)
    cv2.putText(image, text, (28, 19), FONT, 0.5, (255, 255, 255), 1, cv2.LINE_AA)
    return image
