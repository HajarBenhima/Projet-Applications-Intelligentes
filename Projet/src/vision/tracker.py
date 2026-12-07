"""Suivi des personnes avec ByteTrack (Ultralytics).

ByteTrack attribue un identifiant temporaire à chaque personne, valable
seulement pendant la session : aucune réidentification, aucune identité.

Deux corrections par-dessus ByteTrack :
1. Renumérotation : les identifiants bruts sautent des numéros (pistes candidates
   jamais confirmées) ; on affiche « Person 1 », « Person 2 »… dans l'ordre d'apparition.
2. Recollage de pistes : ByteTrack ne retrouve une personne perdue que si sa
   nouvelle boîte chevauche la position prédite. En passant le bord de l'image,
   la boîte change brutalement de forme et la même personne reçoit plusieurs
   identifiants (constaté sur webcam : 1 → 2 → 3 en 0,3 s, puis 4 au retour).
   Si un nouvel identifiant apparaît PRÈS de l'endroit où une personne a été perdue
   il y a MOINS de TRACK_MEMORY_S secondes, il reprend l'ancien numéro.
   Seules la position et la durée sont utilisées : aucune caractéristique
   d'apparence (pas de réidentification, conforme au CDC).
"""

from __future__ import annotations

import math
import time
from collections import deque

import numpy as np

from src.vision.detector import COCO_PERSON, IMG_SIZE, INFERENCE_CONF, load_model, result_to_c1

TRACKER_CFG = "bytetrack.yaml"
# Durée pendant laquelle une personne disparue (sortie du champ, masquée) garde son identifiant.
# ByteTrack compte en frames (30 par défaut) : à 20 img/s cela ne faisait que 1,5 s. On convertit
# donc cette durée en frames d'après la cadence réellement mesurée.
TRACK_MEMORY_S = 6.0
# Recollage : distance maximale entre les centres, en fraction du plus grand côté des deux boîtes.
STITCH_MAX_DISTANCE = 0.75


def person_label(track_id: int) -> str:
    return f"Person {track_id}"


def _center(b: list[float]) -> tuple[float, float]:
    return (b[0] + b[2]) / 2, (b[1] + b[3]) / 2


def _size(b: list[float]) -> float:
    return max(b[2] - b[0], b[3] - b[1])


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
        self._display_ids: dict[int, int] = {}                     # id ByteTrack → numéro affiché
        self._last_seen: dict[int, tuple[float, list[float]]] = {}  # numéro affiché → (instant, boîte)
        self._n_display = 0
        self._times: deque[float] = deque(maxlen=30)

    def update(self, image: np.ndarray, time_s: float | None = None) -> list[dict]:
        """Analyse une frame et renvoie les personnes suivies (format C1 + `track_id`).

        `time_s` : instant de la frame (position dans la vidéo, ou horloge pour la webcam).
        """
        time_s = time.monotonic() if time_s is None else time_s
        self._times.append(time_s)
        self._set_memory()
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
        self._assign_display_ids(persons, time_s)
        return persons

    def reset(self) -> None:
        """Oublie toutes les pistes (nouvelle vidéo ou nouvelle session webcam)."""
        predictor = getattr(self.model, "predictor", None)
        for t in getattr(predictor, "trackers", None) or []:
            t.reset()
        self._display_ids.clear()
        self._last_seen.clear()
        self._n_display = 0
        self._times.clear()

    @property
    def fps(self) -> float | None:
        """Cadence mesurée sur les dernières frames (None tant qu'elle est inconnue)."""
        if len(self._times) < 2:
            return None
        span = self._times[-1] - self._times[0]
        return (len(self._times) - 1) / span if span > 0 else None

    @property
    def n_tracks(self) -> int:
        """Nombre de personnes distinctes vues depuis le début (estimation)."""
        return self._n_display

    def _set_memory(self) -> None:
        """Ajuste la mémoire de ByteTrack (en frames) à TRACK_MEMORY_S secondes.

        L'attribut s'appelle `max_frames_lost` dans Ultralytics 8.4, `max_time_lost` avant.
        """
        fps = self.fps
        predictor = getattr(self.model, "predictor", None)
        if fps is None or predictor is None:
            return
        frames = max(1, round(TRACK_MEMORY_S * fps))
        for t in getattr(predictor, "trackers", None) or []:
            for attr in ("max_frames_lost", "max_time_lost"):
                if hasattr(t, attr):
                    setattr(t, attr, frames)

    def _assign_display_ids(self, persons: list[dict], time_s: float) -> None:
        # 1) identifiants ByteTrack déjà connus
        visible: set[int] = set()
        new = []
        for p in persons:
            display = self._display_ids.get(p["track_id"])
            if display is None:
                new.append(p)
            else:
                p["track_id"] = display
                visible.add(display)
        # 2) nouveaux identifiants : recollage à une piste perdue récemment et proche, sinon nouveau numéro
        for p in sorted(new, key=lambda q: -q["conf"]):
            raw = p["track_id"]
            display = self._stitch(p["bbox"], time_s, visible)
            if display is None:
                self._n_display += 1
                display = self._n_display
            self._display_ids[raw] = display
            p["track_id"] = display
            visible.add(display)
        for p in persons:
            self._last_seen[p["track_id"]] = (time_s, p["bbox"])
        # on oublie les pistes perdues depuis plus longtemps que la mémoire
        for d in [d for d, (t, _) in self._last_seen.items() if time_s - t > TRACK_MEMORY_S]:
            del self._last_seen[d]

    def _stitch(self, bbox: list[float], time_s: float, visible: set[int]) -> int | None:
        cx, cy = _center(bbox)
        best, best_dist = None, math.inf
        for display, (t, last_box) in self._last_seen.items():
            if display in visible or not 0 < time_s - t <= TRACK_MEMORY_S:
                continue
            lx, ly = _center(last_box)
            dist = math.hypot(cx - lx, cy - ly)
            if dist <= STITCH_MAX_DISTANCE * max(_size(bbox), _size(last_box)) and dist < best_dist:
                best, best_dist = display, dist
        return best
