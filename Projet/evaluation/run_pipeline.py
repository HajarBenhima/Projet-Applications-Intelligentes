"""Lance le pipeline vision sur les fichiers du jeu de test et enregistre ses sorties C2.

Deux approches, comparées ensuite par `evaluation/eval_compliance.py` :

| Approche | Modèle EPI | Décision en vidéo |
|---|---|---|
| `baseline` | SafetyVision YOLOv8s pré-entraîné, sans fine-tuning (CDC §6) | image par image : état le plus fréquent de la personne, sans analyse temporelle ni alerte |
| `improved` | `models/ppe_best.pt` (C1 final) | analyse temporelle de Manal : alerte si la non-conformité persiste |

Le reste est identique pour les deux (personnes YOLO11n COCO + ByteTrack, association
et règles de conformité de `src/vision`) : l'écart mesuré vient donc du modèle EPI et
de l'analyse temporelle. Le pipeline n'est pas modifié, seulement appelé.

Les images justificatives des alertes sont écrites dans un dossier temporaire supprimé
à la fin : rien n'est ajouté à `data/evidence/`.

Usage :
    python evaluation/run_pipeline.py evaluation/test_set/annotations_*.csv \\
        --media data/test_set --approach improved --zone chantier
"""

from __future__ import annotations

import argparse
import csv
import json
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

APPROACHES = ("baseline", "improved")
FINETUNED_WEIGHTS = Path("models/ppe_best.pt")
# Champs C2 utiles à l'évaluation (on ne garde pas les horodatages ni les identifiants de session).
RESULT_KEYS = ("frame_idx", "video_time_s", "track_id", "bbox", "person_conf", "state",
               "ppe_missing", "ppe_uncertain")
ALERT_KEYS = ("track_id", "ppe", "confidence", "frame_idx", "video_time_s")


def media_path(media_root: Path, file: str) -> Path:
    """`hajar_007.mp4` → `<media_root>/hajar/hajar_007.mp4` (ou directement sous `media_root`)."""
    member = file.split("_", 1)[0]
    nested = media_root / member / file
    return nested if nested.exists() else media_root / file


def annotated_files(annotation_paths: list[Path]) -> dict[str, str]:
    """{fichier: source_type} pour toutes les situations annotées, sans doublon."""
    files: dict[str, str] = {}
    for path in annotation_paths:
        with path.open(newline="", encoding="utf-8") as f:
            for row in csv.DictReader(f):
                files[row["file"]] = row["source_type"]
    return files


def keep(d: dict, keys: tuple[str, ...]) -> dict:
    return {k: d[k] for k in keys if k in d}


def build_analyzers(approach: str, zone, weights: Path = FINETUNED_WEIGHTS):
    """Crée une fois les modèles, puis renvoie une fonction `analyzer(image_mode)`."""
    from src.vision.detector import PersonDetector, load_model
    from src.vision.pipeline import FrameAnalyzer
    from src.vision.ppe import PPEDetector, load_ppe_model
    from src.vision.tracker import PersonTracker

    if approach == "improved":
        if not weights.exists():
            sys.exit(f"Modèle introuvable : {weights}")
        ppe = PPEDetector(load_ppe_model(weights))
    else:
        from huggingface_hub import hf_hub_download

        from src.vision.ppe import BASELINE_FILE, BASELINE_REPO

        ppe = PPEDetector(load_ppe_model(hf_hub_download(BASELINE_REPO, BASELINE_FILE)))
    detector, tracker = PersonDetector(load_model()), PersonTracker(load_model())

    def analyzer(image_mode: bool):
        a = FrameAnalyzer(zone, image_mode=image_mode, person_source=detector if image_mode else tracker,
                          ppe_detector=ppe)
        a.reset()  # nouvelle vidéo : on repart sans pistes ni historique
        return a

    return analyzer


def run_file(path: Path, source_type: str, approach: str, zone, analyzer, evidence_dir: Path) -> dict:
    from src.vision.detector import TARGET_FPS, iter_frames
    from src.vision.session import VisionSession

    session = VisionSession(zone, source_type, analyzer=analyzer(source_type == "image"),
                            evidence_dir=evidence_dir)
    for frame in iter_frames(str(path), TARGET_FPS):
        session.process(frame.image, frame.time_s if source_type == "video" else None, frame.idx)
    session.finish()
    alerts = session.alerts
    if approach == "baseline" and source_type == "video":
        alerts = []  # décision image par image : pas d'analyse temporelle
    return {
        "source_type": source_type,
        "results": [keep(r, RESULT_KEYS) for r in session.results],
        "alerts": [keep(a, ALERT_KEYS) for a in alerts],
    }


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("annotations", type=Path, nargs="+")
    ap.add_argument("--media", type=Path, default=Path("data/test_set"))
    ap.add_argument("--approach", choices=APPROACHES, required=True)
    ap.add_argument("--zone", default="chantier")
    ap.add_argument("--weights", type=Path, default=FINETUNED_WEIGHTS,
                    help="poids de l'approche améliorée (défaut : C1 final)")
    ap.add_argument("--out", type=Path, help="défaut : evaluation/results/predictions_<approche>_<zone>.json")
    args = ap.parse_args()

    from src.vision.compliance import load_zones

    zones = load_zones()
    if args.zone not in zones:
        sys.exit(f"Zone inconnue : {args.zone} ({', '.join(zones)})")
    zone = zones[args.zone]

    files = annotated_files(args.annotations)
    missing = [f for f in files if not media_path(args.media, f).exists()]
    if missing:
        sys.exit(f"{len(missing)} fichier(s) introuvable(s) sous {args.media}, ex. {missing[0]}")

    analyzer = build_analyzers(args.approach, zone, args.weights)
    out_files = {}
    t0 = time.time()
    with tempfile.TemporaryDirectory() as evidence_dir:
        for i, (file, source_type) in enumerate(sorted(files.items()), start=1):
            out_files[file] = run_file(media_path(args.media, file), source_type, args.approach, zone,
                                       analyzer, Path(evidence_dir))
            n_alerts = len(out_files[file]["alerts"])
            print(f"[{i}/{len(files)}] {file} : {len(out_files[file]['results'])} résultats, {n_alerts} alerte(s)")

    out = args.out or Path(f"evaluation/results/predictions_{args.approach}_{args.zone}.json")
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps({"approach": args.approach, "zone_id": args.zone, "files": out_files},
                              ensure_ascii=False))
    print(f"✅ {len(files)} fichiers en {time.time() - t0:.0f} s → {out}")


if __name__ == "__main__":
    main()
