"""Détection des personnes et lecture des sources (image, vidéo, webcam).

Tant que le modèle EPI (C1) n'est pas livré, les personnes sont détectées avec
un YOLO COCO standard (YOLO11n, classe 0 = person), le même que celui de la
baseline (`training/baseline_predict.py`).

Les détections sont renvoyées au format C1 :
    {"class": "person", "bbox": [x1, y1, x2, y2], "conf": 0.91}
avec `bbox` en pixels de l'image d'origine.
"""

from __future__ import annotations

import os
import sys
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Iterator

import numpy as np

PERSON_MODEL = Path("models/yolo11n.pt")
COCO_PERSON = 0
# C1 : on infère avec un seuil bas ; le seuil réel vient de la zone (conf_threshold, C3).
INFERENCE_CONF = 0.10
# Image fixe : on ignore les personnes sous 0,25, comme ByteTrack qui ne crée
# pas de nouvelle piste sous ce seuil (track_high_thresh). Évite les fantômes.
MIN_PERSON_CONF = 0.25
IMG_SIZE = 640
TARGET_FPS = 5.0  # objectif du CDC : environ 5 images analysées par seconde

IMAGE_EXT = {".jpg", ".jpeg", ".png", ".bmp", ".webp"}


def use_openvino() -> bool:
    """OpenVINO si le paquet est installé, sauf si SAFETY_VISION_BACKEND=pytorch."""
    if os.getenv("SAFETY_VISION_BACKEND", "openvino").lower() == "pytorch":
        return False
    try:
        import openvino  # noqa: F401
    except ImportError:
        return False
    return True


def to_openvino(model, imgsz: int = IMG_SIZE):
    """Version OpenVINO d'un modèle PyTorch, exportée une fois puis réutilisée.

    Mesuré sur CPU Intel (i7-1355U, 640 px) : 351 ms → 53 ms pour les deux modèles.
    L'export est rangé à côté des poids, dans `<nom>_<imgsz>_openvino_model/`
    (le suffixe `_openvino_model` permet à Ultralytics de reconnaître le format).
    """
    from ultralytics import YOLO

    weights = Path(model.ckpt_path)
    target = weights.with_name(f"{weights.stem}_{imgsz}_openvino_model")
    if not target.exists():
        exported = Path(model.export(format="openvino", imgsz=imgsz, verbose=False))
        exported.rename(target)
    return YOLO(str(target), task="detect")


def load_yolo(weights: str | Path, imgsz: int = IMG_SIZE):
    """Charge des poids `.pt`, puis passe en OpenVINO si possible."""
    from ultralytics import YOLO

    model = YOLO(str(weights))
    if not use_openvino():
        return model
    try:
        return to_openvino(model, imgsz)
    except Exception as exc:  # export impossible : on reste en PyTorch, plus lent mais fonctionnel
        print(f"OpenVINO indisponible ({exc}) : PyTorch utilisé")
        return model


def load_model(weights: str | Path = PERSON_MODEL, imgsz: int = IMG_SIZE):
    """Modèle de détection des personnes. Les poids officiels sont téléchargés au premier lancement."""
    weights = Path(weights)
    weights.parent.mkdir(parents=True, exist_ok=True)
    return load_yolo(weights, imgsz)


def result_to_c1(result, class_map: dict[int, str] | None = None) -> list[dict]:
    """Convertit un résultat Ultralytics en détections C1.

    Si le résultat vient du tracking, chaque détection suivie reçoit aussi
    le `track_id` brut attribué par ByteTrack.
    """
    class_map = class_map or {COCO_PERSON: "person"}
    boxes = result.boxes
    if boxes is None or len(boxes) == 0:
        return []
    ids = boxes.id.tolist() if boxes.id is not None else [None] * len(boxes)
    out = []
    for cls_id, xyxy, conf, tid in zip(boxes.cls.tolist(), boxes.xyxy.tolist(), boxes.conf.tolist(), ids):
        name = class_map.get(int(cls_id))
        if name is None:
            continue
        det = {"class": name, "bbox": [round(float(v), 1) for v in xyxy], "conf": round(float(conf), 3)}
        if tid is not None:
            det["track_id"] = int(tid)
        out.append(det)
    return out


class PersonDetector:
    """Détection image par image, sans suivi (images fixes)."""

    def __init__(self, model=None, conf: float = INFERENCE_CONF, imgsz: int = IMG_SIZE) -> None:
        self.model = model if model is not None else load_model()
        self.conf = conf
        self.imgsz = imgsz

    def detect(self, image: np.ndarray) -> list[dict]:
        result = self.model.predict(
            image, classes=[COCO_PERSON], conf=self.conf, imgsz=self.imgsz, verbose=False
        )[0]
        persons = [p for p in result_to_c1(result) if p["conf"] >= MIN_PERSON_CONF]
        # Image fixe : numérotation de gauche à droite (Person 1, Person 2…)
        persons.sort(key=lambda p: p["bbox"][0])
        for i, p in enumerate(persons, start=1):
            p["track_id"] = i
        return persons


# --- Sources -----------------------------------------------------------------


@dataclass
class Frame:
    idx: int        # numéro de la frame dans la source
    time_s: float   # position dans la vidéo, ou temps écoulé pour la webcam
    image: np.ndarray


def is_image(source: str | int) -> bool:
    return isinstance(source, str) and Path(source).suffix.lower() in IMAGE_EXT


def open_capture(source: str | int):
    import cv2

    if isinstance(source, int) and sys.platform == "win32":
        return cv2.VideoCapture(source, cv2.CAP_DSHOW)  # ouverture plus rapide sous Windows
    return cv2.VideoCapture(source)


def iter_frames(source: str | int, target_fps: float | None = TARGET_FPS) -> Iterator[Frame]:
    """Parcourt une image, une vidéo ou une webcam (`source` entier).

    - Vidéo : on garde environ `target_fps` frames par seconde de vidéo
      (les autres sont sautées sans être décodées) ; `None` = toutes les frames.
    - Webcam : chaque lecture renvoie l'image la plus récente ; la cadence
      réelle dépend de la vitesse d'analyse.
    """
    import cv2

    if is_image(source):
        image = cv2.imread(str(source))
        if image is None:
            raise FileNotFoundError(f"Image illisible : {source}")
        yield Frame(0, 0.0, image)
        return

    cap = open_capture(source)
    if not cap.isOpened():
        raise RuntimeError(f"Impossible d'ouvrir la source : {source}")
    try:
        if isinstance(source, int):
            t0, idx = time.monotonic(), 0
            while True:
                ok, image = cap.read()
                if not ok:
                    break
                yield Frame(idx, time.monotonic() - t0, image)
                idx += 1
        else:
            src_fps = cap.get(cv2.CAP_PROP_FPS) or 25.0
            step = 1 if not target_fps else max(1, round(src_fps / target_fps))
            idx = 0
            while True:
                if idx % step == 0:
                    ok, image = cap.read()
                    if not ok:
                        break
                    yield Frame(idx, idx / src_fps, image)
                elif not cap.grab():
                    break
                idx += 1
    finally:
        cap.release()
