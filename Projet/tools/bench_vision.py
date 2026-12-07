"""Compare la vitesse des deux modèles (personnes, EPI) selon la taille d'entrée et le format.

Une seule image de la webcam (ou un fichier) est analysée plusieurs fois par configuration :
on mesure le temps du modèle seul, sans affichage ni webcam.

Usage (depuis le dossier Projet/) :
    python tools/bench_vision.py --source 0                     # PyTorch, 640 et 480
    python tools/bench_vision.py --source 0 --openvino          # ajoute OpenVINO (pip install openvino)
"""

from __future__ import annotations

import argparse
import os
import statistics
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
os.environ["SAFETY_VISION_BACKEND"] = "pytorch"  # on part des modèles PyTorch pour comparer

from src.vision.detector import COCO_PERSON, iter_frames, load_model  # noqa: E402
from src.vision.ppe import load_ppe_model, ppe_class_map  # noqa: E402

RUNS = 20
WARMUP = 3


def grab_image(source):
    for i, frame in enumerate(iter_frames(source, target_fps=None)):
        if isinstance(source, str) or i >= 10:  # webcam : on laisse l'exposition se stabiliser
            return frame.image
    raise RuntimeError("Aucune image lue")


def export_openvino(model, imgsz: int):
    """Exporte vers OpenVINO dans un dossier propre à la taille d'entrée.

    Ultralytics écrit toujours dans `<nom>_openvino_model/` : sous Windows, ce dossier
    reste verrouillé tant que le modèle exporté précédemment est chargé. On renomme
    donc chaque export (`<nom>_480_openvino_model/`…) avant de le charger. Le suffixe
    `_openvino_model` doit rester : c'est à lui qu'Ultralytics reconnaît le format.
    """
    import shutil

    from ultralytics import YOLO

    exported = Path(model.export(format="openvino", imgsz=imgsz, verbose=False))
    stem = exported.name.removesuffix("_openvino_model")
    target = exported.with_name(f"{stem}_{imgsz}_openvino_model")
    if target.exists():
        shutil.rmtree(target)
    exported.rename(target)
    return YOLO(str(target), task="detect")


def time_model(model, image, imgsz: int, classes: list[int]) -> tuple[float, float]:
    for _ in range(WARMUP):
        model.predict(image, imgsz=imgsz, classes=classes, conf=0.10, verbose=False)
    times = []
    for _ in range(RUNS):
        t0 = time.perf_counter()
        model.predict(image, imgsz=imgsz, classes=classes, conf=0.10, verbose=False)
        times.append((time.perf_counter() - t0) * 1000)
    return statistics.median(times), statistics.pstdev(times)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--source", default="0", help="numéro de webcam ou chemin d'image")
    ap.add_argument("--sizes", default="640,480", help="tailles d'entrée à comparer")
    ap.add_argument("--openvino", action="store_true", help="comparer aussi le format OpenVINO")
    args = ap.parse_args()

    source = int(args.source) if args.source.isdigit() else args.source
    image = grab_image(source)
    sizes = [int(s) for s in args.sizes.split(",")]

    person_pt, ppe_pt = load_model(), load_ppe_model()
    ppe_classes = list(ppe_class_map(ppe_pt.names))
    formats = {"pytorch": (person_pt, ppe_pt)}

    rows = []
    for imgsz in sizes:
        if args.openvino:
            formats["openvino"] = (export_openvino(person_pt, imgsz), export_openvino(ppe_pt, imgsz))
        for fmt, (pm, em) in formats.items():
            p_med, p_sd = time_model(pm, image, imgsz, [COCO_PERSON])
            e_med, e_sd = time_model(em, image, imgsz, ppe_classes)
            rows.append((fmt, imgsz, p_med, p_sd, e_med, e_sd))

    print(f"\nImage {image.shape[1]}x{image.shape[0]}, médiane sur {RUNS} passages\n")
    print(f"{'format':<10}{'imgsz':>6}{'personnes (ms)':>18}{'EPI (ms)':>14}{'total (ms)':>12}{'img/s max':>11}")
    for fmt, imgsz, p_med, p_sd, e_med, e_sd in rows:
        total = p_med + e_med
        print(f"{fmt:<10}{imgsz:>6}{p_med:>11.0f} ±{p_sd:<4.0f}{e_med:>9.0f} ±{e_sd:<4.0f}{total:>10.0f}{1000 / total:>11.1f}")


if __name__ == "__main__":
    main()
