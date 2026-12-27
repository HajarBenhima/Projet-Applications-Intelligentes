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
(les plus anciennes terminées sont oubliées au-delà de `MAX_SESSIONS`).

Enregistrement en base (C6) : avec les zones de la base, chaque analyse (image, vidéo,
webcam) est aussi enregistrée dans PostgreSQL par le module métier `src.business.recording`,
avec le compte connecté comme auteur : les alertes apparaissent dans la page Alertes et le
dashboard. Une erreur d'enregistrement n'arrête jamais l'analyse (voir `SessionRecord`).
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
from fastapi import APIRouter, Depends, File, Form, HTTPException, Path as PathParam, Query, UploadFile, status
from pydantic import BaseModel, ConfigDict, Field
from starlette.requests import HTTPConnection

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


# --- Enregistrement en base (C6) --------------------------------------------------


def database_recording():
    """Fonctions d'enregistrement du module métier (Firdaous). Import ici : la vision reste utilisable sans base."""
    from src.business import recording

    return recording


class SessionRecord:
    """Enregistre une session dans la base avec les fonctions de `recording` (choix validés avec Firdaous).

    - Image fixe : `record_image_analysis` (session, résultats, alertes, résumé en une transaction).
    - Vidéo et webcam : `start_session`, chaque alerte dès qu'elle est émise, puis `finish_session`
      (ou `fail_session`). Pas de résultats image par image : le dashboard et le Data Assistant
      lisent seulement les résumés et les alertes ; le détail reste dans `GET /api/analysis/...`.
    - Base en panne : l'analyse continue et l'erreur est journalisée. Une alerte non enregistrée est
      gardée et renvoyée à l'alerte suivante puis à la fin (`record_alert` ne crée jamais de doublon) ;
      si la session n'a pas pu être créée, sa création est retentée avant. S'il reste des alertes non
      enregistrées à la fin, la session passe `failed` (« Enregistrement incomplet »).
    - `backend=None` : aucun enregistrement (tests, outils sans base).
    """

    def __init__(self, backend, session: VisionSession, created_by: int | None = None) -> None:
        self.backend = backend
        self.session = session
        self.created_by = created_by
        self.started = False
        self.pending: list[dict] = []  # alertes pas encore enregistrées

    def _call(self, function: str, *args, **kwargs) -> bool:
        """Appelle `recording.<function>` ; False en cas d'erreur (journalisée)."""
        if self.backend is None:
            return False
        try:
            getattr(self.backend, function)(*args, **kwargs)
            return True
        except Exception:
            log.exception("Enregistrement en base impossible (%s) pour la session %s", function,
                          self.session.session_id)
            return False

    def start(self) -> None:
        if not self.started:
            s = self.session
            self.started = self._call("start_session", s.session_id, s.source_type, s.zone.zone_id, s.started_at,
                                      created_by=self.created_by)

    def _flush(self) -> None:
        """Enregistre les alertes en attente (la session doit exister en base avant la première)."""
        self.start()
        while self.started and self.pending and self._call("record_alert", self.pending[0]):
            self.pending.pop(0)

    def alerts(self, alerts: list[dict]) -> None:
        if self.backend is not None and alerts:
            self.pending.extend(alerts)
            self._flush()

    def finish(self, summary: dict) -> None:
        if self.backend is None:
            return
        self._flush()
        if not self.started:
            return  # base indisponible du début à la fin : rien en base, l'erreur est journalisée
        if self.pending:
            self._call("fail_session", self.session.session_id,
                       f"Enregistrement incomplet : {len(self.pending)} alerte(s) non enregistrée(s)")
        elif not self._call("finish_session", summary):
            self._call("fail_session", self.session.session_id, "Enregistrement incomplet : résumé non enregistré")

    def fail(self, error: str) -> None:
        """Analyse en échec : on garde les alertes déjà produites, puis la session passe `failed`."""
        self._flush()
        if self.started:
            self._call("fail_session", self.session.session_id, error)

    def image(self, summary: dict, results: list[dict], alerts: list[dict]) -> None:
        """Image fixe : tout en une seule transaction."""
        self._call("record_image_analysis", summary, results, alerts, created_by=self.created_by)


