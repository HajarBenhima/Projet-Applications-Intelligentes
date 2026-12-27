"""WebSocket de la vue webcam en direct (contrat C4).

À inclure dans l'application principale, avec le routeur d'analyse (modèles partagés) :

    from src.api.routes.live import router as live_router
    app.include_router(live_router)

La webcam est ouverte dans le navigateur, après un clic de l'utilisateur. Le client envoie
des images JPEG ; pour chacune, le serveur renvoie les alertes nouvelles puis un message
`frame`. Le client n'envoie l'image suivante qu'après ce message : la cadence s'adapte
seule à la vitesse du serveur. Aucune image n'est conservée, sauf les images justificatives
des alertes (C2).
"""

from __future__ import annotations

import json
import logging
import threading
import time
from collections import deque

import cv2
import numpy as np
from fastapi import APIRouter, Depends, HTTPException, WebSocket, WebSocketDisconnect, status
from starlette.concurrency import run_in_threadpool

from src.api.routes.analysis import AnalysisJob, AnalysisService, UnknownZone, current_user_id, get_service
from src.vision.session import ProcessedFrame, VisionSession
from src.vision.tracker import person_label

log = logging.getLogger(__name__)

FPS_WINDOW = 10  # images prises en compte dans la moyenne glissante du débit
PERSON_FIELDS = ("track_id", "bbox", "state", "ppe_detected", "ppe_missing", "ppe_uncertain", "reason")

router = APIRouter(prefix="/api/live", tags=["live"])

# Une seule session webcam à la fois (limite du CDC)
_busy = threading.Lock()


def error(code: str, message: str) -> dict:
    return {"type": "error", "code": code, "message": message}


class LiveSession:
    """Une session webcam : le temps est mesuré depuis le `start`."""

    clock = staticmethod(time.monotonic)  # remplaçable dans les tests

    def __init__(self, service: AnalysisService, zone, created_by: int | None = None) -> None:
        """Appelé hors de la boucle asynchrone (création de la session en base)."""
        self.service = service
        analyzer = service.analyzer(zone, image_mode=False, live=True)
        analyzer.reset()  # nouvelle session : on oublie les pistes de la précédente
        self.session = VisionSession(zone, "webcam", analyzer=analyzer, evidence_dir=service.evidence_dir)
        self.job: AnalysisJob = service.add_session(self.session)
        # Enregistrement en base (C6) : session, alertes dès leur émission, résumé à la fin
        self.record = service.record(self.session, created_by)
        self.record.start()
        self.t0 = self.clock()
        self.frame_idx = 0
        self._times: deque[float] = deque(maxlen=FPS_WINDOW)

    def started(self) -> dict:
        zone = self.session.zone
        return {"type": "session_started", "session_id": self.session.session_id,
                "zone_id": zone.zone_id, "required_ppe": list(zone.required_ppe)}

    def process(self, image: np.ndarray) -> ProcessedFrame:
        """Appelé hors de la boucle asynchrone (l'inférence bloque le processeur)."""
        time_s = self.clock() - self.t0
        with self.service.model_lock, self.job._lock:
            out = self.session.process(image, time_s, self.frame_idx)
        self.frame_idx += 1
        self._times.append(self.clock())
        self.record.alerts(out.alerts)  # hors des verrous des modèles
        return out

    @property
    def fps(self) -> float:
        if len(self._times) < 2:
            return 0.0
        return round((len(self._times) - 1) / max(self._times[-1] - self._times[0], 1e-6), 1)

    def frame_message(self, out: ProcessedFrame) -> dict:
        r0 = out.results[0] if out.results else None
        return {
            "type": "frame",
            "frame_idx": self.frame_idx - 1,
            "video_time_s": r0["video_time_s"] if r0 else round(self.clock() - self.t0, 2),
            "fps": self.fps,
            "persons": [{**{k: r[k] for k in PERSON_FIELDS}, "label": person_label(r["track_id"])}
                        for r in out.results],
            # boîtes EPI au-dessus du seuil de la zone, pour l'affichage
            "ppe_boxes": [d for d in out.analysis.ppe if d["conf"] >= self.session.zone.conf_threshold],
        }

    def end(self) -> dict:
        """Appelé hors de la boucle asynchrone (résumé enregistré en base)."""
        with self.job._lock:
            summary = self.session.finish()
            self.job.status, self.job.progress = "done", 1.0
        self.record.finish(summary)
        return {"type": "session_ended", "summary": summary}


def decode_jpeg(data: bytes) -> np.ndarray | None:
    if not data:
        return None
    return cv2.imdecode(np.frombuffer(data, dtype=np.uint8), cv2.IMREAD_COLOR)


