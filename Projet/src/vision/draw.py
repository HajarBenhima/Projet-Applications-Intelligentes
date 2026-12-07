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
STATE_TEXT = {"compliant": "conforme", "non_compliant": "non conforme", "uncertain": "incertain"}
PPE_COLOR = (230, 230, 230)
FONT = cv2.FONT_HERSHEY_SIMPLEX


def _label(image: np.ndarray, text: str, x: int, y: int, color: tuple[int, int, int]) -> None:
    (w, h), base = cv2.getTextSize(text, FONT, 0.55, 1)
    y = max(y, h + base + 2)
    cv2.rectangle(image, (x, y - h - base - 2), (x + w + 4, y), color, -1)
    cv2.putText(image, text, (x + 2, y - base), FONT, 0.55, (255, 255, 255), 1, cv2.LINE_AA)


def draw_persons(image: np.ndarray, persons: list[dict]) -> np.ndarray:
    """Renvoie une copie de l'image avec une boîte et « Person N - état » par personne."""
    out = image.copy()
    for p in persons:
        x1, y1, x2, y2 = (int(v) for v in p["bbox"])
        state = p.get("state")
        color = STATE_COLORS.get(state, STATE_COLORS[None])
        cv2.rectangle(out, (x1, y1), (x2, y2), color, 2)
        text = f"Person {p['track_id']}"
        if state:
            text += f" - {STATE_TEXT[state]}"
        _label(out, text, x1, y1, color)
    return out


def draw_ppe(image: np.ndarray, detections: list[dict], min_conf: float = 0.0) -> np.ndarray:
    """Dessine en place les boîtes EPI (trait fin) au-dessus du seuil donné."""
    for d in detections:
        if d["conf"] < min_conf:
            continue
        x1, y1, x2, y2 = (int(v) for v in d["bbox"])
        cv2.rectangle(image, (x1, y1), (x2, y2), PPE_COLOR, 1)
        cv2.putText(image, f"{d['class']} {d['conf']:.2f}", (x1, max(y1 - 3, 10)), FONT, 0.4,
                    PPE_COLOR, 1, cv2.LINE_AA)
    return image


def draw_status(image: np.ndarray, text: str) -> np.ndarray:
    """Bandeau « analyse en cours » visible en permanence (exigence du CDC)."""
    cv2.rectangle(image, (0, 0), (image.shape[1], 28), (30, 30, 30), -1)
    cv2.circle(image, (14, 14), 6, (40, 40, 220), -1)
    cv2.putText(image, text, (28, 19), FONT, 0.5, (255, 255, 255), 1, cv2.LINE_AA)
    return image