def current_user_id(conn: HTTPConnection) -> int | None:
    """Compte connecté, pour l'auteur de la session (`created_by`), en HTTP comme en WebSocket.
    L'accès est déjà vérifié par `HSE_ONLY` dans `main.py` : on relit seulement l'identifiant
    du cookie (même valeur que `user.id`), sans base, pour que les tests et les outils sans
    base fonctionnent."""
    try:
        from src.business import auth
    except ImportError:  # vision sans le module métier
        return None
    token = conn.cookies.get(auth.COOKIE_NAME)
    return auth.user_id_from_token(token) if token else None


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
        recording=None,
    ) -> None:
        self.fixed_zones = zones  # None : zones lues dans la base à chaque analyse
        # Enregistrement en base : par défaut avec les zones de la base, jamais avec des zones fixes
        self._recording = recording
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

    def record(self, session: VisionSession, created_by: int | None = None) -> SessionRecord:
        backend = self._recording
        if backend is None and self.fixed_zones is None:
            backend = database_recording()
        return SessionRecord(backend, session, created_by)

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

    def analyze_image(self, image: np.ndarray, zone: Zone, created_by: int | None = None) -> dict:
        session = VisionSession(zone, "image", analyzer=self.analyzer(zone, image_mode=True),
                                evidence_dir=self.evidence_dir)
        with self._model_lock:
            session.process(image, None, 0)
        summary = session.finish()
        self._add_job(AnalysisJob(session, status="done", progress=1.0))
        self.record(session, created_by).image(summary, session.results, session.alerts)
        return {"summary": summary, "results": session.results, "alerts": session.alerts}

    def submit_video(self, path: Path, zone: Zone, created_by: int | None = None) -> AnalysisJob:
        session = VisionSession(zone, "video", analyzer=self.analyzer(zone, image_mode=False),
                                evidence_dir=self.evidence_dir)
        job = AnalysisJob(session)
        self._add_job(job)
        self._video_worker.submit(self._run_video, job, path, self.record(session, created_by))
        return job

    def _run_video(self, job: AnalysisJob, path: Path, record: SessionRecord) -> None:
        session = job.session
        record.start()
        try:
            cap = open_capture(str(path))
            total = cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0
            cap.release()
            session.analyzer.reset()  # nouvelle vidéo : on oublie les pistes de la précédente
            for frame in iter_frames(str(path), self.target_fps):
                # job._lock : un GET pendant l'analyse ne lit pas une session en cours de modification
                with self._model_lock, job._lock:
                    out = session.process(frame.image, frame.time_s, frame.idx)
                    job.progress = min(frame.idx / total, 0.99) if total else 0.0
                record.alerts(out.alerts)  # hors des verrous : l'écriture en base ne bloque pas les autres analyses
            with job._lock:
                summary = session.finish()
                job.status, job.progress = "done", 1.0
            record.finish(summary)
        except Exception as exc:  # la session passe en échec, le serveur continue
            log.exception("Échec de l'analyse vidéo %s", session.session_id)
            with job._lock:
                session.finish()
                job.status, job.error = "failed", str(exc)
            record.fail(str(exc))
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


# --- Schémas de réponse (contrat C2), pour la documentation /docs -------------------
# `extra="allow"` : un champ ajouté plus tard au pipeline n'est jamais supprimé de la réponse.

SID = "3f2b9c1e-8a47-4d1b-9c55-0e6a1f2d7b10"


class PPEDetected(BaseModel):
    ppe: str = Field(..., description="`helmet` ou `vest` (classes C1).")
    conf: float = Field(..., description="Confiance de la détection, au moins le `conf_threshold` de la zone.")


