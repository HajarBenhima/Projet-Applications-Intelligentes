"""Détection des EPI (casques et gilets) au format C1.

Modèle utilisé, dans cet ordre :
1. `models/ppe_best.pt` s'il existe : modèle fine-tuné livré par Hajar (C1) ;
2. sinon la baseline publique notée dans `docs/contracts.md` :
   SafetyVision YOLOv8 v2 (Hugging Face `ayushgupta7777/safetyvision-yolov8`,
   `v2/best.pt`, AGPL-3.0), téléchargée au premier lancement.

Les noms de classes des deux modèles sont ramenés aux noms C1 (`helmet`, `vest`).
Les personnes ne viennent pas de ce modèle mais du YOLO COCO (voir `detector.py`).
"""

from __future__ import annotations

from pathlib import Path

import numpy as np

from src.vision.detector import IMG_SIZE, INFERENCE_CONF, load_yolo, result_to_c1

FINETUNED_MODEL = Path("models/ppe_best.pt")
BASELINE_REPO = "ayushgupta7777/safetyvision-yolov8"
BASELINE_FILE = "v2/best.pt"

# Noms de classes des modèles (en minuscules) → noms C1. Les classes « NO-… » sont ignorées.
NAME_TO_PPE = {"hardhat": "helmet", "helmet": "helmet", "safety vest": "vest", "vest": "vest"}


def load_ppe_model(weights: str | Path | None = None, imgsz: int = IMG_SIZE):
    if weights is None and FINETUNED_MODEL.exists():
        weights = FINETUNED_MODEL
    if weights is None:
        from huggingface_hub import hf_hub_download

        weights = hf_hub_download(BASELINE_REPO, BASELINE_FILE)
    return load_yolo(weights, imgsz)


def ppe_class_map(names: dict[int, str]) -> dict[int, str]:
    """{id du modèle: nom C1} pour les seules classes casque et gilet."""
    return {int(i): NAME_TO_PPE[n.lower()] for i, n in names.items() if n.lower() in NAME_TO_PPE}


class PPEDetector:
    def __init__(self, model=None, conf: float = INFERENCE_CONF, imgsz: int = IMG_SIZE) -> None:
        self.model = model if model is not None else load_ppe_model(imgsz=imgsz)
        self.class_map = ppe_class_map(self.model.names)
        if set(self.class_map.values()) != {"helmet", "vest"}:
            raise ValueError(f"Le modèle EPI doit détecter casques et gilets : classes {self.model.names}")
        self.conf = conf
        self.imgsz = imgsz

    def detect(self, image: np.ndarray) -> list[dict]:
        result = self.model.predict(
            image, classes=list(self.class_map), conf=self.conf, imgsz=self.imgsz, verbose=False
        )[0]
        return result_to_c1(result, self.class_map)
