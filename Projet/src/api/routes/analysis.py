"""Endpoints d'analyse d'image et de vidéo (contrat C2).

À inclure dans l'application principale :

    from src.api.routes.analysis import get_service, router as analysis_router
    app.include_router(analysis_router)
    # au démarrage (lifespan) : get_service().warmup()  — charge les modèles une seule fois
    # à l'arrêt : get_service().close()

- Image : analyse immédiate, réponse `{summary, results, alerts}`.
- Vidéo : réponse `202` tout de suite, analyse en tâche de fond ; on suit l'avancement
  avec `GET /api/analysis/{session_id}`.

Zones (C3) : la zone est lue dans PostgreSQL (`src.business.zones.get_zone`) au début de
**chaque** analyse : une modification de l'administrateur compte dès l'analyse suivante,
sans redémarrer le serveur. Une zone inconnue ou inactive est refusée (404, ou erreur
`unknown_zone` pour la webcam). Les tests et `tools/analysis_app.py` passent des zones
fixes (`AnalysisService(zones)`, par exemple celles de `config/zones_dev.yaml`) et
fonctionnent sans base.

Les modèles sont chargés une seule fois et partagés par toutes les requêtes. Les vidéos
sont analysées **une à la fois** (file d'attente) : le suivi des personnes garde un état
interne qui ne peut servir qu'à une vidéo à la fois. Les sessions sont gardées en mémoire
(les plus anciennes terminées sont oubliées au-delà de `MAX_SESSIONS`) ; l'enregistrement
durable en base relève du module métier (C6).
"""

from __future__ import annotations

import logging
import shutil
import tempfile
import threading
from collections import OrderedDict
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

import cv2
import numpy as np
from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile, status

from src.vision.alerts import EVIDENCE_DIR
from src.vision.compliance import Zone
from src.vision.detector import TARGET_FPS, iter_frames, open_capture
from src.vision.pipeline import FrameAnalyzer
from src.vision.session import VisionSession

log = logging.getLogger(__name__)