class PersonResult(BaseModel):
    """État d'une personne sur une image analysée (C2)."""

    model_config = ConfigDict(extra="allow")

    session_id: str
    frame_idx: int = Field(..., description="Numéro de l'image dans la vidéo (0 pour une image fixe).")
    timestamp: str = Field(..., description="Date et heure de l'analyse (ISO 8601, UTC).")
    video_time_s: float = Field(..., description="Position dans la vidéo en secondes (0 pour une image ; webcam : depuis le début).")
    track_id: int = Field(..., description="Identifiant temporaire dans la session, affiché « Person n ». Aucune identification.")
    bbox: list[float] = Field(..., description="`[x1, y1, x2, y2]` en pixels de l'image d'origine.")
    person_conf: float = Field(..., description="Confiance de la détection de la personne.")
    state: str = Field(..., description="`compliant`, `non_compliant` ou `uncertain`.")
    ppe_detected: list[PPEDetected] = Field(..., description="EPI vus et rattachés à cette personne.")
    ppe_missing: list[str] = Field(..., description="EPI obligatoires absents alors que la région du corps est visible.")
    ppe_uncertain: list[str] = Field(..., description="EPI obligatoires non vérifiables (masqué, hors champ, peu sûr, ambigu).")
    reason: str = Field(..., description="Explication en français, affichable telle quelle.")


class AlertEvent(BaseModel):
    """Alerte : une non-conformité confirmée, pour un seul EPI (C2)."""

    model_config = ConfigDict(extra="allow")

    alert_id: str
    session_id: str
    zone_id: str
    track_id: int
    ppe: str = Field(..., description="EPI manquant (`helmet` ou `vest`) : une personne sans casque ni gilet donne deux alertes.")
    confidence: float = Field(..., description="Confiance moyenne de la personne sur la fenêtre de persistance (image : celle de la personne).")
    timestamp: str = Field(..., description="Moment de l'alerte (ISO 8601, UTC).")
    frame_idx: int
    video_time_s: float
    evidence_path: str = Field(..., description="Image justificative annotée, relative à `Projet/` ; accès protégé par l'API des alertes.")
    status: str = Field(..., description="Toujours `pending` à la création ; la validation relève de `/api/alerts`.")


class SessionSummary(BaseModel):
    """Résumé d'une analyse (C2)."""

    model_config = ConfigDict(extra="allow")

    session_id: str
    source_type: str = Field(..., description="`image`, `video` ou `webcam`.")
    zone_id: str
    started_at: str
    ended_at: str | None = Field(None, description="Vide tant que l'analyse n'est pas terminée.")
    n_frames: int = Field(..., description="Images analysées (environ 5 par seconde de vidéo).")
    n_persons: int = Field(..., description="Estimation : nombre d'identifiants temporaires distincts.")
    n_compliant: int
    n_non_compliant: int = Field(..., description="Une personne qui a déclenché une alerte compte comme non conforme.")
    n_uncertain: int
    n_alerts: int


class ImageAnalysis(BaseModel):
    summary: SessionSummary
    results: list[PersonResult] = Field(..., description="Une entrée par personne détectée.")
    alerts: list[AlertEvent] = Field(..., description="Vide si personne n'est clairement non conforme.")


class VideoAccepted(BaseModel):
    session_id: str = Field(..., description="À suivre avec `GET /api/analysis/{session_id}`.")
    status: str = Field(..., description="`processing`.")


class AnalysisStatus(BaseModel):
    model_config = ConfigDict(extra="allow")

    session_id: str
    status: str = Field(..., description="`processing`, `done` ou `failed`.")
    progress: float = Field(..., description="Avancement entre 0 et 1 (0 pour une vidéo en attente dans la file).")
    summary: SessionSummary = Field(..., description="Comptes provisoires pendant l'analyse, définitifs à la fin.")
    alerts: list[AlertEvent] = Field(..., description="Alertes déjà émises, dans l'ordre.")
    error: str | None = Field(None, description="Cause de l'échec, seulement si `status` vaut `failed`.")


