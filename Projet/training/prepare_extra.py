"""Ajoute un second dataset au jeu d'entraînement (run v1) : RF100 construction-safety.

Pourquoi : sur le jeu de test SH17, le modèle v0 prend les vêtements de couleur vive
pour des gilets (`docs/compliance_eval.md`). Construction-PPE ne contient presque que
de vrais gilets fluo. RF100 construction-safety (1 206 images, CC BY 4.0) contient des
personnes annotées `no-vest` en chemise, tee-shirt ou veste de couleur : en gardant
la personne et en retirant la boîte `no-vest`, ces vêtements deviennent des exemples
négatifs pour la classe `vest`.

Règles :
- classes gardées : person → 0, helmet → 1, vest → 2 ; `no-helmet` et `no-vest` sont
  retirées, comme dans `prepare_dataset.py` ;
- RF100 `train` + `test` → notre `train`, RF100 `valid` → notre `val` ;
- notre `test` (Construction-PPE) n'est pas touché : v1 reste comparable à v0 ;
- toute image proche d'une image de notre test ou du jeu SH17 (`--exclude`) est
  écartée (empreinte dHash, distance ≤ 6 bits) pour éviter une fuite ; les deux
  doublons SH17 connus (`KNOWN_TEST_DUPLICATES`) sont toujours écartés.

Usage :
    python training/prepare_extra.py data/raw/rf100-construction-safety data/processed/safety-ppe \
        [--exclude data/test_set/sh17] [--copy]
"""

from __future__ import annotations

import argparse
import json
from collections import Counter
from pathlib import Path

from PIL import Image

SOURCE_NAMES = {0: "helmet", 1: "no-helmet", 2: "no-vest", 3: "person", 4: "vest"}
SOURCE_TO_TARGET = {"person": 0, "helmet": 1, "vest": 2}
TARGET_NAMES = {0: "person", 1: "helmet", 2: "vest"}
SPLITS = {"train": "train", "test": "train", "valid": "val"}
PREFIX = "rf100-"
MAX_DISTANCE = 6
# Images RF100 qui sont la même photo Pexels qu'une situation du jeu de test SH17
# (trouvées le 24 déc. par dHash puis CLIP, vérifiées à l'œil). Écartées même sans
# `--exclude`, car les images SH17 ne sont pas disponibles sur Colab.
KNOWN_TEST_DUPLICATES = {"ppe_0288": "sh17_007", "ppe_0366": "sh17_050"}
IMAGE_SUFFIXES = {".jpg", ".jpeg", ".png"}


def remap_label(text: str) -> tuple[str, Counter]:
    kept, counts = [], Counter()
    for line in text.splitlines():
        parts = line.split()
        if len(parts) != 5:
            continue
        target = SOURCE_TO_TARGET.get(SOURCE_NAMES.get(int(float(parts[0]))))
        if target is None:
            counts["retirées"] += 1
            continue
        kept.append(" ".join([str(target), *parts[1:]]))
        counts[TARGET_NAMES[target]] += 1
    return "\n".join(kept) + ("\n" if kept else ""), counts


def dhash(path: Path) -> int:
    """Empreinte de 64 bits, insensible au redimensionnement (RF100 est étiré en 640×640)."""
    img = Image.open(path).convert("L").resize((9, 8))
    px = img.tobytes()
    bits = 0
    for row in range(8):
        for col in range(8):
            bits = (bits << 1) | (px[row * 9 + col] > px[row * 9 + col + 1])
    return bits


def is_near(h: int, references: list[int]) -> bool:
    return any(bin(h ^ r).count("1") <= MAX_DISTANCE for r in references)


def images_in(folder: Path) -> list[Path]:
    return sorted(p for p in folder.rglob("*") if p.suffix.lower() in IMAGE_SUFFIXES)


def place(src: Path, dst: Path, copy: bool) -> None:
    dst.parent.mkdir(parents=True, exist_ok=True)
    if dst.exists() or dst.is_symlink():
        dst.unlink()
    if copy:
        dst.write_bytes(src.read_bytes())
    else:
        dst.symlink_to(src.resolve())


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("src", type=Path, help="dossier RF100 (train/valid/test, chacun avec images/ et labels/)")
    ap.add_argument("dst", type=Path, help="dataset déjà préparé par prepare_dataset.py")
    ap.add_argument("--exclude", type=Path, action="append", default=[],
                    help="dossier d'images à ne jamais retrouver dans l'entraînement (répétable)")
    ap.add_argument("--copy", action="store_true", help="copier les images (Colab) au lieu de liens symboliques")
    args = ap.parse_args()

    if not (args.dst / "images" / "test").is_dir():
        raise SystemExit(f"{args.dst} : lancer d'abord training/prepare_dataset.py")

    references = [dhash(p) for p in images_in(args.dst / "images" / "test")]
    for folder in args.exclude:
        references += [dhash(p) for p in images_in(folder)]

    summary = {"source": "RF100 construction-safety (CC BY 4.0)", "added": Counter(), "boxes": Counter(),
               "near_duplicates_dropped": 0, "missing_label": 0}
    for src_split, dst_split in SPLITS.items():
        for img in images_in(args.src / src_split / "images"):
            label = args.src / src_split / "labels" / f"{img.stem}.txt"
            if not label.exists():
                summary["missing_label"] += 1
                continue
            if img.stem.split("_jpg")[0] in KNOWN_TEST_DUPLICATES or is_near(dhash(img), references):
                summary["near_duplicates_dropped"] += 1
                continue
            text, counts = remap_label(label.read_text())
            name = PREFIX + img.stem
            place(img, args.dst / "images" / dst_split / f"{name}{img.suffix.lower()}", args.copy)
            (args.dst / "labels" / dst_split).mkdir(parents=True, exist_ok=True)
            (args.dst / "labels" / dst_split / f"{name}.txt").write_text(text)
            summary["added"][dst_split] += 1
            summary["boxes"].update(counts)

    (args.dst / "extra_summary.json").write_text(json.dumps(summary, indent=2, ensure_ascii=False))
    print(json.dumps(summary, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