WS_DOC = """**Cette adresse s'utilise en WebSocket** (`ws://…/api/live/ws`), pas en HTTP : FastAPI n'affiche pas
les WebSockets dans `/docs`, cette entrée sert seulement de documentation (un `GET` répond `426`).
Contrat complet : C4 dans `docs/contracts.md`. Accès : responsable HSE connecté (cookie de session).

**Déroulé.** La webcam est ouverte dans le navigateur après un clic. Le client envoie `start`, puis une image
JPEG (640 px de large au maximum) ; il attend le message `frame` avant d'envoyer la suivante (la cadence suit
la vitesse du serveur, sans file d'attente). `stop` termine la session.

| Client → serveur | Format |
|---|---|
| `start` | texte `{"type": "start", "zone_id": "chantier"}` |
| image | **binaire** : une image JPEG |
| `stop` | texte `{"type": "stop"}` |

| Serveur → client | Quand | Contenu |
|---|---|---|
| `session_started` | après `start` | `session_id`, `zone_id`, `required_ppe` |
| `alert` | dès qu'une non-conformité persiste, **avant** le `frame` de l'image | `alert` : alerte C2 (une seule fois par personne et par EPI) |
| `frame` | pour chaque image | `frame_idx`, `video_time_s`, `fps`, `persons` (`track_id`, `label` « Person n », `bbox`, `state`, `ppe_detected`, `ppe_missing`, `ppe_uncertain`, `reason`), `ppe_boxes` |
| `session_ended` | après `stop`, ou un nouveau `start` | `summary` : résumé C2 |
| `error` | voir les codes | `code`, `message` |

`bbox` est en pixels de **l'image envoyée** : les boîtes se dessinent directement par-dessus.

**Codes d'erreur** (la session continue après une erreur) :
- `unknown_zone` : zone inconnue ou désactivée ;
- `zones_unavailable` : zones illisibles (PostgreSQL arrêté) ;
- `not_started` : image ou `stop` reçus avant `start` ;
- `bad_image` : JPEG illisible ;
- `bad_message` : texte qui n'est pas un message JSON connu ;
- `busy` : une session webcam est déjà en cours (une seule à la fois, CDC) ; la connexion est ensuite fermée.

Une déconnexion sans `stop` ferme la session ; elle reste consultable avec `GET /api/analysis/{session_id}`.

**Enregistrement en base :** la session est créée au `start` avec le compte connecté, chaque alerte est enregistrée
dès qu'elle est émise (visible tout de suite dans `/api/alerts`), puis le résumé à la fin (`stop` ou déconnexion).
Les images ne sont pas gardées, sauf l'image justificative de chaque alerte.

**Mesuré** (27 déc., CPU i7-1355U, OpenVINO, session de 5 min) : 14,5 images/s en moyenne, aller-retour médian
de 61 ms, première alerte 2,1 à 2,2 s après le début de l'absence d'un EPI, 0 erreur."""


@router.get(
    "/ws",
    summary="Webcam en direct (WebSocket)",
    description=WS_DOC,
    status_code=status.HTTP_426_UPGRADE_REQUIRED,
    responses={426: {"description": "Adresse WebSocket : ouvrir une connexion `ws://` au lieu d'une requête HTTP.",
                     "content": {"application/json": {"example": {"detail": "Connexion WebSocket attendue"}}}}},
)
def live_ws_doc() -> None:
    raise HTTPException(status.HTTP_426_UPGRADE_REQUIRED, "Connexion WebSocket attendue",
                        headers={"Upgrade": "websocket"})


@router.websocket("/ws")
async def live_ws(ws: WebSocket, service: AnalysisService = Depends(get_service),
                  user_id: int | None = Depends(current_user_id)) -> None:
    await ws.accept()
    if not _busy.acquire(blocking=False):
        await ws.send_json(error("busy", "Une session webcam est déjà en cours"))
        await ws.close(code=1013)  # réessayer plus tard
        return

    live: LiveSession | None = None
    try:
        while True:
            msg = await ws.receive()
            if msg["type"] == "websocket.disconnect":
                break

            if msg.get("bytes") is not None:
                if live is None:
                    await ws.send_json(error("not_started", "Image reçue avant le message start"))
                    continue
                image = decode_jpeg(msg["bytes"])
                if image is None:
                    await ws.send_json(error("bad_image", "Image JPEG illisible"))
                    continue
                out = await run_in_threadpool(live.process, image)
                for alert in out.alerts:
                    await ws.send_json({"type": "alert", "alert": alert})
                await ws.send_json(live.frame_message(out))
                continue

            try:
                data = json.loads(msg.get("text") or "")
                kind = data.get("type")
            except (json.JSONDecodeError, AttributeError):
                await ws.send_json(error("bad_message", "Message JSON attendu"))
                continue

            if kind == "start":
                zone_id = str(data.get("zone_id", ""))
                try:  # règles actuelles de la zone, lues dans la base à chaque start (C3)
                    zone = await run_in_threadpool(service.find_zone, zone_id)
                except UnknownZone as exc:
                    await ws.send_json(error("unknown_zone", str(exc)))
                    continue
                except Exception:  # base arrêtée ou mal configurée : la connexion reste ouverte
                    log.exception("Lecture de la zone %s impossible", zone_id)
                    await ws.send_json(error("zones_unavailable",
                                             "Zones indisponibles : vérifier que PostgreSQL tourne"))
                    continue
                if live is not None:  # nouveau start sans stop : on clôt la session précédente
                    await ws.send_json(await run_in_threadpool(live.end))
                live = await run_in_threadpool(LiveSession, service, zone, user_id)
                await ws.send_json(live.started())
            elif kind == "stop":
                if live is None:
                    await ws.send_json(error("not_started", "Aucune session en cours"))
                    continue
                ended, live = live, None
                await ws.send_json(await run_in_threadpool(ended.end))
            else:
                await ws.send_json(error("bad_message", f"Type de message inconnu : {kind}"))
    except WebSocketDisconnect:
        pass
    finally:
        try:
            if live is not None:  # déconnexion sans stop : la session est close, enregistrée et consultable
                await run_in_threadpool(live.end)
                log.info("Session webcam %s fermée sans stop", live.session.session_id)
        finally:
            _busy.release()
