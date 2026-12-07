"""Session d'analyse : une image, une vidéo ou une session webcam, au format C2.

    session = VisionSession(zone, "video")
    for frame in iter_frames("chantier.mp4"):
        out = session.process(frame.image, frame.time_s, frame.idx)
        # out.results : résultats par personne (C2) · out.alerts : nouvelles alertes (C2)
    summary = session.finish()  # résumé de session (C2)

C'est le point d'entrée des endpoints d'analyse et du WebSocket.
"""

from __future__ import annotations

import uuid
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

from src.vision.alerts import EVIDENCE_DIR, build_alert, utc_now
from src.vision.compliance import Zone
from src.vision.pipeline import FrameAnalysis, FrameAnalyzer

SOURCE_TYPES = ("image", "video", "webcam")
RESULTS_PER_SECOND = 5.0  # C2 : résultats conservés environ 5 fois par seconde


@dataclass
class ProcessedFrame:
    analysis: FrameAnalysis           # sortie brute du pipeline (boîtes EPI, temps de calcul…)
    results: list[dict]               # résultats par personne, format C2
    alerts: list[dict]                # nouvelles alertes de cette frame, format C2
    stored: bool = False              # résultats gardés dans l'historique de la session


@dataclass
class VisionSession:
    zone: Zone
    source_type: str
    analyzer: FrameAnalyzer | None = None
    evidence_dir: Path = EVIDENCE_DIR
    session_id: str = field(default_factory=lambda: str(uuid.uuid4()))

    def __post_init__(self) -> None:
        if self.source_type not in SOURCE_TYPES:
            raise ValueError(f"source_type inconnu : {self.source_type}")
        if self.analyzer is None:
            self.analyzer = FrameAnalyzer(self.zone, image_mode=self.source_type == "image")
        self.started_at = utc_now()
        self.ended_at: str | None = None
        self.n_frames = 0
        self.results: list[dict] = []
        self.alerts: list[dict] = []
        self._states: dict[int, Counter] = defaultdict(Counter)
        self._alerted_tracks: set[int] = set()
        self._last_stored_s = -float("inf")

    def process(self, image: np.ndarray, time_s: float | None = None, frame_idx: int = 0) -> ProcessedFrame:
        analysis = self.analyzer.analyze(image, time_s, frame_idx)
        self.n_frames += 1
        now = utc_now()
        video_time_s = 0.0 if time_s is None else round(time_s, 2)
        results = [
            {"session_id": self.session_id, "frame_idx": frame_idx, "timestamp": now,
             "video_time_s": video_time_s, **p}
            for p in analysis.persons
        ]
        for r in results:
            self._states[r["track_id"]][r["state"]] += 1

        alerts = [build_alert(c, image, self.session_id, self.zone, self.evidence_dir) for c in analysis.alerts]
        self.alerts.extend(alerts)
        self._alerted_tracks.update(a["track_id"] for a in alerts)

        # Tolérance de 1 ms : à 5 img/s pile, l'écart vaut parfois 0.19999… à cause des arrondis
        stored = (self.source_type == "image" or time_s is None
                  or time_s - self._last_stored_s >= 1 / RESULTS_PER_SECOND - 1e-3)
        if stored:
            self.results.extend(results)
            self._last_stored_s = time_s if time_s is not None else self._last_stored_s
        return ProcessedFrame(analysis, results, alerts, stored)

    def finish(self) -> dict:
        self.ended_at = self.ended_at or utc_now()
        return self.summary()

    def final_states(self) -> dict[int, str]:
        """État retenu par personne (C2) : non conforme si elle a déclenché une alerte,
        sinon l'état le plus fréquent sur ses frames."""
        return {
            tid: "non_compliant" if tid in self._alerted_tracks else counts.most_common(1)[0][0]
            for tid, counts in self._states.items()
        }

    def summary(self) -> dict:
        states = Counter(self.final_states().values())
        return {
            "session_id": self.session_id,
            "source_type": self.source_type,
            "zone_id": self.zone.zone_id,
            "started_at": self.started_at,
            "ended_at": self.ended_at,
            "n_frames": self.n_frames,
            "n_persons": len(self._states),  # estimation : un changement d'identifiant peut le gonfler
            "n_compliant": states["compliant"],
            "n_non_compliant": states["non_compliant"],
            "n_uncertain": states["uncertain"],
            "n_alerts": len(self.alerts),
        }
