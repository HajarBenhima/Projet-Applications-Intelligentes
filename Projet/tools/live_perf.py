"""Mesures temps réel de la webcam par le WebSocket (C4), comme le navigateur.

Le script joue le rôle de la page web : il lit la webcam (ou une vidéo, au rythme réel),
réduit chaque image à 640 px de large, l'envoie en JPEG à `/api/live/ws`, attend le
message `frame`, puis envoie l'image suivante. Il mesure :

- le débit (images analysées par seconde), global et par tranche de 10 s ;
- l'aller-retour d'une image (envoi → message `frame`) ;
- le délai d'alerte : du début de l'absence d'un EPI (première image où le serveur le
  déclare manquant pour cette personne) à la réception de l'alerte. Il comprend la
  persistance de la zone (2 s en chantier) ; objectif du CDC : moins de 3 s ;
- la stabilité de la session : durée tenue, erreurs, mémoire du serveur.

Le serveur doit tourner (depuis le dossier Projet/) :
    uvicorn src.api.main:app --port 8000

Usage (depuis le dossier Projet/, dans un autre terminal) :
    python tools/live_perf.py --duration 300                     # webcam, 5 min
    python tools/live_perf.py --source data/videos/test1.mp4     # vidéo rejouée au rythme réel
Touche « q » dans la fenêtre pour arrêter avant la fin.
"""

from __future__ import annotations

import argparse
import json
import statistics
import sys
import threading
import time
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import cv2  # noqa: E402
import numpy as np  # noqa: E402
from websockets.sync.client import connect  # noqa: E402

from src.vision.detector import open_capture  # noqa: E402

MAX_WIDTH = 640       # comme le navigateur (C4)
JPEG_QUALITY = 80     # 0,8 dans tools/live_test.html
WINDOW_S = 10.0       # tranche pour le débit minimal
OUT_DIR = Path("runs/live_perf")


class FrameSource:
    """Garde la dernière image de la source, lue en continu dans un fil séparé.

    Webcam : on envoie toujours l'image la plus récente, comme la balise <video> du
    navigateur. Vidéo : les images sont lues au rythme réel de la vidéo, pour simuler
    une caméra (le serveur ne reçoit pas toutes les images, seulement les plus récentes).
    """

    def __init__(self, source: str | int) -> None:
        self.cap = open_capture(source)
        if not self.cap.isOpened():
            raise RuntimeError(f"Impossible d'ouvrir la source {source!r}")
        self.is_file = isinstance(source, str)
        self.src_fps = self.cap.get(cv2.CAP_PROP_FPS) or 25.0
        self.latest: tuple[np.ndarray, float] | None = None  # (image, instant de capture)
        self.ended = False
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()

    def _run(self) -> None:
        t0 = time.monotonic()
        n = 0
        while not self._stop.is_set():
            ok, image = self.cap.read()
            if not ok:
                self.ended = True
                return
            if self.is_file:  # on attend l'instant où cette image « passe » devant la caméra
                n += 1
                delay = t0 + n / self.src_fps - time.monotonic()
                if delay > 0:
                    time.sleep(delay)
            with self._lock:
                self.latest = (image, time.monotonic())

    def read(self) -> tuple[np.ndarray, float] | None:
        with self._lock:
            return self.latest

    def close(self) -> None:
        self._stop.set()
        self._thread.join(timeout=2)
        self.cap.release()


def encode(image: np.ndarray) -> tuple[bytes, np.ndarray]:
    h, w = image.shape[:2]
    if w > MAX_WIDTH:
        image = cv2.resize(image, (MAX_WIDTH, round(h * MAX_WIDTH / w)), interpolation=cv2.INTER_AREA)
    ok, buf = cv2.imencode(".jpg", image, [cv2.IMWRITE_JPEG_QUALITY, JPEG_QUALITY])
    if not ok:
        raise RuntimeError("Encodage JPEG impossible")
    return buf.tobytes(), image


def find_server_process(port: int):
    """Processus qui écoute sur le port du serveur, pour suivre sa mémoire (facultatif)."""
    try:
        import psutil

        for c in psutil.net_connections(kind="tcp"):
            if c.laddr and c.laddr.port == port and c.status == psutil.CONN_LISTEN and c.pid:
                return psutil.Process(c.pid)
    except Exception:  # droits insuffisants ou psutil absent : on se passe de la mémoire
        return None
    return None


def rss_mb(proc) -> float | None:
    try:
        return round(proc.memory_info().rss / 2**20, 1) if proc else None
    except Exception:
        return None


def pct(values: list[float], q: float) -> float | None:
    if not values:
        return None
    values = sorted(values)
    return round(values[min(len(values) - 1, int(q * len(values)))], 1)


