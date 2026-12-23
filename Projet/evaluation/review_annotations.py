"""Outil de relecture des annotations pré-remplies (voir `docs/annotation_protocol.md` §4 et §9).

Ouvre chaque image avec la boîte de la personne, demande l'état du casque puis du gilet
au clavier, et enregistre la ligne aussitôt (rien n'est perdu si on quitte en cours).

Touches (dans la fenêtre de l'image) :
    w  porté (worn)          a  absent           n  non visible (not_visible)
    Entrée  garder la valeur proposée
    x  boîte douteuse : casque et gilet → not_visible, note « boîte douteuse »
    b  revenir à la situation précédente      q  quitter (tout est déjà enregistré)

Par défaut, seules les lignes encore « à vérifier » sont proposées.

Usage :
    python evaluation/review_annotations.py evaluation/test_set/annotations_sh17.csv --reviewer hajar
    python evaluation/review_annotations.py … --from sh17_001 --to sh17_024     # une plage
    python evaluation/review_annotations.py … --all                             # relire aussi les lignes déjà vérifiées
"""

from __future__ import annotations

import argparse
import csv
import os
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from evaluation.check_annotations import COLUMNS, TO_CHECK  # noqa: E402

KEYS = {ord("w"): "worn", ord("a"): "absent", ord("n"): "not_visible"}
ENTER = (13, 10)
WINDOW = "Relecture Safety"
MAX_SIZE = (1400, 850)  # taille maximale de l'image affichée
FRENCH = {"worn": "porte", "absent": "absent", "not_visible": "non visible", "": "?"}
DOUBTFUL = "boîte douteuse"


