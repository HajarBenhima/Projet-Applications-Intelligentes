"""Prépare la part « dataset public » du jeu de test à partir de SH17 (voir `docs/annotation_protocol.md` §9).

SH17 (Ahmad et al., 2024) : 8 099 photos Pexels de travailleurs, 17 classes dont
`person`, `head`, `face`, `helmet` et `safety-vest`. Licence **CC BY-NC-SA 4.0**
(usage académique) ; images sous licence Pexels. Aucun de nos modèles n'a été entraîné
dessus : c'est un test indépendant, et d'un autre domaine (usines, ateliers).

Sources :
- annotations : export COCO du miroir Hugging Face `fathansanum/SH-17-Dataset`
  (images redimensionnées à 640×640 en étirant ; les boîtes sont donc ramenées
  en coordonnées relatives puis à la taille de l'image d'origine) ;
- images : originaux non déformés, téléchargés depuis Pexels grâce à la liste
  d'URL du dépôt officiel (`ahmadmughees/SH17dataset`, `data/list_of_all_urls.csv`).

Étapes :
1. pré-annotation de chaque personne assez grande à partir des boîtes SH17 :
   casque `worn` si un casque est sur la tête, `absent` si la tête ou le visage est visible
   sans casque, sinon `not_visible` ; gilet `worn` si un gilet est sur le torse, `absent`
   si la personne est vue en entier ou presque, sinon `not_visible` ;
2. recherche de **faux EPI** avec CLIP (zéro-shot) : casquette, bonnet ou capuche au lieu
   d'un casque ; veste ou t-shirt jaune/orange sans bandes au lieu d'un gilet ;
3. tirage équilibré par cas (seed fixe), téléchargement des originaux, puis écriture de
   `evaluation/test_set/annotations_sh17.csv` et `evaluation/test_set/sources_sh17.csv`,
   et d'images de relecture dans `data/test_set/sh17_review/`.

Toutes les lignes sont marquées « à vérifier » : une personne doit relire chaque image et
corriger les valeurs avant l'évaluation (`check_annotations.py` refuse les lignes non vérifiées).

Usage :
    python evaluation/prepare_sh17_test.py [--n 70] [--seed 42] [--no-clip]   # tirage (une seule fois)
    python evaluation/prepare_sh17_test.py --download                        # récupérer les images du tirage existant
"""

from __future__ import annotations

import argparse
import csv
import io
import json
import random
import sys
import time
import urllib.request
from collections import defaultdict
from dataclasses import dataclass, field
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from evaluation.check_annotations import COLUMNS  # noqa: E402

MIRROR = "fathansanum/SH-17-Dataset"
SPLITS = ("train", "valid", "test")
URL_LIST = "https://raw.githubusercontent.com/ahmadmughees/SH17dataset/master/data/list_of_all_urls.csv"
# Dans l'export du miroir, les catégories s'appellent "0" à "16" mais NE suivent PAS l'ordre
# de `sh17.yaml` du dépôt officiel. Correspondance établie le 22 déc. en regardant des
# exemples de chaque catégorie (ex. "2" = casques jaunes, "8" = gilets haute visibilité).
MIRROR_CLASSES = {
    "0": "person", "1": "ear", "2": "helmet", "3": "hands", "4": "head", "5": "medical-suit",
    "6": "shoes", "7": "safety-suit", "8": "safety-vest", "9": "ear-mufs", "10": "face",
    "11": "face-guard", "12": "face-mask", "13": "foot", "14": "tool", "15": "glasses", "16": "gloves",
}
# Contexte industriel : on ne garde que les images où quelqu'un porte un casque ou un gilet
# (SH17 contient aussi des bureaux et des laboratoires, hors sujet pour une zone chantier).
CONTEXT_CLASSES = {"helmet", "safety-vest"}
MIRROR_SIZE = 640
DOWNLOAD_WIDTH = 1600  # largeur demandée à Pexels (proportions conservées)
USER_AGENT = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15 (KHTML, like Gecko) Safari/605.1.15"

