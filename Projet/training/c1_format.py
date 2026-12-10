"""Format C1 : vérification des détections renvoyées par un modèle.

Une détection C1 est un dict `{"class": str, "bbox": [x1, y1, x2, y2], "conf": float}`
avec `class` dans `C1_CLASSES`, des coordonnées en pixels et `x1 <= x2`, `y1 <= y2`.
"""

from __future__ import annotations

C1_CLASSES = ("person", "helmet", "vest")


def c1_errors(detections: object, width: float | None = None, height: float | None = None) -> list[str]:
    """Liste des problèmes de format (liste vide = conforme au contrat C1)."""
    if not isinstance(detections, list):
        return ["la sortie doit être une liste"]
    errors = []
    for i, d in enumerate(detections):
        where = f"détection {i}"
        if not isinstance(d, dict) or set(d) != {"class", "bbox", "conf"}:
            errors.append(f"{where} : clés attendues class, bbox, conf")
            continue
        if d["class"] not in C1_CLASSES:
            errors.append(f"{where} : classe inconnue {d['class']!r}")
        conf = d["conf"]
        if isinstance(conf, bool) or not isinstance(conf, (int, float)) or not 0 <= conf <= 1:
            errors.append(f"{where} : conf doit être un nombre entre 0 et 1")
        box = d["bbox"]
        if not (isinstance(box, list) and len(box) == 4 and all(isinstance(v, (int, float)) and not isinstance(v, bool) for v in box)):
            errors.append(f"{where} : bbox doit être [x1, y1, x2, y2]")
            continue
        x1, y1, x2, y2 = box
        if x1 > x2 or y1 > y2:
            errors.append(f"{where} : bbox avec x1 > x2 ou y1 > y2")
        if min(box) < 0 or (width is not None and x2 > width + 1) or (height is not None and y2 > height + 1):
            errors.append(f"{where} : bbox hors de l'image")
    return errors