IMAGE_TYPES = {".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".png": "image/png"}
VIDEO_TYPES = {".mp4": "video/mp4"}
MAX_SESSIONS = 100  # sessions gardées en mémoire (les plus anciennes terminées sont oubliées)

# Zone utilisée seulement pour le premier passage à vide des modèles (aucune analyse réelle)
WARMUP_ZONE = Zone("warmup", "Préchauffage", ("helmet", "vest"), 0.40, 2.0, 60.0)

router = APIRouter(prefix="/api/analysis", tags=["analysis"])


# --- Zones (C3) -------------------------------------------------------------------


class UnknownZone(KeyError):
    """Zone inconnue, ou inactive : refusée pour une nouvelle analyse (C3)."""

    def __str__(self) -> str:  # KeyError affiche sinon le message entre guillemets
        return self.args[0]


def zone_from_database(zone_id: str) -> Zone:
    """Zone active lue dans PostgreSQL. Base indisponible : l'erreur SQLAlchemy remonte."""
    from src.business.zones import ZoneNotFound, get_zone  # import ici : la vision reste utilisable sans base

    try:
        return Zone.from_dict(get_zone(zone_id, active_only=True))
    except ZoneNotFound as exc:
        raise UnknownZone(str(exc)) from exc


# --- Modèles partagés ----------------------------------------------------------


@dataclass
class Components:
    """Détecteurs partagés : personnes en image fixe, suivi en vidéo, suivi webcam, EPI."""

    person_detector: object
    person_tracker: object
    ppe_detector: object
    live_tracker: object | None = None  # webcam (C4) ; par défaut le suivi des vidéos


def build_components() -> Components:
    from src.vision.detector import PersonDetector, load_model
    from src.vision.ppe import PPEDetector
    from src.vision.tracker import PersonTracker

    # Une instance du modèle personnes par usage : le suivi garde un état interne
    # qui ne doit pas être mélangé entre images fixes, vidéos et webcam.
    return Components(PersonDetector(load_model()), PersonTracker(load_model()), PPEDetector(),
                      PersonTracker(load_model()))


# --- Sessions ------------------------------------------------------------------


@dataclass
class AnalysisJob:
    session: VisionSession
    status: str = "processing"  # processing, done ou failed
    progress: float = 0.0
    error: str | None = None
    _lock: threading.Lock = field(default_factory=threading.Lock, repr=False)

    def to_dict(self) -> dict:
        with self._lock:
            out = {
                "session_id": self.session.session_id,
                "status": self.status,
                "progress": round(self.progress, 3),
                "summary": self.session.summary(),
                "alerts": list(self.session.alerts),
            }
        if self.error:
            out["error"] = self.error
        return out

    def results(self, track_id: int | None = None) -> list[dict]:
        with self._lock:
            results = list(self.session.results)
        return [r for r in results if track_id is None or r["track_id"] == track_id]


class AnalysisService:
    def __init__(
        self,
        zones: dict[str, Zone] | None = None,
        components_factory: Callable[[], Components] = build_components,
        evidence_dir: Path = EVIDENCE_DIR,
        target_fps: float = TARGET_FPS,
    ) -> None:
        self.fixed_zones = zones  # None : zones lues dans la base à chaque analyse
        self.evidence_dir = evidence_dir
        self.target_fps = target_fps
        self._factory = components_factory
        self._components: Components | None = None
        self._init_lock = threading.Lock()
        self._model_lock = threading.Lock()  # une seule inférence à la fois (CPU)
        self._jobs: OrderedDict[str, AnalysisJob] = OrderedDict()
        self._jobs_lock = threading.Lock()
        self._video_worker = ThreadPoolExecutor(max_workers=1, thread_name_prefix="video-analysis")

    # Modèles

    @property
    def components(self) -> Components:
        with self._init_lock:
            if self._components is None:
                self._components = self._factory()
            return self._components

    def analyzer(self, zone: Zone, image_mode: bool, live: bool = False) -> FrameAnalyzer:
        c = self.components
        if image_mode:
            source = c.person_detector
        elif live and c.live_tracker is not None:
            source = c.live_tracker
        else:
            source = c.person_tracker
        return FrameAnalyzer(zone, image_mode=image_mode, person_source=source, ppe_detector=c.ppe_detector)

    def warmup(self) -> None:
        """Charge les modèles et fait un premier passage à vide (évite ≈ 6 s au premier appel)."""
        zone = WARMUP_ZONE
        with self._model_lock:
            self.analyzer(zone, image_mode=True).warmup()
            self.analyzer(zone, image_mode=False).warmup()
            self.analyzer(zone, image_mode=False, live=True).warmup()

    @property
    def model_lock(self) -> threading.Lock:
        """Verrou des modèles : une seule inférence à la fois, pour toutes les routes."""
        return self._model_lock

    def add_session(self, session: VisionSession, status_: str = "processing") -> AnalysisJob:
        """Rend une session (par exemple webcam) consultable avec `GET /api/analysis/{session_id}`."""
        job = AnalysisJob(session, status=status_)
        self._add_job(job)
        return job

    def close(self) -> None:
        self._video_worker.shutdown(wait=False, cancel_futures=True)

    # Sessions

    def find_zone(self, zone_id: str) -> Zone:
        """Règles actuelles de la zone, lues au début de chaque analyse. UnknownZone si inconnue ou inactive."""
        if self.fixed_zones is None:
            return zone_from_database(zone_id)
        if zone_id not in self.fixed_zones:
            raise UnknownZone(f"Zone inconnue : {zone_id}")
        return self.fixed_zones[zone_id]

    def zone(self, zone_id: str) -> Zone:
        """Comme `find_zone`, avec une erreur HTTP 404 pour les routes."""
        try:
            return self.find_zone(zone_id)
        except UnknownZone as exc:
            raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc

    def job(self, session_id: str) -> AnalysisJob:
        with self._jobs_lock:
            job = self._jobs.get(session_id)
        if job is None:
            raise HTTPException(status.HTTP_404_NOT_FOUND, f"Session inconnue : {session_id}")
        return job

    def _add_job(self, job: AnalysisJob) -> None:
        with self._jobs_lock:
            self._jobs[job.session.session_id] = job
            finished = [sid for sid, j in self._jobs.items() if j.status != "processing"]
            for sid in finished[: max(0, len(self._jobs) - MAX_SESSIONS)]:
                del self._jobs[sid]

    # Analyses

    def analyze_image(self, image: np.ndarray, zone: Zone) -> dict:
        session = VisionSession(zone, "image", analyzer=self.analyzer(zone, image_mode=True),
                                evidence_dir=self.evidence_dir)
        with self._model_lock:
            session.process(image, None, 0)
        summary = session.finish()
        self._add_job(AnalysisJob(session, status="done", progress=1.0))
        return {"summary": summary, "results": session.results, "alerts": session.alerts}

    def submit_video(self, path: Path, zone: Zone) -> AnalysisJob:
        session = VisionSession(zone, "video", analyzer=self.analyzer(zone, image_mode=False),
                                evidence_dir=self.evidence_dir)
        job = AnalysisJob(session)
        self._add_job(job)
        self._video_worker.submit(self._run_video, job, path)
        return job

    def _run_video(self, job: AnalysisJob, path: Path) -> None:
        session = job.session
        try:
            cap = open_capture(str(path))
            total = cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0
            cap.release()
            session.analyzer.reset()  # nouvelle vidéo : on oublie les pistes de la précédente
            for frame in iter_frames(str(path), self.target_fps):
                # job._lock : un GET pendant l'analyse ne lit pas une session en cours de modification
                with self._model_lock, job._lock:
                    session.process(frame.image, frame.time_s, frame.idx)
                    job.progress = min(frame.idx / total, 0.99) if total else 0.0
            with job._lock:
                session.finish()
                job.status, job.progress = "done", 1.0
        except Exception as exc:  # la session passe en échec, le serveur continue
            log.exception("Échec de l'analyse vidéo %s", session.session_id)
            with job._lock:
                session.finish()
                job.status, job.error = "failed", str(exc)
        finally:
            path.unlink(missing_ok=True)


_service: AnalysisService | None = None
_service_lock = threading.Lock()


def get_service() -> AnalysisService:
    global _service
    with _service_lock:
        if _service is None:
            _service = AnalysisService()
        return _service


# --- Vérification des fichiers ---------------------------------------------------


def check_format(upload: UploadFile, accepted: dict[str, str]) -> str:
    """Extension et type MIME acceptés, sinon 415. Renvoie l'extension."""
    ext = Path(upload.filename or "").suffix.lower()
    mime = (upload.content_type or "").split(";")[0].strip().lower()
    if ext not in accepted or mime not in (accepted[ext], "application/octet-stream", ""):
        raise HTTPException(
            status.HTTP_415_UNSUPPORTED_MEDIA_TYPE,
            f"Format non accepté ({upload.filename}, {mime or 'type inconnu'}) : "
            f"formats acceptés {', '.join(sorted(accepted))}",
        )
    return ext


def decode_image(data: bytes) -> np.ndarray:
    image = cv2.imdecode(np.frombuffer(data, dtype=np.uint8), cv2.IMREAD_COLOR) if data else None
    if image is None:
        raise HTTPException(status.HTTP_415_UNSUPPORTED_MEDIA_TYPE, "Image illisible")
    return image


def save_video(upload: UploadFile, ext: str) -> Path:
    """Copie la vidéo dans un fichier temporaire (supprimé après l'analyse) et vérifie qu'elle s'ouvre."""
    with tempfile.NamedTemporaryFile(prefix="safety_", suffix=ext, delete=False) as tmp:
        shutil.copyfileobj(upload.file, tmp)
        path = Path(tmp.name)
    cap = open_capture(str(path))
    ok = cap.isOpened() and cap.read()[0]
    cap.release()
    if not ok:
        path.unlink(missing_ok=True)
        raise HTTPException(status.HTTP_415_UNSUPPORTED_MEDIA_TYPE, "Vidéo illisible")
    return path


# --- Routes ----------------------------------------------------------------------


@router.post("/image")
def analyze_image(
    file: UploadFile = File(...),
    zone_id: str = Form(...),
    service: AnalysisService = Depends(get_service),
) -> dict:
    zone = service.zone(zone_id)
    check_format(file, IMAGE_TYPES)
    image = decode_image(file.file.read())
    return service.analyze_image(image, zone)


@router.post("/video", status_code=status.HTTP_202_ACCEPTED)
def analyze_video(
    file: UploadFile = File(...),
    zone_id: str = Form(...),
    service: AnalysisService = Depends(get_service),
) -> dict:
    zone = service.zone(zone_id)
    ext = check_format(file, VIDEO_TYPES)
    job = service.submit_video(save_video(file, ext), zone)
    return {"session_id": job.session.session_id, "status": job.status}


@router.get("/{session_id}")
def get_session(session_id: str, service: AnalysisService = Depends(get_service)) -> dict:
    return service.job(session_id).to_dict()


@router.get("/{session_id}/results")
def get_results(
    session_id: str,
    track_id: int | None = None,
    service: AnalysisService = Depends(get_service),
) -> list[dict]:
    return service.job(session_id).results(track_id)