MIN_PERSON_HEIGHT = 0.30   # personne d'au moins 30 % de la hauteur de l'image
MIN_INSIDE = 0.6           # part d'une boîte EPI contenue dans la boîte de la personne
HEAD_ZONE = 0.35           # le haut de la personne où l'on cherche tête et casque
FULL_BODY_HEIGHT = 0.55    # au-delà, le torse est considéré comme visible

OUT_CSV = Path("evaluation/test_set/annotations_sh17.csv")
SOURCES_CSV = Path("evaluation/test_set/sources_sh17.csv")
MEDIA_DIR = Path("data/test_set/sh17")
REVIEW_DIR = Path("data/test_set/sh17_review")
TO_CHECK = "à vérifier"

# Nombre visé par cas (avant arrondi à --n). Les faux EPI sont `absent` (protocole §4).
QUOTAS = {
    "compliant": 0.24,            # casque + gilet
    "no_helmet": 0.17,            # sans casque, gilet porté
    "no_vest": 0.17,              # sans gilet, casque porté
    "neither": 0.14,              # ni casque ni gilet
    "fake_helmet": 0.07,          # casquette, bonnet, capuche
    "fake_vest": 0.07,            # vêtement jaune/orange qui n'est pas un gilet
    "uncertain": 0.14,            # tête ou torse non visible
}

HEAD_PROMPTS = {
    "helmet": "a photo of a person wearing a hard hat safety helmet",
    "cap": "a photo of a person wearing a baseball cap",
    "beanie": "a photo of a person wearing a knitted beanie",
    "hood": "a photo of a person wearing a hood",
    "bare": "a photo of a person with bare head and visible hair",
}
TORSO_PROMPTS = {
    "vest": "a photo of a high-visibility safety vest with reflective stripes",
    "yellow": "a photo of a plain yellow jacket or t-shirt without reflective stripes",
    "orange": "a photo of a plain orange shirt without reflective stripes",
    "other": "a photo of dark or neutral work clothes",
}
FAKE_MIN_PROB = 0.45


@dataclass
class Person:
    split: str
    image_name: str           # nom d'origine Pexels, ex. pexels-photo-5974351.jpeg
    mirror_file: str          # fichier du miroir
    box: list[float]          # [x1, y1, x2, y2] relatifs (0–1)
    helmet: str
    vest: str
    n_persons: int
    case: str = ""
    notes: list[str] = field(default_factory=list)


def xywh_to_rel(b: list[float]) -> list[float]:
    x, y, w, h = b
    return [x / MIRROR_SIZE, y / MIRROR_SIZE, (x + w) / MIRROR_SIZE, (y + h) / MIRROR_SIZE]


def inside(b: list[float], p: list[float]) -> float:
    """Part de la boîte `b` contenue dans `p` (coordonnées x1, y1, x2, y2)."""
    ix = max(0.0, min(b[2], p[2]) - max(b[0], p[0]))
    iy = max(0.0, min(b[3], p[3]) - max(b[1], p[1]))
    area = (b[2] - b[0]) * (b[3] - b[1])
    return ix * iy / area if area > 0 else 0.0


def in_zone(b: list[float], p: list[float], top: float, bottom: float) -> bool:
    """Centre de `b` dans la bande verticale [top, bottom] (fractions de la hauteur de `p`)."""
    cy = (b[1] + b[3]) / 2
    h = p[3] - p[1]
    return p[1] + top * h <= cy <= p[1] + bottom * h and p[0] <= (b[0] + b[2]) / 2 <= p[2]


