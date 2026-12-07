"""Démo : détection et suivi des personnes sur une image, une vidéo ou la webcam.

Usage (depuis le dossier Projet/) :
    python tools/track_demo.py --source 0                          # webcam (activation explicite)
    python tools/track_demo.py --source data/videos/test1.mp4
    python tools/track_demo.py --source data/videos/test1.mp4 --save data/videos/test1_tracked.mp4
    python tools/track_demo.py --source photo.jpg
Options : --fps 5 (cadence d'analyse des vidéos), --no-show, --jsonl sortie.jsonl
Touche « q » pour arrêter.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from collections import deque
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import cv2  # noqa: E402

from src.vision.detector import TARGET_FPS, PersonDetector, is_image, iter_frames, load_model  # noqa: E402
from src.vision.draw import draw_persons, draw_status  # noqa: E402
from src.vision.tracker import PersonTracker  # noqa: E402


def parse_source(value: str) -> str | int:
    return int(value) if value.isdigit() else value


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--source", required=True, help="chemin d'une image ou d'une vidéo, ou numéro de webcam (0)")
    ap.add_argument("--fps", type=float, default=TARGET_FPS, help="frames analysées par seconde de vidéo")
    ap.add_argument("--save", type=Path, help="vidéo ou image annotée à écrire")
    ap.add_argument("--jsonl", type=Path, help="détections par frame (une ligne JSON par frame)")
    ap.add_argument("--no-show", action="store_true", help="ne pas ouvrir de fenêtre")
    args = ap.parse_args()

    source = parse_source(args.source)
    model = load_model()
    image_mode = is_image(source)
    analyser = PersonDetector(model) if image_mode else PersonTracker(model)
    mode = "image" if image_mode else ("webcam" if isinstance(source, int) else "video")

    writer = None
    jsonl = args.jsonl.open("w", encoding="utf-8") if args.jsonl else None
    durations: deque[float] = deque(maxlen=20)
    n_frames = 0

    try:
        for frame in iter_frames(source, args.fps):
            t0 = time.perf_counter()
            persons = analyser.detect(frame.image) if image_mode else analyser.update(frame.image)
            durations.append(time.perf_counter() - t0)
            n_frames += 1
            fps = len(durations) / sum(durations)

            shown = draw_status(
                draw_persons(frame.image, persons),
                f"Analyse en cours ({mode}) - {len(persons)} personne(s) - {fps:.1f} img/s",
            )
            if jsonl:
                jsonl.write(json.dumps({"frame_idx": frame.idx, "video_time_s": round(frame.time_s, 2),
                                        "persons": persons}) + "\n")
            if args.save:
                args.save.parent.mkdir(parents=True, exist_ok=True)
                if image_mode:
                    cv2.imwrite(str(args.save), shown)
                else:
                    if writer is None:
                        h, w = shown.shape[:2]
                        writer = cv2.VideoWriter(str(args.save), cv2.VideoWriter_fourcc(*"mp4v"), args.fps, (w, h))
                    writer.write(shown)
            if not args.no_show:
                cv2.imshow("Safety - suivi des personnes", shown)
                if cv2.waitKey(0 if image_mode else 1) & 0xFF == ord("q"):
                    break
    finally:
        if writer:
            writer.release()
        if jsonl:
            jsonl.close()
        cv2.destroyAllWindows()

    n_persons = len({p["track_id"] for p in persons}) if image_mode else analyser.n_tracks
    mean_fps = len(durations) / sum(durations) if durations else 0.0
    print(f"{n_frames} frame(s) analysée(s) · {n_persons} personne(s) distincte(s) (estimation) · "
          f"{mean_fps:.1f} img/s (moyenne glissante)")


if __name__ == "__main__":
    main()