EX_RESULT = {
    "session_id": SID, "frame_idx": 0, "timestamp": "2026-12-27T10:32:05.120Z", "video_time_s": 0.0, "track_id": 1,
    "bbox": [412.0, 96.5, 590.3, 640.0], "person_conf": 0.88, "state": "non_compliant",
    "ppe_detected": [{"ppe": "vest", "conf": 0.81}], "ppe_missing": ["helmet"], "ppe_uncertain": [],
    "reason": "casque absent, tête visible",
}
EX_ALERT = {
    "alert_id": "b71e0c4a-2f6d-4a8e-9d0b-5c3e7a91f4d2", "session_id": SID, "zone_id": "chantier", "track_id": 1,
    "ppe": "helmet", "confidence": 0.88, "timestamp": "2026-12-27T10:32:05.180Z", "frame_idx": 0, "video_time_s": 0.0,
    "evidence_path": f"data/evidence/{SID}/b71e0c4a-2f6d-4a8e-9d0b-5c3e7a91f4d2.jpg", "status": "pending",
}
EX_SUMMARY = {
    "session_id": SID, "source_type": "image", "zone_id": "chantier", "started_at": "2026-12-27T10:32:04.900Z",
    "ended_at": "2026-12-27T10:32:05.200Z", "n_frames": 1, "n_persons": 1, "n_compliant": 0, "n_non_compliant": 1,
    "n_uncertain": 0, "n_alerts": 1,
}
EX_VIDEO_STATUS = {
    "session_id": SID, "status": "processing", "progress": 0.42,
    "summary": {**EX_SUMMARY, "source_type": "video", "ended_at": None, "n_frames": 63, "n_persons": 2,
                "n_compliant": 1, "n_non_compliant": 1},
    "alerts": [{**EX_ALERT, "frame_idx": 60, "video_time_s": 2.4}],
}


def _json(example) -> dict:
    return {"content": {"application/json": {"example": example}}}


def _error(description: str, detail: str) -> dict:
    return {"description": description, **_json({"detail": detail})}


ZONE_ERROR = {404: _error("Zone inconnue, ou désactivée par l'administrateur.", "Zone inactive : entrepot")}
FORMAT_ERROR = {415: _error("Format non accepté, ou fichier illisible.",
                            "Format non accepté (photo.gif, image/gif) : formats acceptés .jpeg, .jpg, .png")}
SESSION_ERROR = {404: _error("Session inconnue (ou oubliée : seules les 100 dernières terminées sont gardées).",
                             "Session inconnue : 3f2b9c1e-…")}
ZONE_FIELD = Form(..., description="Zone de l'analyse (C3), par exemple `chantier` ou `entrepot` : ses règles sont lues "
                                   "au début de l'analyse.", examples=["chantier"])
SESSION_PATH = PathParam(..., description="`session_id` renvoyé par l'analyse (image, vidéo ou webcam).")


# --- Routes ----------------------------------------------------------------------


@router.post(
    "/image",
    response_model=ImageAnalysis,
    summary="Analyser une image",
    description=(
        "Analyse immédiate d'une photo : personnes, EPI, conformité selon la zone, alertes.\n\n"
        "- Sans durée possible, une alerte n'est créée que si la non-conformité est **clairement visible** : "
        "confiance de la personne ≥ `conf_threshold` de la zone + 0,10. Sinon la personne est `uncertain`.\n"
        "- Les personnes sont numérotées de gauche à droite (Person 1, 2…).\n"
        "- Chaque alerte a son image justificative annotée.\n"
        "- La session reste consultable avec `GET /api/analysis/{session_id}`.\n"
        "- La session, les résultats et les alertes (`pending`) sont enregistrés en base, avec le compte connecté : "
        "les alertes apparaissent dans `/api/alerts` et le dashboard.\n\n"
        "Temps mesuré : environ 0,3 s par image sur CPU (OpenVINO)."
    ),
    responses={200: _json({"summary": EX_SUMMARY, "results": [EX_RESULT], "alerts": [EX_ALERT]}),
               **ZONE_ERROR, **FORMAT_ERROR},
)
def analyze_image(
    file: UploadFile = File(..., description="Image `.jpg`, `.jpeg` ou `.png`."),
    zone_id: str = ZONE_FIELD,
    service: AnalysisService = Depends(get_service),
    user_id: int | None = Depends(current_user_id),
) -> dict:
    zone = service.zone(zone_id)
    check_format(file, IMAGE_TYPES)
    image = decode_image(file.file.read())
    return service.analyze_image(image, zone, created_by=user_id)


