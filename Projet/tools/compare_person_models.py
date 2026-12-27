"""Compare la détection des personnes : YOLO11n COCO (utilisé) contre la classe `person` du modèle C1.

Question (ADR 010) : quel modèle trouve le mieux les personnes dans les conditions de la démo ?
La vidéo est filmée avec un nombre de personnes **connu et constant** (par défaut 1, toujours
dans le champ) : la bonne réponse est donc connue pour chaque image, sans annotation.

Usage (depuis le dossier Projet/) :
    python tools/compare_person_models.py --record --seconds 60     # filme puis compare
    python tools/compare_person_models.py --source data/videos/comparaison/webcam_xxx.mp4
    python tools/compare_person_models.py --source video.mp4 --persons 2

Les deux modèles reçoivent exactement les mêmes images (5 par seconde de vidéo), avec le même
traitement que le pipeline : inférence à 0,10, boîtes « morceau de personne » écartées
(ADR 017), puis comptage aux seuils 0,25 et 0,40 (`conf_threshold` des zones).

Sorties dans `runs/compare_persons/<date>/` (non versionné) : `rapport.json` et, pour vérifier
à l'œil, les images où les deux modèles ne sont pas d'accord (COCO à gauche, C1 à droite).
La vidéo est rangée dans `data/videos/comparaison/` (non versionné).
"""

from __future__ import annotations

import argparse
import json
import statistics
import sys
import time
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import cv2  # noqa: E402
import numpy as np  # noqa: E402

from src.vision.detector import (  # noqa: E402
    COCO_PERSON, IMG_SIZE, INFERENCE_CONF, TARGET_FPS, iter_frames, load_model, load_yolo, open_capture, result_to_c1,
)
from src.vision.ppe import FINETUNED_MODEL  # noqa: E402
from src.vision.tracker import drop_part_boxes  # noqa: E402

THRESHOLDS = (0.25, 0.40)
VIDEO_DIR = Path("data/videos/comparaison")
OUT_DIR = Path("runs/compare_persons")
MAX_DISAGREEMENT_IMAGES = 40


# --- Enregistrement --------------------------------------------------------------


def record(camera: int, seconds: float) -> Path:
    """Filme la webcam (640×480) avec un compte à rebours, et renvoie le chemin de la vidéo."""
    VIDEO_DIR.mkdir(parents=True, exist_ok=True)
    path = VIDEO_DIR / f"webcam_{datetime.now():%Y%m%d_%H%M%S}.mp4"
    cap = open_capture(camera)
    if not cap.isOpened():
        raise RuntimeError(f"Webcam {camera} introuvable")
    cap.set(cv2.CAP_PROP_FRAME_WIDTH, 640)
    cap.set(cv2.CAP_PROP_FRAME_HEIGHT, 480)
    try:
        t_ready = time.monotonic() + 5  # 5 s pour se mettre en place
        while time.monotonic() < t_ready:
            ok, img = cap.read()
            if not ok:
                raise RuntimeError("Lecture de la webcam impossible")
            cv2.putText(img, f"Debut dans {int(t_ready - time.monotonic()) + 1} s", (20, 50),
                        cv2.FONT_HERSHEY_SIMPLEX, 1.2, (0, 200, 255), 3)
            cv2.imshow("Enregistrement", img)
            cv2.waitKey(1)

        frames, t0 = [], time.monotonic()
        while time.monotonic() - t0 < seconds:
            ok, img = cap.read()
            if not ok:
                break
            frames.append(img)
            view = img.copy()
            cv2.circle(view, (25, 25), 10, (0, 0, 255), -1)
            cv2.putText(view, f"{seconds - (time.monotonic() - t0):.0f} s", (45, 35),
                        cv2.FONT_HERSHEY_SIMPLEX, 1.0, (0, 0, 255), 2)
            cv2.imshow("Enregistrement", view)
            if cv2.waitKey(1) & 0xFF == ord("q"):
                break
        duration = time.monotonic() - t0
    finally:
        cap.release()
        cv2.destroyAllWindows()

    if not frames:
        raise RuntimeError("Aucune image enregistrée")
    fps = len(frames) / duration  # cadence réelle, pour que la durée de la vidéo soit juste
    h, w = frames[0].shape[:2]
    writer = cv2.VideoWriter(str(path), cv2.VideoWriter_fourcc(*"mp4v"), fps, (w, h))
    for img in frames:
        writer.write(img)
    writer.release()
    print(f"Vidéo enregistrée : {path} ({duration:.0f} s, {fps:.1f} img/s)")
    return path


# --- Détection -------------------------------------------------------------------


class PersonModel:
    def __init__(self, name: str, model, person_class: int) -> None:
        self.name, self.model, self.person_class = name, model, person_class
        self.times_ms: list[float] = []

    def detect(self, image: np.ndarray) -> list[dict]:
        t = time.perf_counter()
        result = self.model.predict(image, classes=[self.person_class], conf=INFERENCE_CONF,
                                    imgsz=IMG_SIZE, verbose=False)[0]
        self.times_ms.append((time.perf_counter() - t) * 1000)
        return drop_part_boxes(result_to_c1(result, {self.person_class: "person"}))


def load_models() -> list[PersonModel]:
    coco = load_model()
    c1 = load_yolo(FINETUNED_MODEL)
    person_ids = [i for i, n in c1.names.items() if n.lower() == "person"]
    if not person_ids:
        raise SystemExit(f"Le modèle C1 n'a pas de classe person : {c1.names}")
    return [PersonModel("YOLO11n COCO", coco, COCO_PERSON), PersonModel("C1 (ppe_best)", c1, int(person_ids[0]))]


