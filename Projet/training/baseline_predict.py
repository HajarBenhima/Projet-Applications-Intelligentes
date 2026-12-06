"""Baseline publique (sans fine-tuning) → sortie au format C1.

Modèle : SafetyVision YOLOv8 v2 (Hugging Face `ayushgupta7777/safetyvision-yolov8`,
`v2/best.pt`, AGPL-3.0) pour `helmet` et `vest`.

Les personnes viennent d'un YOLO COCO standard (`yolo11n.pt`, classe 0) : sur les
200 images de validation de Construction-PPE, SafetyVision ne sort que 15 `Person`
pour 481 dans la vérité terrain (conf 0.25), alors que casques et gilets sont bien
détectés. Voir `docs/data_decision.md`.

Usage :
    python training/baseline_predict.py chemin/image.jpg [--conf 0.10]
"""

from __future__ import annotations

import argparse
import json

BASELINE_REPO = "ayushgupta7777/safetyvision-yolov8"
BASELINE_FILE = "v2/best.pt"
CLASS_MAP = {"Hardhat": "helmet", "Safety Vest": "vest"}
PERSON_MODEL = "models/yolo11n.pt"  # COCO, classe 0 = person


def load_baseline():
    from huggingface_hub import hf_hub_download
    from ultralytics import YOLO

    return YOLO(hf_hub_download(BASELINE_REPO, BASELINE_FILE))


def load_person_model():
    from ultralytics import YOLO

    return YOLO(PERSON_MODEL)


def persons_to_c1(result) -> list[dict]:
    """Garde uniquement la classe COCO `person` (id 0)."""
    return [
        {"class": "person", "bbox": [round(v, 1) for v in xyxy], "conf": round(conf, 3)}
        for cls_id, xyxy, conf in zip(
            result.boxes.cls.tolist(), result.boxes.xyxy.tolist(), result.boxes.conf.tolist()
        )
        if int(cls_id) == 0
    ]


def to_c1(result) -> list[dict]:
    """Convertit un résultat SafetyVision en détections C1 (casques et gilets)."""
    names = result.names
    out = []
    for cls_id, xyxy, conf in zip(
        result.boxes.cls.tolist(), result.boxes.xyxy.tolist(), result.boxes.conf.tolist()
    ):
        name = CLASS_MAP.get(names[int(cls_id)])
        if name is None:
            continue
        out.append({"class": name, "bbox": [round(v, 1) for v in xyxy], "conf": round(conf, 3)})
    return out


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("source")
    ap.add_argument("--conf", type=float, default=0.10)
    args = ap.parse_args()

    ppe_model, person_model = load_baseline(), load_person_model()
    ppe_results = ppe_model.predict(args.source, conf=args.conf, verbose=False)
    person_results = person_model.predict(args.source, conf=args.conf, verbose=False)
    for rp, rh in zip(person_results, ppe_results):
        dets = persons_to_c1(rp) + to_c1(rh)
        print(json.dumps({"image": rh.path, "detections": dets}, ensure_ascii=False))


if __name__ == "__main__":
    main()