def pre_annotate(person: list[float], objects: list[tuple[str, list[float]]]) -> tuple[str, str]:
    """Valeurs proposées pour le casque et le gilet d'une personne (à vérifier par un humain)."""
    def found(cls: str, top: float, bottom: float) -> bool:
        return any(n == cls and inside(b, person) >= MIN_INSIDE and in_zone(b, person, top, bottom)
                   for n, b in objects)

    if found("helmet", 0.0, HEAD_ZONE):
        helmet = "worn"
    elif found("head", 0.0, HEAD_ZONE) or found("face", 0.0, HEAD_ZONE):
        helmet = "absent"
    else:
        helmet = "not_visible"

    if found("safety-vest", 0.1, 0.8):
        vest = "worn"
    elif person[3] - person[1] >= FULL_BODY_HEIGHT and helmet != "not_visible":
        vest = "absent"
    else:
        vest = "not_visible"
    return helmet, vest


def case_of(helmet: str, vest: str) -> str:
    if "not_visible" in (helmet, vest):
        return "uncertain"
    return {("worn", "worn"): "compliant", ("absent", "worn"): "no_helmet",
            ("worn", "absent"): "no_vest", ("absent", "absent"): "neither"}[(helmet, vest)]


def load_persons() -> list[Person]:
    from huggingface_hub import hf_hub_download

    persons = []
    for split in SPLITS:
        coco = json.loads(Path(hf_hub_download(MIRROR, f"SH17-dataset-1/{split}/_annotations.coco.json",
                                               repo_type="dataset")).read_text())
        names = {c["id"]: MIRROR_CLASSES.get(c["name"]) for c in coco["categories"]}
        objects = defaultdict(list)
        for a in coco["annotations"]:
            if names.get(a["category_id"]):
                objects[a["image_id"]].append((names[a["category_id"]], xywh_to_rel(a["bbox"])))
        for im in coco["images"]:
            objs = objects[im["id"]]
            if not CONTEXT_CLASSES & {n for n, _ in objs}:
                continue
            boxes = [b for n, b in objs if n == "person"]
            for box in boxes:
                if box[3] - box[1] < MIN_PERSON_HEIGHT:
                    continue
                # Personnes qui se chevauchent fortement : association ambiguë, on les écarte.
                if any(o is not box and inside(o, box) > 0.4 for o in boxes):
                    continue
                helmet, vest = pre_annotate(box, objs)
                persons.append(Person(split, im["extra"]["name"], im["file_name"], box, helmet, vest, len(boxes),
                                      case_of(helmet, vest)))
    return persons


def load_urls() -> dict[str, str]:
    with urllib.request.urlopen(URL_LIST, timeout=60) as r:
        lines = r.read().decode().split()
    return {u.rsplit("/", 1)[-1]: u for u in lines}


def fetch(url: str, timeout: float = 60) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read()


def mirror_image(p: Person):
    from huggingface_hub import hf_hub_download
    from PIL import Image

    path = hf_hub_download(MIRROR, f"SH17-dataset-1/{p.split}/{p.mirror_file}", repo_type="dataset")
    return Image.open(path).convert("RGB")


def crop(image, box: list[float], top: float, bottom: float):
    w, h = image.size
    x1, y1, x2, y2 = box[0] * w, box[1] * h, box[2] * w, box[3] * h
    ph = y2 - y1
    return image.crop((int(x1), int(y1 + top * ph), int(x2), int(y1 + bottom * ph)))


