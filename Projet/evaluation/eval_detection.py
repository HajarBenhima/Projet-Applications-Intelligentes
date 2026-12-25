"""Évaluation de la détection : mAP@50 et mAP@50-95 par classe (person, helmet, vest).

Le même script évalue la baseline publique et le modèle fine-tuné, sur les mêmes
images et avec le même calcul, pour une comparaison équitable :

    python evaluation/eval_detection.py baseline  --split test
    python evaluation/eval_detection.py finetuned --weights models/ppe_best.pt --split test

Calcul : appariement glouton par confiance décroissante (style COCO), pour chaque
seuil d'IoU de 0,50 à 0,95 (pas de 0,05) ; AP = aire sous la courbe
précision-rappel interpolée sur 101 points. Le résultat est écrit en JSON dans
`evaluation/results/`.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from training.c1_format import C1_CLASSES, c1_errors  # noqa: E402

IOU_THRESHOLDS = np.linspace(0.5, 0.95, 10)
DATASET = Path("data/processed/safety-ppe")


# ---------- vérité terrain ----------

def load_ground_truth(label_path: Path, width: int, height: int) -> list[dict]:
    """Labels YOLO (classe, cx, cy, w, h normalisés) → boîtes en pixels."""
    out = []
    if not label_path.exists():
        return out
    for line in label_path.read_text().splitlines():
        parts = line.split()
        if len(parts) != 5:
            continue
        c, cx, cy, w, h = int(parts[0]), *map(float, parts[1:])
        out.append({
            "class": C1_CLASSES[c],
            "bbox": [(cx - w / 2) * width, (cy - h / 2) * height, (cx + w / 2) * width, (cy + h / 2) * height],
        })
    return out


# ---------- métriques ----------

def iou_matrix(a: np.ndarray, b: np.ndarray) -> np.ndarray:
    """IoU entre deux ensembles de boîtes [N,4] et [M,4] au format xyxy."""
    if len(a) == 0 or len(b) == 0:
        return np.zeros((len(a), len(b)))
    x1 = np.maximum(a[:, None, 0], b[None, :, 0])
    y1 = np.maximum(a[:, None, 1], b[None, :, 1])
    x2 = np.minimum(a[:, None, 2], b[None, :, 2])
    y2 = np.minimum(a[:, None, 3], b[None, :, 3])
    inter = np.clip(x2 - x1, 0, None) * np.clip(y2 - y1, 0, None)
    area_a = (a[:, 2] - a[:, 0]) * (a[:, 3] - a[:, 1])
    area_b = (b[:, 2] - b[:, 0]) * (b[:, 3] - b[:, 1])
    return inter / (area_a[:, None] + area_b[None, :] - inter + 1e-9)


def match_image(preds: list[dict], gts: list[dict], cls: str) -> tuple[np.ndarray, np.ndarray, int]:
    """Pour une image et une classe : (confiances, matrice TP [n_pred, n_iou], nombre de vérités)."""
    p = sorted((d for d in preds if d["class"] == cls), key=lambda d: -d["conf"])
    g = [d for d in gts if d["class"] == cls]
    conf = np.array([d["conf"] for d in p], dtype=float)
    tp = np.zeros((len(p), len(IOU_THRESHOLDS)), dtype=bool)
    if p and g:
        ious = iou_matrix(np.array([d["bbox"] for d in p]), np.array([d["bbox"] for d in g]))
        for t, thr in enumerate(IOU_THRESHOLDS):
            taken = np.zeros(len(g), dtype=bool)
            for i in range(len(p)):
                cand = np.where(~taken & (ious[i] >= thr))[0]
                if len(cand):
                    j = cand[np.argmax(ious[i, cand])]
                    taken[j] = True
                    tp[i, t] = True
    return conf, tp, len(g)


def average_precision(tp: np.ndarray, conf: np.ndarray, n_gt: int) -> np.ndarray:
    """AP pour chaque seuil d'IoU (101 points de rappel)."""
    if n_gt == 0:
        return np.full(tp.shape[1], np.nan)
    if len(conf) == 0:
        return np.zeros(tp.shape[1])
    order = np.argsort(-conf, kind="stable")
    tp = tp[order]
    aps = []
    for t in range(tp.shape[1]):
        ctp = np.cumsum(tp[:, t])
        cfp = np.cumsum(~tp[:, t])
        recall = ctp / n_gt
        precision = ctp / (ctp + cfp)
        envelope = np.maximum.accumulate(precision[::-1])[::-1]
        points = np.linspace(0, 1, 101)
        idx = np.searchsorted(recall, points, side="left")
        aps.append(np.mean([envelope[i] if i < len(envelope) else 0.0 for i in idx]))
    return np.array(aps)