def read_rows(path: Path) -> list[dict]:
    with path.open(newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def write_rows(path: Path, rows: list[dict]) -> None:
    """Écriture atomique : le CSV n'est jamais à moitié écrit."""
    fd, tmp = tempfile.mkstemp(dir=path.parent, suffix=".csv")
    with os.fdopen(fd, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=COLUMNS)
        writer.writeheader()
        writer.writerows(rows)
    os.replace(tmp, path)


def clean_notes(notes: str, reviewer: str | None, doubtful: bool = False) -> str:
    """Retire « à vérifier », ajoute éventuellement « boîte douteuse » et « relu : <nom> »."""
    parts = [p.strip() for p in notes.split(";") if p.strip()]
    parts = [p for p in parts if p != TO_CHECK and not p.startswith("relu :")]
    if doubtful and DOUBTFUL not in parts:
        parts.append(DOUBTFUL)
    if reviewer:
        parts.append(f"relu : {reviewer}")
    return " ; ".join(parts)


def apply_review(row: dict, helmet: str, vest: str, reviewer: str | None, doubtful: bool = False) -> dict:
    return {**row, "helmet": helmet, "vest": vest, "notes": clean_notes(row["notes"], reviewer, doubtful)}


def select(rows: list[dict], start: str | None, end: str | None, include_done: bool) -> list[int]:
    ids = [r["situation_id"] for r in rows]
    lo = ids.index(start) if start else 0
    hi = ids.index(end) if end else len(rows) - 1
    return [i for i in range(lo, hi + 1) if include_done or TO_CHECK in rows[i]["notes"]]


def find_image(media: Path, row: dict) -> Path:
    member = row["file"].split("_", 1)[0]
    for candidate in (media / row["file"], media / member / row["file"]):
        if candidate.exists():
            return candidate
    raise FileNotFoundError(f"Image introuvable : {row['file']} sous {media}")


def render(image, row: dict, step: str, helmet: str, vest: str, position: str):
    """Image réduite, boîte de la personne, valeurs en cours et rappel des touches."""
    import cv2

    h, w = image.shape[:2]
    scale = min(MAX_SIZE[0] / w, MAX_SIZE[1] / h, 1.0)
    view = cv2.resize(image, (int(w * scale), int(h * scale)))
    x1, y1, x2, y2 = (int(float(row[k]) * scale) for k in ("x1", "y1", "x2", "y2"))
    cv2.rectangle(view, (x1, y1), (x2, y2), (0, 0, 255), 3)
    banner = 92
    canvas = cv2.copyMakeBorder(view, banner, 0, 0, 0, cv2.BORDER_CONSTANT, value=(25, 25, 25))
    font = cv2.FONT_HERSHEY_SIMPLEX
    cv2.putText(canvas, f"{row['situation_id']}  ({position})   casque: {FRENCH[helmet]}   gilet: {FRENCH[vest]}",
                (12, 30), font, 0.7, (255, 255, 255), 2, cv2.LINE_AA)
    question = "CASQUE sur la tete ?" if step == "helmet" else "GILET haute visibilite (bandes) ?"
    current = FRENCH[helmet if step == "helmet" else vest]
    keep = f"Entree=garder ({current})" if current != "?" else "(choisir w, a ou n)"
    cv2.putText(canvas, f"{question}   w=porte  a=absent  n=non visible  {keep}",
                (12, 60), font, 0.65, (0, 255, 255), 2, cv2.LINE_AA)
    cv2.putText(canvas, "x=boite douteuse   b=retour   q=quitter (deja enregistre)",
                (12, 84), font, 0.55, (180, 180, 180), 1, cv2.LINE_AA)
    return canvas


def ask(image, row: dict, step: str, helmet: str, vest: str, position: str) -> str:
    """Renvoie la valeur choisie, ou une commande : 'doubtful', 'back', 'quit'."""
    import cv2

    cv2.imshow(WINDOW, render(image, row, step, helmet, vest, position))
    while True:
        key = cv2.waitKey(0) & 0xFF
        if key in KEYS:
            return KEYS[key]
        if key in ENTER:
            current = helmet if step == "helmet" else vest
            if current:  # contrôle croisé à l'aveugle : pas de valeur à garder
                return current
        if key == ord("x"):
            return "doubtful"
        if key == ord("b"):
            return "back"
        if key in (ord("q"), 27):
            return "quit"


def review(path: Path, media: Path, reviewer: str | None, todo: list[int]) -> int:
    import cv2

    rows = read_rows(path)
    cv2.namedWindow(WINDOW, cv2.WINDOW_AUTOSIZE)
    done, k = 0, 0
    while 0 <= k < len(todo):
        i = todo[k]
        row = rows[i]
        image = cv2.imread(str(find_image(media, row)))
        position = f"{k + 1}/{len(todo)}"
        helmet = ask(image, row, "helmet", row["helmet"], row["vest"], position)
        if helmet == "quit":
            break
        if helmet == "back":
            k = max(0, k - 1)
            continue
        if helmet == "doubtful":
            rows[i] = apply_review(row, "not_visible", "not_visible", reviewer, doubtful=True)
        else:
            vest = ask(image, row, "vest", helmet, row["vest"], position)
            if vest == "quit":
                break
            if vest == "back":
                continue  # on redemande le casque de la même situation
            if vest == "doubtful":
                rows[i] = apply_review(row, "not_visible", "not_visible", reviewer, doubtful=True)
            else:
                rows[i] = apply_review(row, helmet, vest, reviewer)
        write_rows(path, rows)
        done += 1
        k += 1
    cv2.destroyAllWindows()
    cv2.waitKey(1)
    return done


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("csv", type=Path)
    ap.add_argument("--media", type=Path, default=Path("data/test_set"),
                    help="dossier des images (défaut : data/test_set, sous-dossier par source)")
    ap.add_argument("--reviewer", help="ton prénom, noté dans les notes (contrôle croisé §7)")
    ap.add_argument("--from", dest="start", help="première situation, ex. sh17_001_p1 ou sh17_001")
    ap.add_argument("--to", dest="end", help="dernière situation")
    ap.add_argument("--all", action="store_true", help="proposer aussi les lignes déjà vérifiées")
    args = ap.parse_args()

    rows = read_rows(args.csv)
    ids = [r["situation_id"] for r in rows]

    def resolve(s: str | None) -> str | None:
        if s is None or s in ids:
            return s
        matches = [i for i in ids if i.startswith(s)]
        if not matches:
            sys.exit(f"Situation inconnue : {s}")
        return matches[0]

    todo = select(rows, resolve(args.start), resolve(args.end), args.all)
    if not todo:
        print("✅ Rien à relire dans cette plage.")
        return
    print(f"{len(todo)} situation(s) à relire. Les touches s'utilisent dans la fenêtre de l'image.")
    done = review(args.csv, args.media, args.reviewer, todo)
    left = sum(TO_CHECK in r["notes"] for r in read_rows(args.csv))
    print(f"✅ {done} situation(s) enregistrée(s) · encore à vérifier dans le fichier : {left}")
    if not left:
        print(f"Vérification finale : python evaluation/check_annotations.py {args.csv}")


if __name__ == "__main__":
    main()
