"""Vérification visuelle de l'association et de la conformité sur un dossier d'images.

Chaque image est analysée une seule fois (personnes + EPI), puis la conformité est
calculée pour chaque zone de `config/zones_dev.yaml`. Le résultat est écrit dans
`runs/check_images/` (ignoré par Git) :
- une image annotée par image et par zone ;
- `report.html` : toutes les images côte à côte avec l'état et la raison de chaque personne.

Usage (depuis le dossier Projet/) :
    python tools/check_images.py data/raw/construction-ppe/images/val
    python tools/check_images.py data/raw/construction-ppe/images/val --limit 40 --seed 3
"""

from __future__ import annotations

import argparse
import html
import random
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import cv2  # noqa: E402

from src.vision.compliance import ZONES_FILE, check_frame, load_zones  # noqa: E402
from src.vision.detector import IMAGE_EXT  # noqa: E402
from src.vision.draw import STATE_TEXT, draw_persons, draw_ppe  # noqa: E402
from src.vision.pipeline import FrameAnalyzer  # noqa: E402

STATE_CSS = {"compliant": "#2e9e3e", "non_compliant": "#d32f2f", "uncertain": "#ef8f00"}


def list_images(folder: Path, limit: int, seed: int | None) -> list[Path]:
    images = sorted(p for p in folder.iterdir() if p.suffix.lower() in IMAGE_EXT)
    if seed is not None:
        random.Random(seed).shuffle(images)
    return images[:limit] if limit else images


def person_rows(persons: list[dict]) -> str:
    if not persons:
        return "<li><em>aucune personne détectée</em></li>"
    return "".join(
        f'<li><b style="color:{STATE_CSS[p["state"]]}">Person {p["track_id"]} - {STATE_TEXT[p["state"]]}</b>'
        f" : {html.escape(p['reason'])}</li>"
        for p in persons
    )


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("folder", type=Path, help="dossier d'images")
    ap.add_argument("--out", type=Path, default=Path("runs/check_images"))
    ap.add_argument("--limit", type=int, default=20, help="nombre d'images (0 = toutes)")
    ap.add_argument("--seed", type=int, help="tirage aléatoire reproductible des images")
    ap.add_argument("--zones-file", type=Path, default=ZONES_FILE)
    args = ap.parse_args()

    zones = list(load_zones(args.zones_file).values())
    images = list_images(args.folder, args.limit, args.seed)
    if not images:
        sys.exit(f"Aucune image dans {args.folder}")
    args.out.mkdir(parents=True, exist_ok=True)

    analyzer = FrameAnalyzer(zones[0], image_mode=True)
    counts = {z.zone_id: Counter() for z in zones}
    cards = []

    for n, path in enumerate(images, start=1):
        image = cv2.imread(str(path))
        if image is None:
            print(f"illisible : {path.name}")
            continue
        analysis = analyzer.analyze(image)
        cells = []
        for zone in zones:
            persons = check_frame(analysis.person_detections, analysis.ppe, zone, analysis.scale)
            counts[zone.zone_id].update(p["state"] for p in persons)
            shown = draw_ppe(draw_persons(image, persons), analysis.ppe, zone.conf_threshold)
            out_name = f"{path.stem}_{zone.zone_id}.jpg"
            cv2.imwrite(str(args.out / out_name), shown)
            cells.append(
                f'<div class="cell"><h3>Zone {zone.zone_id} ({", ".join(zone.required_ppe)})</h3>'
                f'<a href="{out_name}"><img src="{out_name}"></a><ul>{person_rows(persons)}</ul></div>'
            )
        cards.append(f'<section><h2>{n}. {html.escape(path.name)}</h2><div class="row">{"".join(cells)}</div></section>')
        print(f"[{n}/{len(images)}] {path.name}")

    summary = "".join(
        f"<li><b>{z}</b> : " + ", ".join(f"{STATE_TEXT[s]} {c}" for s, c in sorted(cnt.items())) + "</li>"
        for z, cnt in counts.items()
    )
    report = args.out / "report.html"
    report.write_text(
        "<!DOCTYPE html><html lang='fr'><head><meta charset='utf-8'><title>Vérification de la conformité</title>"
        "<style>body{font-family:sans-serif;margin:24px;background:#fafafa}section{background:#fff;padding:12px 16px;"
        "margin-bottom:16px;border:1px solid #ddd;border-radius:6px}.row{display:flex;gap:16px;flex-wrap:wrap}"
        ".cell{flex:1;min-width:320px}.cell img{width:100%;border:1px solid #ccc}h2{font-size:16px}h3{font-size:14px}"
        "li{font-size:13px;margin:2px 0}</style></head><body>"
        f"<h1>Vérification de la conformité : {len(images)} image(s) de {html.escape(str(args.folder))}</h1>"
        f"<ul>{summary}</ul>{''.join(cards)}</body></html>",
        encoding="utf-8",
    )
    for z, cnt in counts.items():
        print(f"Zone {z} : {dict(cnt)}")
    print(f"Rapport : {report.resolve()}")


if __name__ == "__main__":
    main()