def find_fake_ppe(persons: list[Person], per_kind: int, rng: random.Random) -> None:
    """Marque avec CLIP des candidats « faux EPI » parmi les personnes sans casque / sans gilet."""
    import torch
    from transformers import CLIPModel, CLIPProcessor

    model = CLIPModel.from_pretrained("openai/clip-vit-base-patch32").eval()
    proc = CLIPProcessor.from_pretrained("openai/clip-vit-base-patch32")

    def scores(images, prompts: dict[str, str]) -> list[dict[str, float]]:
        with torch.no_grad():
            inputs = proc(text=list(prompts.values()), images=images, return_tensors="pt", padding=True)
            probs = model(**inputs).logits_per_image.softmax(dim=1)
        return [dict(zip(prompts, row.tolist())) for row in probs]

    for kind, wanted, region, prompts, labels in (
        ("fake_helmet", lambda p: p.helmet == "absent", (0.0, 0.22), HEAD_PROMPTS, ("cap", "beanie", "hood")),
        ("fake_vest", lambda p: p.vest == "absent", (0.2, 0.6), TORSO_PROMPTS, ("yellow", "orange")),
    ):
        pool = [p for p in persons if wanted(p) and not p.case.startswith("fake")]
        rng.shuffle(pool)
        found = 0
        for p in pool[: per_kind * 15]:
            s = scores([crop(mirror_image(p), p.box, *region)], prompts)[0]
            label = max(labels, key=lambda k: s[k])
            if s[label] >= FAKE_MIN_PROB:
                p.case = kind
                p.notes.append(f"faux EPI possible ({label}, CLIP {s[label]:.2f})")
                found += 1
                if found >= per_kind:
                    break
        print(f"{kind} : {found} candidat(s) trouvé(s)")


def sample(persons: list[Person], n: int, rng: random.Random) -> list[Person]:
    by_case = defaultdict(list)
    for p in persons:
        by_case[p.case].append(p)
    chosen, used_images = [], set()
    for case, share in QUOTAS.items():
        pool = by_case.get(case, [])
        rng.shuffle(pool)
        # Une seule personne par image, pour varier les scènes.
        k = max(1, round(share * n))
        taken = 0
        for p in pool:
            if p.image_name in used_images:
                continue
            chosen.append(p)
            used_images.add(p.image_name)
            taken += 1
            if taken >= k:
                break
        print(f"{case:12} : {taken}/{k} (disponibles : {len(pool)})")
    return chosen