@router.post(
    "/video",
    status_code=status.HTTP_202_ACCEPTED,
    response_model=VideoAccepted,
    summary="Lancer l'analyse d'une vidéo",
    description=(
        "Répond **tout de suite** (`202`) ; la vidéo est analysée en tâche de fond. Suivre l'avancement avec "
        "`GET /api/analysis/{session_id}`.\n\n"
        "- Environ 5 images analysées par seconde de vidéo, avec suivi des personnes (ByteTrack).\n"
        "- Une alerte est émise quand un EPI manque pendant `persistence_s` (sur ≥ 80 % des images), une seule fois "
        "par personne et par EPI.\n"
        "- Les vidéos sont analysées **une à la fois** : une vidéo en attente reste `processing` avec `progress = 0`.\n"
        "- Le fichier est supprimé après l'analyse.\n"
        "- Enregistrement en base au fil de l'analyse : session `processing`, chaque alerte dès qu'elle est émise "
        "(visible tout de suite dans `/api/alerts`), puis le résumé (`done` ou `failed`). Le détail par personne "
        "reste consultable ici, avec `GET /api/analysis/{session_id}/results`."
    ),
    responses={202: _json({"session_id": SID, "status": "processing"}), **ZONE_ERROR,
               415: _error("Format non accepté, ou vidéo illisible.", "Vidéo illisible")},
)
def analyze_video(
    file: UploadFile = File(..., description="Vidéo `.mp4`."),
    zone_id: str = ZONE_FIELD,
    service: AnalysisService = Depends(get_service),
    user_id: int | None = Depends(current_user_id),
) -> dict:
    zone = service.zone(zone_id)
    ext = check_format(file, VIDEO_TYPES)
    job = service.submit_video(save_video(file, ext), zone, created_by=user_id)
    return {"session_id": job.session.session_id, "status": job.status}


@router.get(
    "/{session_id}",
    response_model=AnalysisStatus,
    response_model_exclude_unset=True,  # `error` n'apparaît que pour une analyse en échec (C2)
    summary="Suivre une analyse",
    description=(
        "État, avancement, résumé et alertes d'une analyse image, vidéo ou **webcam** (une session webcam "
        "terminée reste consultable ici). À appeler régulièrement (par exemple chaque seconde) pendant une vidéo.\n\n"
        "Si `status` vaut `failed`, le champ `error` donne la cause. Les sessions sont gardées en mémoire du "
        "serveur : elles sont perdues au redémarrage."
    ),
    responses={200: _json(EX_VIDEO_STATUS), **SESSION_ERROR},
)
def get_session(session_id: str = SESSION_PATH, service: AnalysisService = Depends(get_service)) -> dict:
    return service.job(session_id).to_dict()


@router.get(
    "/{session_id}/results",
    response_model=list[PersonResult],
    summary="Résultats par personne",
    description=(
        "État de chaque personne sur chaque image gardée (environ 5 par seconde), dans l'ordre. "
        "`?track_id=2` : seulement Person 2, pour suivre une personne."
    ),
    responses={200: _json([EX_RESULT]), **SESSION_ERROR},
)
def get_results(
    session_id: str = SESSION_PATH,
    track_id: int | None = Query(None, ge=1, description="Ne garder qu'une personne (`track_id` de la session)."),
    service: AnalysisService = Depends(get_service),
) -> list[dict]:
    return service.job(session_id).results(track_id)
