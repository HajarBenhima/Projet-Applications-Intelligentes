"""Association EPI/personne par règles géométriques.

Un EPI est rattaché à une personne si sa boîte se trouve dans la région du
corps attendue : casque sur la tête, gilet sur le torse. Une simple proximité
ne suffit pas, et un EPI qui pourrait appartenir à plusieurs personnes est
marqué « ambigu » : la conformité le traitera comme incertain (CDC §4).

On estime aussi si chaque région est visible : un EPI non détecté sur une
région masquée ou hors champ ne compte pas comme absent.
Les valeurs des seuils sont justifiées dans `docs/vision.md`.
"""

from __future__ import annotations

from dataclasses import dataclass, field

Box = list[float]  # [x1, y1, x2, y2] en pixels

PPE_REGION = {"helmet": "head", "vest": "torso"}

# Régions attendues, en fraction de la hauteur de la personne (0 = haut de la boîte).
# La tête commence au-dessus de la boîte : un casque dépasse souvent du haut.
REGIONS = {"head": (-0.15, 0.30), "torso": (0.15, 0.75)}
REGION_X_MARGIN = 0.10    # élargissement horizontal de chaque côté (bras, casque large)
MIN_CONTAINMENT = 0.5     # part minimale de la boîte EPI à l'intérieur de la région
AMBIGUITY_MARGIN = 0.15   # deux personnes à moins de 0,15 d'écart → ambigu
# Hauteur minimale d'une personne, en pixels de l'image VUE PAR LE MODÈLE (redimensionnée
# à 640 px) : sur une vue aérienne 2048 px, des ouvriers équipés de 85 à 180 px (27 à 56 px
# pour le modèle) étaient déclarés non conformes car leurs EPI n'étaient pas détectés.
MIN_PERSON_HEIGHT = 64
# Boîte à moins de 6 px du bord haut, en pixels VUS PAR LE MODÈLE → tête coupée. Une marge
# en pixels de l'image ne tenait pas : têtes hors champ mesurées à 2-20 px du bord (1080p, 4K),
# soit 0,5-3,2 px pour le modèle ; 6 laisse une marge pour le tremblement des boîtes.
EDGE_MARGIN = 6
OCCLUSION_RATIO = 0.4     # part de la personne recouverte par une autre personne


def area(b: Box) -> float:
    return max(0.0, b[2] - b[0]) * max(0.0, b[3] - b[1])


def intersection(a: Box, b: Box) -> float:
    return area([max(a[0], b[0]), max(a[1], b[1]), min(a[2], b[2]), min(a[3], b[3])])


def region_box(person: Box, region: str) -> Box:
    x1, y1, x2, y2 = person
    w, h = x2 - x1, y2 - y1
    top, bottom = REGIONS[region]
    return [x1 - REGION_X_MARGIN * w, y1 + top * h, x2 + REGION_X_MARGIN * w, y1 + bottom * h]


def center_inside(b: Box, region: Box) -> bool:
    cx, cy = (b[0] + b[2]) / 2, (b[1] + b[3]) / 2
    return region[0] <= cx <= region[2] and region[1] <= cy <= region[3]


def containment(b: Box, region: Box) -> float:
    a = area(b)
    return intersection(b, region) / a if a > 0 else 0.0


def region_visibility(person: Box, scale: float = 1.0) -> dict[str, bool]:
    """Heuristique simple, vérifiée sur images réelles et à la webcam (docs/vision.md § 3).

    `scale` = taille d'entrée du modèle / plus grand côté de l'image (1 si l'image
    n'est pas réduite) : la taille utile est celle que voit le modèle.
    """
    w, h = person[2] - person[0], person[3] - person[1]
    if h * scale < MIN_PERSON_HEIGHT:
        return {"head": False, "torso": False}
    head = person[1] * scale > EDGE_MARGIN
    # Tête coupée : on ne juge le torse que si la silhouette reste nettement verticale.
    torso = head or h >= 1.5 * w
    return {"head": head, "torso": torso}


@dataclass
class PPEMatch:
    ppe: str
    conf: float
    bbox: Box


@dataclass
class PersonPPE:
    person: dict                                        # détection C1 avec track_id
    visible: dict[str, bool]
    occluded: bool = False
    too_small: bool = False                             # trop petite pour juger ses EPI
    matches: dict[str, PPEMatch] = field(default_factory=dict)  # meilleur EPI par type
    ambiguous: set[str] = field(default_factory=set)            # types avec un EPI ambigu


def is_occluded(person: Box, others: list[Box]) -> bool:
    a = area(person)
    return a > 0 and any(intersection(person, o) / a >= OCCLUSION_RATIO for o in others)


def model_scale(image_shape: tuple[int, ...], imgsz: int) -> float:
    """Facteur de réduction appliqué par YOLO (letterbox) : l'image n'est jamais agrandie au-delà de 1."""
    return min(1.0, imgsz / max(image_shape[:2]))


def associate(persons: list[dict], ppe_detections: list[dict], scale: float = 1.0) -> list[PersonPPE]:
    """Rattache chaque EPI détecté (format C1) à au plus une personne."""
    results = []
    for i, p in enumerate(persons):
        others = [q["bbox"] for j, q in enumerate(persons) if j != i]
        too_small = (p["bbox"][3] - p["bbox"][1]) * scale < MIN_PERSON_HEIGHT
        results.append(PersonPPE(p, region_visibility(p["bbox"], scale), is_occluded(p["bbox"], others), too_small))

    for det in ppe_detections:
        region = PPE_REGION.get(det["class"])
        if region is None:
            continue
        candidates = []
        for i, r in enumerate(results):
            rb = region_box(r.person["bbox"], region)
            score = containment(det["bbox"], rb)
            if center_inside(det["bbox"], rb) and score >= MIN_CONTAINMENT:
                candidates.append((score, i))
        if not candidates:
            continue
        candidates.sort(reverse=True)
        best_score, best_i = candidates[0]
        rivals = [i for s, i in candidates[1:] if best_score - s <= AMBIGUITY_MARGIN]
        if rivals:
            for i in (best_i, *rivals):
                results[i].ambiguous.add(det["class"])
            continue
        current = results[best_i].matches.get(det["class"])
        if current is None or det["conf"] > current.conf:
            results[best_i].matches[det["class"]] = PPEMatch(det["class"], det["conf"], det["bbox"])
    return results
