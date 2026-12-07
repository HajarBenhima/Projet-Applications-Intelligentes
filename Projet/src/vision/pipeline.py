"""Analyse d'une frame : personnes (+ suivi), EPI, association, conformité.

L'analyse temporelle et les alertes s'ajouteront par-dessus (S2).
"""

from __future__ import annotations

import time
from dataclasses import dataclass, field

import numpy as np

from src.vision.association import model_scale
from src.vision.compliance import Zone, check_frame
from src.vision.detector import IMG_SIZE, PersonDetector, load_model
from src.vision.ppe import PPEDetector
from src.vision.tracker import PersonTracker


@dataclass
class FrameAnalysis:
    persons: list[dict]  # résultats par personne (champs C2)
    ppe: list[dict]      # détections EPI brutes (C1), pour l'affichage
    timings_ms: dict[str, float] = field(default_factory=dict)  # durée de chaque étape
    person_detections: list[dict] = field(default_factory=list)  # personnes brutes (C1 + track_id)
    scale: float = 1.0  # réduction appliquée par le modèle (pour rejouer la conformité)


class FrameAnalyzer:
    """Une instance par session (une image, une vidéo ou une session webcam)."""

    def __init__(
        self,
        zone: Zone,
        image_mode: bool = False,
        person_source=None,
        ppe_detector=None,
        imgsz: int = IMG_SIZE,
    ) -> None:
        self.zone = zone
        self.image_mode = image_mode
        self.imgsz = imgsz
        if person_source is None:
            model = load_model(imgsz=imgsz)
            person_source = PersonDetector(model, imgsz=imgsz) if image_mode else PersonTracker(model, imgsz=imgsz)
        self.person_source = person_source
        self.ppe_detector = ppe_detector if ppe_detector is not None else PPEDetector(imgsz=imgsz)

    def analyze(self, image: np.ndarray) -> FrameAnalysis:
        t0 = time.perf_counter()
        if self.image_mode:
            persons = self.person_source.detect(image)
        else:
            persons = self.person_source.update(image)
        t1 = time.perf_counter()
        ppe = self.ppe_detector.detect(image)
        t2 = time.perf_counter()
        scale = model_scale(image.shape, self.imgsz) if image is not None else 1.0
        results = check_frame(persons, ppe, self.zone, scale)
        t3 = time.perf_counter()
        timings = {"persons": (t1 - t0) * 1000, "ppe": (t2 - t1) * 1000, "rules": (t3 - t2) * 1000}
        return FrameAnalysis(results, ppe, timings, persons, scale)

    def reset(self) -> None:
        if hasattr(self.person_source, "reset"):
            self.person_source.reset()
