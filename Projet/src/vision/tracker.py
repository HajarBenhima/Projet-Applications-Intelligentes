"""Suivi des personnes avec ByteTrack (Ultralytics).

ByteTrack attribue un identifiant temporaire à chaque personne, valable
seulement pendant la session : aucune réidentification, aucune identité.

Les identifiants bruts de ByteTrack peuvent sauter des numéros (pistes
candidates jamais confirmées). On les renumérote donc dans l'ordre
d'apparition pour afficher « Person 1 », « Person 2 »…
"""

from __future__ import annotations

import numpy as np

from src.vision.detector import COCO_PERSON, IMG_SIZE, INFERENCE_CONF, load_model, result_to_c1

# Paramètres par défaut d'Ultralytics (track_buffer = 30 frames analysées,
# soit environ 6 s à 5 images/s avant qu'une personne disparue soit oubliée).
TRACKER_CFG = "bytetrack.yaml"


def person_label(track_id: int) -> str:
    return f"Person {track_id}"


class PersonTracker:
    """Détection + ByteTrack, frame par frame. Une instance = une session."""

    def __init__(
        self,
        model=None,
        conf: float = INFERENCE_CONF,
        imgsz: int = IMG_SIZE,
        tracker: str = TRACKER_CFG,
    ) -> None:
        self.model = model if model is not None else load_model()
        self.conf = conf
        self.imgsz = imgsz
        self.tracker = tracker
        self._display_ids: dict[int, int] = {}

    def update(self, image: np.ndarray) -> list[dict]:
        """Analyse une frame et renvoie les personnes suivies (format C1 + `track_id`)."""
        result = self.model.track(
            image,
            persist=True,
            tracker=self.tracker,
            classes=[COCO_PERSON],
            conf=self.conf,
            imgsz=self.imgsz,
            verbose=False,
        )[0]
        # Les détections que ByteTrack n'a pas (encore) confirmées n'ont pas d'identifiant : on les ignore.
        persons = [p for p in result_to_c1(result) if "track_id" in p]
        for p in persons:
            p["track_id"] = self._display_id(p["track_id"])
        return persons

    def reset(self) -> None:
        """Oublie toutes les pistes (nouvelle vidéo ou nouvelle session webcam)."""
        predictor = getattr(self.model, "predictor", None)
        for t in getattr(predictor, "trackers", None) or []:
            t.reset()
        self._display_ids.clear()

    @property
    def n_tracks(self) -> int:
        """Nombre de personnes distinctes vues depuis le début (estimation)."""
        return len(self._display_ids)

    def _display_id(self, raw_id: int) -> int:
        return self._display_ids.setdefault(raw_id, len(self._display_ids) + 1)
