"""Harmonise Construction-PPE vers les 3 classes du MVP et crée le split train/val/test.

Classes gardées (ordre du contrat C1) : 0 person · 1 helmet · 2 vest.
Toutes les autres classes (gants, bottes, lunettes, chariot, et les classes
« no_* ») sont retirées des labels : l'absence d'EPI est déduite par
l'association EPI/personne, pas par le détecteur.

Split :
- `test` = le `val` officiel (200 images), jamais utilisé pour l'entraînement
  ni le réglage, pour rester comparable avec la documentation Ultralytics ;
- `train`/`val` = le `train` officiel découpé 85/15 avec une graine fixe.
Le dataset ne fournit pas d'identifiant de séquence : le split est donc fait
par image, et les doublons exacts (MD5) sont retirés avant le découpage.

Usage :
    python training/prepare_dataset.py data/raw/construction-ppe data/processed/safety-ppe [--copy]
"""

from __future__ import annotations

import argparse
import hashlib
import json
import random
import shutil
from collections import Counter
from pathlib import Path

SOURCE_TO_TARGET = {"Person": 0, "helmet": 1, "vest": 2}
TARGET_NAMES = {0: "person", 1: "helmet", 2: "vest"}
SOURCE_NAMES = {
    0: "helmet", 1: "gloves", 2: "vest", 3: "boots", 4: "goggles", 5: "Person",
    6: "no_helmet", 7: "no_goggle", 8: "no_gloves", 9: "no_boots", 10: "forklift", 11: "no_vest",
}
VAL_FRACTION = 0.15
SEED = 42


def remap_label(text: str) -> tuple[str, Counter]:
    kept, counts = [], Counter()
    for line in text.splitlines():
        parts = line.split()
        if len(parts) != 5:
            continue
        target = SOURCE_TO_TARGET.get(SOURCE_NAMES.get(int(float(parts[0]))))
        if target is None:
            continue
        kept.append(" ".join([str(target), *parts[1:]]))
        counts[TARGET_NAMES[target]] += 1
    return "\n".join(kept) + ("\n" if kept else ""), counts


def place(src: Path, dst: Path, copy: bool) -> None:
    dst.parent.mkdir(parents=True, exist_ok=True)
    if dst.exists() or dst.is_symlink():
        dst.unlink()
    if copy:
        shutil.copy2(src, dst)
    else:
        dst.symlink_to(src.resolve())


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("src", type=Path)
    ap.add_argument("dst", type=Path)
    ap.add_argument("--copy", action="store_true", help="copier les images (Colab) au lieu de liens symboliques")
    args = ap.parse_args()

    train_imgs = sorted((args.src / "images" / "train").glob("*.jpg"))
    test_imgs = sorted((args.src / "images" / "val").glob("*.jpg"))

    # doublons exacts : on garde la première occurrence ; une image du train identique à une image de test est retirée
    seen, dropped = {}, 0
    for img in test_imgs:
        seen[hashlib.md5(img.read_bytes()).hexdigest()] = img
    unique_train = []
    for img in train_imgs:
        h = hashlib.md5(img.read_bytes()).hexdigest()
        if h in seen:
            dropped += 1
            continue
        seen[h] = img
        unique_train.append(img)

    rng = random.Random(SEED)
    shuffled = unique_train[:]
    rng.shuffle(shuffled)
    n_val = round(len(shuffled) * VAL_FRACTION)
    splits = {"train": sorted(shuffled[n_val:]), "val": sorted(shuffled[:n_val]), "test": test_imgs}

    summary = {"seed": SEED, "val_fraction": VAL_FRACTION, "duplicates_dropped": dropped, "splits": {}}
    for split, imgs in splits.items():
        counts, empty = Counter(), 0
        for img in imgs:
            src_split = "val" if split == "test" else "train"
            label_src = args.src / "labels" / src_split / f"{img.stem}.txt"
            text, c = remap_label(label_src.read_text() if label_src.exists() else "")
            counts.update(c)
            empty += not c
            place(img, args.dst / "images" / split / img.name, args.copy)
            out = args.dst / "labels" / split / f"{img.stem}.txt"
            out.parent.mkdir(parents=True, exist_ok=True)
            out.write_text(text)
        summary["splits"][split] = {"images": len(imgs), "images_without_target_boxes": empty, "boxes": dict(counts)}

    (args.dst / "data.yaml").write_text(
        f"path: {args.dst.resolve()}\ntrain: images/train\nval: images/val\ntest: images/test\n\nnames:\n"
        + "".join(f"  {i}: {n}\n" for i, n in TARGET_NAMES.items())
    )
    (args.dst / "split_summary.json").write_text(json.dumps(summary, indent=2))
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
