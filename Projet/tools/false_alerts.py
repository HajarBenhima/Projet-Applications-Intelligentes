"""Fausses alertes par heure, sur des vidéos où tout le monde porte ses EPI.

Chaque vidéo est analysée comme par l'API vidéo (5 images par seconde de vidéo, suivi,
conformité, alertes). Toute alerte sur une personne réellement équipée est une fausse
alerte : la page HTML produite montre l'image justificative de chaque alerte pour le
vérifier à l'œil, puis on reporte le nombre de fausses alertes dans `docs/vision.md`.

Usage (depuis le dossier Projet/) :
    python tools/false_alerts.py data/videos/equipes            # zone chantier (casque + gilet)
    python tools/false_alerts.py data/videos/equipes --zone entrepot
Résultat : runs/false_alerts/<date>/rapport.html et rapport.json
"""

from __future__ import annotations

import argparse
import html
import json
import sys
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import cv2  # noqa: E402

from src.vision.compliance import PPE_LABELS, ZONES_FILE, load_zones  # noqa: E402
from src.vision.detector import TARGET_FPS, iter_frames  # noqa: E402
from src.vision.pipeline import FrameAnalyzer  # noqa: E402
from src.vision.session import VisionSession  # noqa: E402

VIDEO_EXT = {".mp4", ".avi", ".mov", ".mkv"}
OUT_DIR = Path("runs/false_alerts")


def video_duration(path: Path) -> float:
    cap = cv2.VideoCapture(str(path))
    n, fps = cap.get(cv2.CAP_PROP_FRAME_COUNT), cap.get(cv2.CAP_PROP_FPS) or 25.0
    cap.release()
    return n / fps


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("folder", type=Path, help="dossier de vidéos de personnes équipées")
    ap.add_argument("--zone", default="chantier")
    args = ap.parse_args()

    zone = load_zones(ZONES_FILE)[args.zone]
    videos = sorted(p for p in args.folder.iterdir() if p.suffix.lower() in VIDEO_EXT)
    if not videos:
        sys.exit(f"Aucune vidéo dans {args.folder}")
    out = OUT_DIR / f"{datetime.now():%Y%m%d_%H%M%S}"
    evidence = out / "evidence"
    analyzer = FrameAnalyzer(zone, image_mode=False)
    print(f"Zone « {zone.name} » : {', '.join(zone.required_ppe)} · {len(videos)} vidéo(s)")
    analyzer.warmup()

    rows = []
    for path in videos:
        analyzer.reset()  # nouvelle vidéo : on oublie les pistes de la précédente
        session = VisionSession(zone, "video", analyzer=analyzer, evidence_dir=evidence)
        for frame in iter_frames(str(path), TARGET_FPS):
            session.process(frame.image, frame.time_s, frame.idx)
        summary = session.finish()
        duration = video_duration(path)
        rows.append({"video": path.name, "duration_s": round(duration, 1), "summary": summary,
                     "alerts": session.alerts})
        print(f"  {path.name} : {duration:.1f} s · {summary['n_persons']} personne(s) · "
              f"{len(session.alerts)} alerte(s)")

    total_s = sum(r["duration_s"] for r in rows)
    n_alerts = sum(len(r["alerts"]) for r in rows)
    per_hour = n_alerts / total_s * 3600 if total_s else 0.0
    report = {"date": datetime.now().isoformat(timespec="seconds"), "zone": args.zone, "videos": rows,
              "total_duration_s": round(total_s, 1), "alerts": n_alerts, "alerts_per_hour": round(per_hour, 1)}
    out.mkdir(parents=True, exist_ok=True)
    (out / "rapport.json").write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")

    # Page de vérification : une carte par alerte, avec son image justificative
    cards = []
    for r in rows:
        for a in r["alerts"]:
            img = Path(a["evidence_path"])
            rel = img.relative_to(out) if img.is_relative_to(out) else img
            cards.append(
                f"<figure><img src='{html.escape(rel.as_posix())}' loading='lazy'>"
                f"<figcaption><b>{html.escape(r['video'])}</b> · {a['video_time_s']:.1f} s · Person {a['track_id']} · "
                f"{html.escape(PPE_LABELS[a['ppe']])} absent · confiance {a['confidence']:.2f}<br>"
                "Fausse alerte ? ☐ oui ☐ non</figcaption></figure>")
    table = "".join(f"<tr><td>{html.escape(r['video'])}</td><td>{r['duration_s']}</td>"
                    f"<td>{r['summary']['n_persons']}</td><td>{len(r['alerts'])}</td></tr>" for r in rows)
    page = f"""<!DOCTYPE html><html lang="fr"><meta charset="utf-8"><title>Fausses alertes</title>
<style>body{{font-family:system-ui;margin:24px}} table{{border-collapse:collapse}} td,th{{border:1px solid #ccc;padding:4px 8px}}
figure{{display:inline-block;width:420px;margin:8px;vertical-align:top}} img{{width:100%}}</style>
<h1>Fausses alertes : vidéos de personnes équipées (zone {html.escape(args.zone)})</h1>
<p>{len(rows)} vidéo(s), {total_s:.0f} s au total · <b>{n_alerts} alerte(s)</b>, soit {per_hour:.0f} par heure
si elles sont toutes fausses. Vérifier chaque image ci-dessous.</p>
<table><tr><th>Vidéo</th><th>Durée (s)</th><th>Personnes</th><th>Alertes</th></tr>{table}</table>
{''.join(cards) or '<p>Aucune alerte.</p>'}</html>"""
    (out / "rapport.html").write_text(page, encoding="utf-8")

    print(f"\nTotal : {total_s:.0f} s de vidéo · {n_alerts} alerte(s) · {per_hour:.0f} par heure si toutes fausses")
    print(f"À vérifier : {out / 'rapport.html'}")


if __name__ == "__main__":
    main()
