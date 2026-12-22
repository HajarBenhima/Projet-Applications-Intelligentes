"""Vérifie un fichier d'annotations du jeu de test (voir `docs/annotation_protocol.md`).

Usage :
    python evaluation/check_annotations.py evaluation/test_set/annotations_hajar.csv [--media data/test_set/hajar]
"""

from __future__ import annotations

import argparse
import csv
import re
import sys
from collections import Counter
from pathlib import Path

import yaml

COLUMNS = ["situation_id", "file", "source_type", "t_start_s", "t_end_s", "t_ref_s",
           "x1", "y1", "x2", "y2", "helmet", "vest", "consent", "notes"]
PPE = ("helmet", "vest")
PPE_VALUES = {"worn", "absent", "not_visible"}
ID_PATTERN = re.compile(r"^(hajar|manal|firdaous|sh17)_\d{3}_p\d+$")
# Sources publiques (protocole §9) : pas d'accord individuel, la licence du dataset s'applique.
PUBLIC_SOURCES = ("sh17",)
TO_CHECK = "à vérifier"
FILE_EXT = {"image": {".jpg", ".jpeg", ".png"}, "video": {".mp4"}}
ZONES_FILE = Path("config/zones_dev.yaml")


def reference_state(row: dict, required_ppe: list[str]) -> str:
    """État de référence d'une situation dans une zone (même règle que le module de conformité)."""
    values = [row[p] for p in required_ppe]
    if "absent" in values:
        return "non_compliant"
    if "not_visible" in values:
        return "uncertain"
    return "compliant"


def _num(v: str) -> float | None:
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def row_errors(row: dict, media: Path | None = None) -> list[str]:
    errs = []
    if not ID_PATTERN.match(row["situation_id"]):
        errs.append("situation_id doit être <membre>_<numéro sur 3 chiffres>_p<n>")
    st = row["source_type"]
    if st not in FILE_EXT:
        errs.append("source_type doit être image ou video")
    elif Path(row["file"]).suffix.lower() not in FILE_EXT[st]:
        errs.append(f"extension de fichier inattendue pour {st}")
    if media is not None and not (media / row["file"]).exists():
        errs.append(f"fichier introuvable : {media / row['file']}")

    box = [_num(row[k]) for k in ("x1", "y1", "x2", "y2")]
    if None in box:
        errs.append("x1, y1, x2, y2 doivent être des nombres")
    elif not (0 <= box[0] < box[2] and 0 <= box[1] < box[3]):
        errs.append("boîte invalide : il faut 0 ≤ x1 < x2 et 0 ≤ y1 < y2")

    times = [row["t_start_s"], row["t_end_s"], row["t_ref_s"]]
    if st == "image" and any(t.strip() for t in times):
        errs.append("t_start_s, t_end_s et t_ref_s doivent rester vides pour une image")
    if st == "video":
        t0, t1, tr = (_num(t) for t in times)
        if None in (t0, t1, tr):
            errs.append("t_start_s, t_end_s et t_ref_s sont obligatoires pour une vidéo")
        elif not (0 <= t0 <= tr <= t1 and t0 < t1):
            errs.append("il faut 0 ≤ t_start_s ≤ t_ref_s ≤ t_end_s")

    for p in PPE:
        if row[p] not in PPE_VALUES:
            errs.append(f"{p} doit être worn, absent ou not_visible")
    public = row["situation_id"].startswith(PUBLIC_SOURCES)
    if public and row["consent"] != "public":
        errs.append("consent doit être public pour une image d'un dataset public")
    if not public and row["consent"] != "yes":
        errs.append("consent doit être yes (accord écrit obtenu)")
    if TO_CHECK in row["notes"]:
        errs.append("pré-annotation pas encore vérifiée (retirer « à vérifier » des notes après relecture)")
    return errs


def check_file(path: Path, media: Path | None = None, zones: dict | None = None) -> tuple[list[str], dict]:
    """Retourne (erreurs, statistiques)."""
    with path.open(newline="", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        if reader.fieldnames != COLUMNS:
            return [f"colonnes attendues : {','.join(COLUMNS)}"], {}
        rows = list(reader)

    errors, seen = [], set()
    for line, row in enumerate(rows, start=2):
        if row["situation_id"] in seen:
            errors.append(f"ligne {line} : situation_id en double ({row['situation_id']})")
        seen.add(row["situation_id"])
        errors += [f"ligne {line} : {e}" for e in row_errors(row, media)]

    stats = {"situations": len(rows), "videos": sum(r["source_type"] == "video" for r in rows)}
    if not errors and zones:
        for zone_id, required in zones.items():
            stats[zone_id] = dict(Counter(reference_state(r, required) for r in rows))
    return errors, stats


def load_required_ppe(path: Path = ZONES_FILE) -> dict[str, list[str]]:
    if not path.exists():
        return {"chantier": ["helmet", "vest"], "entrepot": ["vest"]}
    return {z["zone_id"]: z["required_ppe"] for z in yaml.safe_load(path.read_text())["zones"]}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("csv", type=Path)
    ap.add_argument("--media", type=Path, help="dossier des images et vidéos (vérifie que les fichiers existent)")
    args = ap.parse_args()

    errors, stats = check_file(args.csv, args.media, load_required_ppe())
    for e in errors:
        print("❌", e)
    if errors:
        sys.exit(1)
    print(f"✅ {stats.pop('situations')} situations ({stats.pop('videos')} en vidéo)")
    for zone_id, counts in stats.items():
        print(f"   zone {zone_id} : {counts}")


if __name__ == "__main__":
    main()
