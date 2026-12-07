"""Analyse d'une frame : personnes (+ suivi), EPI, association, conformité, alertes.

- Image fixe : règle des images fixes (alerte si la non-conformité est clairement visible).
- Vidéo et webcam : analyse temporelle (alerte si la non-conformité persiste).
"""

from __future__ import annotations

import time
from dataclasses import dataclass, field

import numpy as np

from src.vision.association import model_scale
from src.vision.compliance import Zone, check_frame
from src.vision.detector import IMG_SIZE, PersonDetector, load_model
from src.vision.ppe import PPEDetector
from src.vision.temporal import TemporalAnalyzer, still_image_alerts
from src.vision.tracker import PersonTracker


@dataclass
class FrameAnalysis:
    persons: list[dict]  # résultats par personne (champs C2)
    ppe: list[dict]      # détections EPI brutes (C1), pour l'affichage
    timings_ms: dict[str, float] = field(default_factory=dict)  # durée de chaque étape
    person_detections: list[dict] = field(default_factory=list)  # personnes brutes (C1 + track_id)
    scale: float = 1.0   # réduction appliquée par le modèle (pour rejouer la conformité)
    alerts: list[dict] = field(default_factory=list)  # nouvelles alertes candidates de cette frame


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
        self.temporal = TemporalAnalyzer(zone)
        self._t0 = time.monotonic()

    def analyze(self, image: np.ndarray, time_s: float | None = None, frame_idx: int = 0) -> FrameAnalysis:
        """`time_s` : position dans la vidéo ; par défaut, temps écoulé depuis le début de la session."""
        if time_s is None:
            time_s = time.monotonic() - self._t0
        t0 = time.perf_counter()
        if self.image_mode:
            persons = self.person_source.detect(image)
        else:
            persons = self.person_source.update(image, time_s)
        t1 = time.perf_counter()
        ppe = self.ppe_detector.detect(image)
        t2 = time.perf_counter()
        scale = model_scale(image.shape, self.imgsz) if image is not None else 1.0
        results = check_frame(persons, ppe, self.zone, scale)
        if self.image_mode:
            results, alerts = still_image_alerts(results, self.zone, frame_idx)
        else:
            alerts = self.temporal.update(results, time_s, frame_idx)
        t3 = time.perf_counter()
        timings = {"persons": (t1 - t0) * 1000, "ppe": (t2 - t1) * 1000, "rules": (t3 - t2) * 1000}
        return FrameAnalysis(results, ppe, timings, persons, scale, alerts)

    def warmup(self, shape: tuple[int, int, int] = (480, 640, 3)) -> None:
        """Premier passage à vide : OpenVINO prépare les modèles au premier appel (≈ 6 s).

        À appeler avant d'ouvrir la webcam ou au démarrage du serveur, pour que la
        première vraie analyse (et le chronomètre des alertes) ne subisse pas ce délai.
        On passe par le même chemin que l'analyse réelle (`track` en vidéo) : sinon Ultralytics
        recharge le modèle au premier vrai appel. Une image noire ne crée aucune piste, et
        l'historique est remis à zéro ensuite.
        """
        dummy = np.zeros(shape, dtype=np.uint8)
        if self.image_mode:
            self.person_source.detect(dummy)
        else:
            self.person_source.update(dummy, 0.0)
        self.ppe_detector.detect(dummy)
        self.reset()

    def reset(self) -> None:
        """Nouvelle session : on oublie les pistes et l'historique des alertes."""
        if hasattr(self.person_source, "reset"):
            self.person_source.reset()
        self.temporal.reset()
        self._t0 = time.monotonic()
