"""Audit d'un dataset au format YOLO (images/ + labels/ par split).

Compte, par split : images, images sans annotation, boîtes par classe,
fichiers de labels orphelins ou invalides, et doublons exacts (MD5) entre splits.

Usage :
    python training/audit_dataset.py data/raw/construction-ppe --yaml chemin/data.yaml
"""

from __future__ import annotations

import argparse
import hashlib
import json
from collections import Counter, defaultdict
from pathlib import Path

import yaml

IMG_EXT = {".jpg", ".jpeg", ".png", ".bmp", ".webp"}


def md5(path: Path) -> str:
    return hashlib.md5(path.read_bytes()).hexdigest()


def find_splits(root: Path) -> dict[str, tuple[Path, Path]]:
    """Gère les deux structures : images/<split> + labels/<split>, ou <split>/images + <split>/labels."""
    splits = {}
    for s in ("train", "val", "valid", "test"):
        for img, lab in ((root / "images" / s, root / "labels" / s), (root / s / "images", root / s / "labels")):
            if img.is_dir():
                splits[s] = (img, lab)
    return splits


def audit(root: Path, names: dict[int, str]) -> dict:
    report = {"splits": {}, "duplicates_across_splits": 0}
    hash_to_splits: dict[str, set[str]] = defaultdict(set)

    for split, (img_dir, lab_dir) in find_splits(root).items():
        images = [p for p in img_dir.rglob("*") if p.suffix.lower() in IMG_EXT]
        boxes, imgs_with = Counter(), Counter()
        empty = missing = bad_lines = 0
        persons_per_img = []
        for img in images:
            hash_to_splits[md5(img)].add(split)
            lab = lab_dir / img.relative_to(img_dir).with_suffix(".txt")
            if not lab.exists():
                missing += 1
                continue
            lines = [l.split() for l in lab.read_text().splitlines() if l.strip()]
            if not lines:
                empty += 1
            present = set()
            for parts in lines:
                if len(parts) != 5:
                    bad_lines += 1
                    continue
                c = int(float(parts[0]))
                boxes[names.get(c, f"id{c}")] += 1
                present.add(names.get(c, f"id{c}"))
            for n in present:
                imgs_with[n] += 1
        report["splits"][split] = {
            "images": len(images),
            "labels_missing": missing,
            "labels_empty": empty,
            "malformed_lines": bad_lines,
            "boxes_per_class": dict(boxes.most_common()),
            "images_containing_class": dict(imgs_with.most_common()),
        }

    report["duplicates_across_splits"] = sum(1 for s in hash_to_splits.values() if len(s) > 1)
    return report


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("root", type=Path)
    ap.add_argument("--yaml", type=Path, required=True)
    ap.add_argument("--out", type=Path)
    args = ap.parse_args()

    names = yaml.safe_load(args.yaml.read_text())["names"]
    if isinstance(names, list):
        names = dict(enumerate(names))
    report = audit(args.root, names)
    text = json.dumps(report, indent=2, ensure_ascii=False)
    print(text)
    if args.out:
        args.out.write_text(text)


if __name__ == "__main__":
    main()
