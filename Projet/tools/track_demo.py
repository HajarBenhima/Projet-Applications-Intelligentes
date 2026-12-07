"""Démo : personnes suivies, EPI et conformité sur une image, une vidéo ou la webcam.

Usage (depuis le dossier Projet/) :
    python tools/track_demo.py --source 0                          # webcam (activation explicite)
    python tools/track_demo.py --source 0 --zone entrepot
    python tools/track_demo.py --source data/videos/test1.mp4 --save data/videos/test1_annotated.mp4
    python tools/track_demo.py --source photo.jpg
Options : --zone (voir config/zones_dev.yaml), --fps 5, --no-show, --jsonl sortie.jsonl
Touche « q » pour arrêter.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from collections import Counter, deque
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import cv2  # noqa: E402

from src.vision.compliance import PPE_LABELS, ZONES_FILE, load_zones  # noqa: E402
from src.vision.detector import IMG_SIZE, TARGET_FPS, is_image, iter_frames  # noqa: E402
from src.vision.draw import draw_persons, draw_ppe, draw_status  # noqa: E402
from src.vision.alerts import EVIDENCE_DIR  # noqa: E402
from src.vision.pipeline import FrameAnalyzer  # noqa: E402
from src.vision.session import VisionSession  # noqa: E402
from src.vision.track_report import TrackReport  # noqa: E402


def parse_source(value: str) -> str | int:
    return int(value) if value.isdigit() else value


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--source", required=True, help="chemin d'une image ou d'une vidéo, ou numéro de webcam (0)")
    ap.add_argument("--zone", default="chantier", help="zone_id de config/zones_dev.yaml")
    ap.add_argument("--zones-file", type=Path, default=ZONES_FILE)
    ap.add_argument("--fps", type=float, default=TARGET_FPS, help="frames analysées par seconde de vidéo")
    ap.add_argument("--imgsz", type=int, default=IMG_SIZE, help="taille d'entrée des modèles (640, 480…)")
    ap.add_argument("--save", type=Path, help="vidéo ou image annotée à écrire")
    ap.add_argument("--jsonl", type=Path, help="résultats par frame (une ligne JSON par frame)")
    ap.add_argument("--no-show", action="store_true", help="ne pas ouvrir de fenêtre")
    ap.add_argument("--evidence-dir", type=Path, default=EVIDENCE_DIR, help="dossier des images justificatives")
    ap.add_argument("--alerts-json", type=Path, help="écrire les alertes C2 dans ce fichier JSON")
    args = ap.parse_args()

    zones = load_zones(args.zones_file)
    if args.zone not in zones:
        sys.exit(f"Zone inconnue : {args.zone} (disponibles : {', '.join(zones)})")
    zone = zones[args.zone]

    source = parse_source(args.source)
    image_mode = is_image(source)
    mode = "image" if image_mode else ("webcam" if isinstance(source, int) else "video")
    analyzer = FrameAnalyzer(zone, image_mode=image_mode, imgsz=args.imgsz)
    print(f"Zone « {zone.name} » : EPI obligatoires {', '.join(zone.required_ppe)}, seuil {zone.conf_threshold}")
    print("Préparation des modèles…")
    analyzer.warmup()
    session = VisionSession(zone, mode, analyzer=analyzer, evidence_dir=args.evidence_dir)
    report = TrackReport()

    writer = None
    jsonl = args.jsonl.open("w", encoding="utf-8") if args.jsonl else None
    durations: deque[float] = deque(maxlen=20)
    step_ms: dict[str, deque[float]] = {k: deque(maxlen=20) for k in ("persons", "ppe", "rules")}
    last_state: dict[int, str] = {}
    n_frames = 0
    n_alerts = 0
    last_alert_text = ""

    try:
        for frame in iter_frames(source, args.fps):
            t0 = time.perf_counter()
            processed = session.process(frame.image, frame.time_s, frame.idx)
            result = processed.analysis
            report.update(result.persons, frame.time_s)
            for a in processed.alerts:
                n_alerts += 1
                last_alert_text = f"ALERTE Person {a['track_id']} : {PPE_LABELS[a['ppe']]} ({a['video_time_s']:.1f} s)"
                print(f"{last_alert_text} - confiance {a['confidence']:.2f} - image : {a['evidence_path']}")
            durations.append(time.perf_counter() - t0)
            n_frames += 1
            fps = len(durations) / sum(durations)
            for k, v in result.timings_ms.items():
                step_ms[k].append(v)
            for p in result.persons:
                last_state[p["track_id"]] = p["state"]

            shown = draw_ppe(draw_persons(frame.image, result.persons), result.ppe, zone.conf_threshold)
            draw_status(shown, f"Analyse en cours ({mode}, zone {zone.zone_id}) - {len(result.persons)} pers. - "
                               f"{fps:.1f} img/s - {n_alerts} alerte(s)  {last_alert_text}")
            if jsonl:
                jsonl.write(json.dumps({"frame_idx": frame.idx, "video_time_s": round(frame.time_s, 2),
                                        "persons": result.persons}, ensure_ascii=False) + "\n")
            if args.save:
                args.save.parent.mkdir(parents=True, exist_ok=True)
                if image_mode:
                    cv2.imwrite(str(args.save), shown)
                else:
                    if writer is None:
                        h, w = shown.shape[:2]
                        writer = cv2.VideoWriter(str(args.save), cv2.VideoWriter_fourcc(*"mp4v"), args.fps, (w, h))
                    writer.write(shown)
            if image_mode:
                for p in result.persons:
                    print(f"  Person {p['track_id']} : {p['state']} - {p['reason']}")
            if not args.no_show:
                cv2.imshow("Safety - conformite EPI", shown)
                if cv2.waitKey(0 if image_mode else 1) & 0xFF == ord("q"):
                    break
    finally:
        if writer:
            writer.release()
        if jsonl:
            jsonl.close()
        cv2.destroyAllWindows()

    mean_fps = len(durations) / sum(durations) if durations else 0.0
    states = Counter(last_state.values())
    ms = {k: (sum(v) / len(v) if v else 0.0) for k, v in step_ms.items()}
    print(f"{n_frames} frame(s) analysée(s) · {len(last_state)} personne(s) (estimation) · "
          f"{mean_fps:.1f} img/s · dernier état : {dict(states)} · {n_alerts} alerte(s)")
    print(f"Temps moyen par frame : personnes {ms['persons']:.0f} ms · EPI {ms['ppe']:.0f} ms · "
          f"règles {ms['rules']:.1f} ms (imgsz {args.imgsz})")
    if not image_mode:
        print("Stabilité du tracking :")
        print("\n".join(report.summary_lines()))
    print("Résumé de session (C2) :")
    print(json.dumps(session.finish(), indent=2, ensure_ascii=False))
    if args.alerts_json:
        args.alerts_json.parent.mkdir(parents=True, exist_ok=True)
        args.alerts_json.write_text(json.dumps(session.alerts, indent=2, ensure_ascii=False), encoding="utf-8")
        print(f"Alertes C2 écrites dans {args.alerts_json}")


if __name__ == "__main__":
    main()