def draw_review(image, p: Person, sid: str):
    from PIL import ImageDraw

    img = image.copy()
    w, h = img.size
    d = ImageDraw.Draw(img)
    box = [p.box[0] * w, p.box[1] * h, p.box[2] * w, p.box[3] * h]
    d.rectangle(box, outline=(255, 0, 0), width=max(3, w // 300))
    text = f"{sid}  casque: {p.helmet}  gilet: {p.vest}" + (f"  [{p.notes[0]}]" if p.notes else "")
    d.rectangle([0, 0, w, max(28, h // 25)], fill=(0, 0, 0))
    d.text((10, 6), text, fill=(255, 255, 0))
    return img


def download_existing() -> None:
    """Retélécharge les images du tirage déjà fait (`sources_sh17.csv`) et refait les images de
    relecture avec les valeurs actuelles du CSV : pour partager le jeu de test sans le mettre dans Git."""
    from PIL import Image, ImageDraw

    with SOURCES_CSV.open(newline="", encoding="utf-8") as f:
        sources = {r["file"]: r for r in csv.DictReader(f)}
    with OUT_CSV.open(newline="", encoding="utf-8") as f:
        rows = {r["file"]: r for r in csv.DictReader(f)}
    MEDIA_DIR.mkdir(parents=True, exist_ok=True)
    REVIEW_DIR.mkdir(parents=True, exist_ok=True)
    for i, (file, src) in enumerate(sources.items(), start=1):
        path = MEDIA_DIR / file
        if not path.exists():
            path.write_bytes(fetch(f"{src['url']}?auto=compress&w={DOWNLOAD_WIDTH}"))
            time.sleep(0.3)
        row = rows[file]
        image = Image.open(path).convert("RGB")
        d = ImageDraw.Draw(image)
        box = [float(row[k]) for k in ("x1", "y1", "x2", "y2")]
        d.rectangle(box, outline=(255, 0, 0), width=max(3, image.width // 300))
        d.rectangle([0, 0, image.width, max(28, image.height // 25)], fill=(0, 0, 0))
        d.text((10, 6), f"{row['situation_id']}  casque: {row['helmet']}  gilet: {row['vest']}", fill=(255, 255, 0))
        image.save(REVIEW_DIR / file, quality=85)
        print(f"\r{i}/{len(sources)}", end="")
    print(f"\n✅ images dans {MEDIA_DIR} · relecture dans {REVIEW_DIR}")


def main() -> None:
    from PIL import Image

    ap = argparse.ArgumentParser()
    ap.add_argument("--n", type=int, default=70, help="nombre de situations visé")
    ap.add_argument("--seed", type=int, default=42)
    ap.add_argument("--no-clip", action="store_true", help="sans recherche de faux EPI")
    ap.add_argument("--download", action="store_true", help="récupérer les images d'un tirage existant")
    args = ap.parse_args()
    if args.download:
        download_existing()
        return
    rng = random.Random(args.seed)

    if OUT_CSV.exists():
        sys.exit(f"{OUT_CSV} existe déjà : le jeu de test ne doit pas être retiré au hasard une seconde fois.")

    persons = load_persons()
    print(f"{len(persons)} personnes exploitables dans SH17")
    if not args.no_clip:
        per_kind = max(1, round(QUOTAS["fake_helmet"] * args.n))
        find_fake_ppe(persons, per_kind, rng)
    chosen = sample(persons, args.n, rng)
    urls = load_urls()

    MEDIA_DIR.mkdir(parents=True, exist_ok=True)
    REVIEW_DIR.mkdir(parents=True, exist_ok=True)
    rows, sources = [], []
    for i, p in enumerate(chosen, start=1):
        url = urls.get(p.image_name)
        if url is None:
            print(f"  URL introuvable pour {p.image_name}, ignorée")
            continue
        try:
            data = fetch(f"{url}?auto=compress&w={DOWNLOAD_WIDTH}")
        except OSError as e:
            print(f"  téléchargement impossible ({p.image_name}) : {e}")
            continue
        image = Image.open(io.BytesIO(data)).convert("RGB")
        n = len(rows) + 1
        file, sid = f"sh17_{n:03d}.jpg", f"sh17_{n:03d}_p1"
        image.save(MEDIA_DIR / file, quality=92)
        draw_review(image, p, sid).save(REVIEW_DIR / file, quality=85)
        w, h = image.size
        notes = [TO_CHECK, f"cas proposé : {p.case}", *p.notes]
        if p.n_persons > 1:
            notes.append(f"{p.n_persons} personnes sur l'image, seule celle encadrée est annotée")
        rows.append({
            "situation_id": sid, "file": file, "source_type": "image",
            "t_start_s": "", "t_end_s": "", "t_ref_s": "",
            "x1": f"{p.box[0] * w:.0f}", "y1": f"{p.box[1] * h:.0f}",
            "x2": f"{p.box[2] * w:.0f}", "y2": f"{p.box[3] * h:.0f}",
            "helmet": p.helmet, "vest": p.vest, "consent": "public", "notes": " ; ".join(notes),
        })
        sources.append({"file": file, "sh17_image": p.image_name, "url": url,
                        "license": "SH17 : CC BY-NC-SA 4.0 · image : licence Pexels"})
        print(f"[{i}/{len(chosen)}] {file} ← {p.image_name} ({p.case})")
        time.sleep(0.3)  # rester poli avec le serveur d'images

    OUT_CSV.parent.mkdir(parents=True, exist_ok=True)
    with OUT_CSV.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=COLUMNS)
        writer.writeheader()
        writer.writerows(rows)
    with SOURCES_CSV.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=["file", "sh17_image", "url", "license"])
        writer.writeheader()
        writer.writerows(sources)
    print(f"✅ {len(rows)} situations → {OUT_CSV} · images dans {MEDIA_DIR} · relecture dans {REVIEW_DIR}")


if __name__ == "__main__":
    main()