def evaluate(predictions: dict[str, list[dict]], ground_truth: dict[str, list[dict]], pr_conf: float = 0.25) -> dict:
    """mAP par classe + précision/rappel à `pr_conf` (IoU 0,5)."""
    per_class = {}
    for cls in C1_CLASSES:
        confs, tps, n_gt = [], [], 0
        for img, gts in ground_truth.items():
            c, t, n = match_image(predictions.get(img, []), gts, cls)
            confs.append(c)
            tps.append(t)
            n_gt += n
        conf = np.concatenate(confs) if confs else np.zeros(0)
        tp = np.concatenate(tps) if tps else np.zeros((0, len(IOU_THRESHOLDS)), dtype=bool)
        ap = average_precision(tp, conf, n_gt)
        keep = conf >= pr_conf
        n_tp = int(tp[keep, 0].sum())
        per_class[cls] = {
            "n_gt": n_gt,
            "n_pred": int(keep.sum()),
            "precision": round(n_tp / keep.sum(), 4) if keep.sum() else 0.0,
            "recall": round(n_tp / n_gt, 4) if n_gt else 0.0,
            "mAP50": round(float(ap[0]), 4),
            "mAP50_95": round(float(np.nanmean(ap)), 4),
        }
    return {
        "per_class": per_class,
        "mAP50": round(float(np.mean([v["mAP50"] for v in per_class.values()])), 4),
        "mAP50_95": round(float(np.mean([v["mAP50_95"] for v in per_class.values()])), 4),
        "pr_conf": pr_conf,
    }


# ---------- modèles ----------

def predict_baseline(images: list[Path], conf: float) -> dict[str, list[dict]]:
    from training.baseline_predict import load_baseline, load_person_model, persons_to_c1, to_c1

    ppe_model, person_model = load_baseline(), load_person_model()
    out = {}
    for img in images:
        rp = person_model.predict(str(img), conf=conf, verbose=False)[0]
        rh = ppe_model.predict(str(img), conf=conf, verbose=False)[0]
        out[img.name] = persons_to_c1(rp) + to_c1(rh)
    return out


def predict_finetuned(images: list[Path], conf: float, weights: Path) -> dict[str, list[dict]]:
    from ultralytics import YOLO

    model = YOLO(str(weights))
    out = {}
    for img in images:
        r = model.predict(str(img), conf=conf, verbose=False)[0]
        out[img.name] = [
            {"class": r.names[int(c)], "bbox": [float(v) for v in b], "conf": float(s)}
            for c, b, s in zip(r.boxes.cls.tolist(), r.boxes.xyxy.tolist(), r.boxes.conf.tolist())
        ]
    return out


def main() -> None:
    from PIL import Image

    ap = argparse.ArgumentParser()
    ap.add_argument("model", choices=["baseline", "finetuned"])
    ap.add_argument("--weights", type=Path, default=Path("models/ppe_best.pt"))
    ap.add_argument("--split", default="test")
    ap.add_argument("--conf", type=float, default=0.001, help="seuil minimal pour le calcul du mAP")
    ap.add_argument("--data", type=Path, default=DATASET)
    ap.add_argument("--out", type=Path, help="défaut : evaluation/results/detection_<modèle>_<split>.json")
    args = ap.parse_args()

    images = sorted((args.data / "images" / args.split).glob("*.jpg"))
    ground_truth = {}
    for img in images:
        with Image.open(img) as im:
            w, h = im.size
        ground_truth[img.name] = load_ground_truth(args.data / "labels" / args.split / f"{img.stem}.txt", w, h)

    if args.model == "baseline":
        preds = predict_baseline(images, args.conf)
    else:
        preds = predict_finetuned(images, args.conf, args.weights)

    bad = {k: e for k, v in preds.items() if (e := c1_errors(v))}
    if bad:
        raise SystemExit(f"sortie non conforme à C1 pour {len(bad)} images, ex. : {next(iter(bad.items()))}")

    result = {"model": args.model, "split": args.split, "n_images": len(images), **evaluate(preds, ground_truth)}
    out = args.out or Path("evaluation/results") / f"detection_{args.model}_{args.split}.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(result, indent=2))
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