def draw(image: np.ndarray, frame: dict, text: str) -> np.ndarray:
    shown = image.copy()
    colors = {"compliant": (62, 158, 46), "non_compliant": (53, 57, 229), "uncertain": (0, 140, 251)}
    for p in frame.get("persons", []):
        x1, y1, x2, y2 = (int(v) for v in p["bbox"])
        color = colors.get(p["state"], (200, 200, 200))
        cv2.rectangle(shown, (x1, y1), (x2, y2), color, 2)
        cv2.putText(shown, f"{p['label']} {p['state']}", (x1, max(15, y1 - 5)),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.5, color, 1, cv2.LINE_AA)
    cv2.rectangle(shown, (0, 0), (shown.shape[1], 22), (0, 0, 0), -1)
    cv2.putText(shown, text, (6, 16), cv2.FONT_HERSHEY_SIMPLEX, 0.5, (255, 255, 255), 1, cv2.LINE_AA)
    return shown


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--source", default="0", help="numéro de webcam ou chemin d'une vidéo")
    ap.add_argument("--zone", default="chantier")
    ap.add_argument("--duration", type=float, default=300.0, help="durée de la session en secondes (5 min par défaut)")
    ap.add_argument("--url", default="ws://127.0.0.1:8000/api/live/ws")
    ap.add_argument("--no-show", action="store_true", help="ne pas afficher la fenêtre de contrôle")
    ap.add_argument("--out", type=Path, help="rapport JSON (par défaut runs/live_perf/<date>.json)")
    args = ap.parse_args()

    source = int(args.source) if args.source.isdigit() else args.source
    port = int(args.url.split(":")[2].split("/")[0]) if args.url.count(":") >= 2 else 8000
    server = find_server_process(port)

    out = args.out or OUT_DIR / f"live_perf_{datetime.now():%Y%m%d_%H%M%S}.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    frames_path = out.with_name(out.stem + "_frames.jsonl")  # personnes de chaque image, pour l'analyse
    frames_log = frames_path.open("w", encoding="utf-8")

    cam = FrameSource(source)
    while cam.read() is None and not cam.ended:  # première image (exposition de la webcam)
        time.sleep(0.05)

    rtts: list[float] = []            # aller-retour de chaque image, ms
    frame_times: list[float] = []     # instant de réception de chaque `frame`
    server_fps: list[float] = []
    alerts: list[dict] = []
    errors: list[dict] = []
    missing_since: dict[tuple[int, str], float] = {}  # (personne, EPI) → capture de la 1re image « manquant »
    rss_start = rss_mb(server)
    rss_peak = rss_start
    stop_reason = "durée atteinte"
    summary = None

    with connect(args.url, max_size=None, open_timeout=10) as ws:
        ws.send(json.dumps({"type": "start", "zone_id": args.zone}))
        started = json.loads(ws.recv())
        if started.get("type") != "session_started":
            sys.exit(f"Session refusée : {started}")
        print(f"Session {started['session_id']} · zone {args.zone} · EPI {started['required_ppe']} · "
              f"{args.duration:.0f} s")

        t_start = time.monotonic()
        last_capture = None
        try:
            while time.monotonic() - t_start < args.duration:
                got = cam.read()
                if got is None or got[1] == last_capture:  # pas de nouvelle image : on attend la caméra
                    if cam.ended:
                        stop_reason = "fin de la vidéo"
                        break
                    time.sleep(0.005)
                    continue
                image, captured_at = got
                last_capture = captured_at
                data, sent_image = encode(image)

                t_send = time.monotonic()
                ws.send(data)
                while True:  # les alertes éventuelles arrivent avant le message `frame`
                    msg = json.loads(ws.recv(timeout=30))
                    now = time.monotonic()
                    if msg["type"] == "alert":
                        a = msg["alert"]
                        key = (a["track_id"], a["ppe"])
                        begin = missing_since.get(key, captured_at)
                        # Une nouvelle alerte pour le même couple (EPI remis puis retiré) attend aussi le
                        # délai `cooldown_s` : son délai ne mesure pas la réactivité, on le compte à part.
                        repeat = any((x["track_id"], x["ppe"]) == key for x in alerts)
                        alerts.append({"t_s": round(now - t_start, 2), "track_id": a["track_id"], "ppe": a["ppe"],
                                       "repeat": repeat, "delay_s": round(now - begin, 2),
                                       "confidence": a["confidence"], "evidence_path": a["evidence_path"]})
                        print(f"  alerte Person {a['track_id']} : {a['ppe']} · "
                              + ("nouvelle alerte (EPI remis puis retiré)" if repeat else f"délai {now - begin:.2f} s"))
                    elif msg["type"] == "error":
                        errors.append({"t_s": round(now - t_start, 2), **msg})
                        break
                    elif msg["type"] == "frame":
                        break
                if msg["type"] != "frame":
                    continue

                rtts.append((now - t_send) * 1000)
                frame_times.append(now)
                server_fps.append(msg["fps"])
                frames_log.write(json.dumps({
                    "t_s": round(now - t_start, 2), "frame_idx": msg["frame_idx"],
                    "persons": [{"id": p["track_id"], "bbox": [round(v) for v in p["bbox"]], "state": p["state"],
                                 "missing": p["ppe_missing"], "uncertain": p["ppe_uncertain"]}
                                for p in msg["persons"]],
                }) + "\n")
                for p in msg["persons"]:
                    for ppe in p["ppe_missing"]:
                        missing_since.setdefault((p["track_id"], ppe), captured_at)
                    for d in p["ppe_detected"]:  # EPI vu : l'absence en cours est terminée
                        missing_since.pop((p["track_id"], d["ppe"]), None)

                rss = rss_mb(server)
                if rss is not None:
                    rss_peak = max(rss_peak or 0, rss)
                if not args.no_show:
                    elapsed = now - t_start
                    text = (f"Analyse en cours - {elapsed:5.0f}/{args.duration:.0f} s - {msg['fps']:.1f} img/s - "
                            f"{len(msg['persons'])} pers. - {len(alerts)} alerte(s)")
                    cv2.imshow("Safety - mesures temps reel", draw(sent_image, msg, text))
                    if cv2.waitKey(1) & 0xFF == ord("q"):
                        stop_reason = "arrêt manuel"
                        break
        except KeyboardInterrupt:  # Ctrl+C : on écrit quand même le rapport
            stop_reason = "arrêt manuel (Ctrl+C)"
        except Exception as exc:  # coupure du WebSocket, serveur arrêté…
            stop_reason = f"interruption : {type(exc).__name__}: {exc}"
        finally:
            duration = time.monotonic() - t_start
            try:
                ws.send(json.dumps({"type": "stop"}))
                while True:
                    msg = json.loads(ws.recv(timeout=10))
                    if msg["type"] == "session_ended":
                        summary = msg["summary"]
                        break
            except Exception:
                pass
            cam.close()
            frames_log.close()
            cv2.destroyAllWindows()

    # Débit par tranche de 10 s (les tranches incomplètes de la fin sont ignorées)
    windows = []
    if frame_times:
        t0 = frame_times[0]
        n_windows = int((frame_times[-1] - t0) // WINDOW_S)
        for i in range(n_windows):
            n = sum(t0 + i * WINDOW_S <= t < t0 + (i + 1) * WINDOW_S for t in frame_times)
            windows.append(n / WINDOW_S)

    delays = [a["delay_s"] for a in alerts if not a["repeat"]]
    n_repeat = sum(a["repeat"] for a in alerts)
    report = {
        "date": datetime.now().isoformat(timespec="seconds"),
        "source": str(args.source),
        "zone": args.zone,
        "duration_s": round(duration, 1),
        "stop_reason": stop_reason,
        "frames": len(rtts),
        "fps_mean": round(len(rtts) / duration, 1) if duration else 0.0,
        "fps_min_10s": round(min(windows), 1) if windows else None,
        "fps_median_10s": round(statistics.median(windows), 1) if windows else None,
        "server_fps_median": round(statistics.median(server_fps), 1) if server_fps else None,
        "rtt_ms": {"median": pct(rtts, 0.5), "p95": pct(rtts, 0.95), "max": round(max(rtts), 1) if rtts else None},
        "alerts": len(alerts),
        "repeat_alerts": n_repeat,
        "alert_delay_s": {"median": pct(delays, 0.5), "max": max(delays) if delays else None,
                          "under_3s": sum(d < 3 for d in delays)},
        "errors": len(errors),
        "server_rss_mb": {"start": rss_start, "peak": rss_peak},
        "alert_list": alerts,
        "error_list": errors,
        "session_summary": summary,
    }

    out.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")

    print(f"\nSession : {report['duration_s']} s ({stop_reason}) · {report['frames']} images · "
          f"{report['errors']} erreur(s)")
    print(f"Débit : {report['fps_mean']} img/s en moyenne · minimum sur 10 s : {report['fps_min_10s']} · "
          f"objectif ≈ 5")
    print(f"Aller-retour d'une image : médiane {report['rtt_ms']['median']} ms · 95 % sous {report['rtt_ms']['p95']} ms")
    if delays:
        print(f"Alertes : {len(alerts)}, dont {n_repeat} nouvelle(s) alerte(s) après remise de l'EPI · "
              f"premières alertes : délai médian {report['alert_delay_s']['median']} s · "
              f"max {report['alert_delay_s']['max']} s · {report['alert_delay_s']['under_3s']}/{len(delays)} sous 3 s")
    elif alerts:
        print(f"Alertes : {len(alerts)}, toutes après remise de l'EPI")
    else:
        print("Alertes : aucune")
    if rss_start is not None:
        print(f"Mémoire du serveur : {rss_start} Mo au début, {rss_peak} Mo au maximum")
    print(f"Rapport : {out} (personnes de chaque image : {frames_path.name})")


if __name__ == "__main__":
    main()