def draw(image: np.ndarray, persons: list[dict], thr: float, title: str) -> np.ndarray:
    out = image.copy()
    for p in persons:
        x1, y1, x2, y2 = map(int, p["bbox"])
        color = (0, 200, 0) if p["conf"] >= thr else (0, 165, 255)
        cv2.rectangle(out, (x1, y1), (x2, y2), color, 2)
        cv2.putText(out, f"{p['conf']:.2f}", (x1 + 3, max(y1 + 22, 22)), cv2.FONT_HERSHEY_SIMPLEX, 0.7, color, 2)
    cv2.putText(out, title, (10, out.shape[0] - 12), cv2.FONT_HERSHEY_SIMPLEX, 0.8, (255, 255, 255), 2)
    return out


# --- Comparaison -----------------------------------------------------------------


def summarize(counts: list[int], best_confs: list[float], expected: int) -> dict:
    n = len(counts)
    return {
        "images_avec_personne_pct": round(100 * sum(c >= 1 for c in counts) / n, 1),
        "images_compte_exact_pct": round(100 * sum(c == expected for c in counts) / n, 1),
        "images_personne_manquee": sum(c < expected for c in counts),
        "images_personne_en_trop": sum(c > expected for c in counts),
        "boites_en_trop": sum(max(0, c - expected) for c in counts),
        "confiance_mediane_meilleure_boite": round(statistics.median(best_confs), 3) if best_confs else None,
    }


def compare(source: str, expected: int, fps: float) -> dict:
    models = load_models()
    out_dir = OUT_DIR / datetime.now().strftime("%Y%m%d_%H%M%S")
    img_dir = out_dir / "desaccords"
    img_dir.mkdir(parents=True, exist_ok=True)

    per_model = {m.name: {"dets": []} for m in models}
    saved = n_frames = 0
    for frame in iter_frames(source, fps):
        n_frames += 1
        dets = [m.detect(frame.image) for m in models]
        for m, d in zip(models, dets):
            per_model[m.name]["dets"].append(d)
        # Images de désaccord au seuil 0,40 : vérifier à l'œil qui a raison
        counts = [sum(p["conf"] >= 0.40 for p in d) for d in dets]
        if counts[0] != counts[1] and saved < MAX_DISAGREEMENT_IMAGES:
            side = np.hstack([draw(frame.image, d, 0.40, f"{m.name} : {c}") for m, d, c in zip(models, dets, counts)])
            cv2.imwrite(str(img_dir / f"t{frame.time_s:06.1f}s.jpg"), side)
            saved += 1
    if n_frames == 0:
        raise SystemExit(f"Aucune image lue dans {source}")

    report = {"source": source, "personnes_attendues": expected, "images_analysees": n_frames,
              "images_par_seconde_de_video": fps, "images_de_desaccord_gardees": saved, "modeles": {}}
    for m in models:
        dets = per_model[m.name]["dets"]
        entry = {"temps_ms_median": round(statistics.median(m.times_ms), 1)}
        for thr in THRESHOLDS:
            counts = [sum(p["conf"] >= thr for p in d) for d in dets]
            best = [max(p["conf"] for p in d) for d in dets if d]
            entry[f"seuil_{thr:.2f}"] = summarize(counts, best, expected)
        report["modeles"][m.name] = entry
    (out_dir / "rapport.json").write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    print_report(report)
    print(f"\nRapport : {out_dir / 'rapport.json'}")
    print(f"Images de désaccord (COCO à gauche, C1 à droite) : {img_dir}")
    return report


def print_report(r: dict) -> None:
    print(f"\n{r['images_analysees']} images, {r['personnes_attendues']} personne(s) attendue(s) sur chacune\n")
    names = list(r["modeles"])
    rows = [("Personne trouvée (% des images)", "images_avec_personne_pct", "%"),
            ("Bon nombre de personnes (%)", "images_compte_exact_pct", "%"),
            ("Images où une personne manque", "images_personne_manquee", ""),
            ("Images avec une personne en trop", "images_personne_en_trop", ""),
            ("Confiance médiane", "confiance_mediane_meilleure_boite", "")]
    for thr in THRESHOLDS:
        print(f"--- Seuil {thr:.2f} ---")
        print(f"{'':36}" + "".join(f"{n:>18}" for n in names))
        for label, key, unit in rows:
            vals = [r["modeles"][n][f"seuil_{thr:.2f}"][key] for n in names]
            print(f"{label:36}" + "".join(f"{str(v) + unit:>18}" for v in vals))
        print()
    print(f"{'Temps par image (ms, médiane)':36}" + "".join(f"{r['modeles'][n]['temps_ms_median']:>18}" for n in names))


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--record", action="store_true", help="filmer la webcam avant de comparer")
    ap.add_argument("--seconds", type=float, default=60, help="durée de l'enregistrement (défaut 60 s)")
    ap.add_argument("--camera", type=int, default=0)
    ap.add_argument("--source", help="vidéo déjà filmée (sinon --record)")
    ap.add_argument("--persons", type=int, default=1, help="nombre de personnes toujours dans le champ")
    ap.add_argument("--fps", type=float, default=TARGET_FPS, help="images analysées par seconde de vidéo")
    args = ap.parse_args()

    if args.record:
        source = str(record(args.camera, args.seconds))
    elif args.source:
        source = args.source
    else:
        ap.error("donner --record ou --source")
    compare(source, args.persons, args.fps)


if __name__ == "__main__":
    main()
