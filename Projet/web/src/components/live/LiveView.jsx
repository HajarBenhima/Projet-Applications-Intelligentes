import { BellRing, CircleX, Play, Square, TriangleAlert, UserRound, Webcam } from "lucide-react";
import { useCallback, useEffect, useRef, useState } from "react";
import { listZones } from "../../api/client";
import { PPE_LABELS, STATE_LABELS, ppeLabel } from "../../lib/labels";
import { useLoad } from "../../lib/useLoad";
import { ErrorMessage, StateBadge, StatCard } from "../ui";
import "./live.css";

// Vue webcam en direct (contrat C4, `docs/contracts.md`).
// La webcam s'ouvre dans le navigateur après un clic. Chaque image est réduite à 640 px, envoyée en
// JPEG sur le WebSocket, et l'image suivante part seulement après la réponse du serveur : la cadence
// suit la vitesse de l'analyse. Aucune image n'est gardée, sauf l'image justificative d'une alerte.

const MAX_WIDTH = 640;
const JPEG_QUALITY = 0.8;
const STATE_COLORS = { compliant: "#16a34a", non_compliant: "#dc2626", uncertain: "#ca8a04" };
// Erreurs après lesquelles la session ne peut pas continuer
const FATAL_ERRORS = new Set(["busy", "unknown_zone", "zones_unavailable"]);
const ERROR_TEXT = {
  busy: "Une session webcam est déjà en cours (une seule à la fois). Réessayez quand elle sera terminée.",
};

function liveUrl() {
  const base = (import.meta.env.VITE_API_URL ?? "").replace(/\/$/, "") || window.location.origin;
  return `${base.replace(/^http/, "ws")}/api/live/ws`;
}

// Image envoyée + boîtes : on redessine l'image envoyée (pas la vidéo actuelle) pour que les boîtes tombent juste.
function drawFrame(canvas, image, msg) {
  canvas.width = image.width;
  canvas.height = image.height;
  const ctx = canvas.getContext("2d");
  ctx.drawImage(image, 0, 0);

  ctx.lineWidth = 1;
  ctx.font = "11px system-ui, sans-serif";
  ctx.strokeStyle = ctx.fillStyle = "rgba(255, 255, 255, 0.85)";
  for (const b of msg.ppe_boxes) {
    const [x1, y1, x2, y2] = b.bbox;
    ctx.strokeRect(x1, y1, x2 - x1, y2 - y1);
    ctx.fillText(`${PPE_LABELS[b.class] ?? b.class} ${Math.round(b.conf * 100)} %`, x1 + 2, Math.max(y1 - 3, 10));
  }

  ctx.lineWidth = 3;
  ctx.font = "600 14px system-ui, sans-serif";
  for (const p of msg.persons) {
    const [x1, y1, x2, y2] = p.bbox;
    const color = STATE_COLORS[p.state];
    ctx.strokeStyle = color;
    ctx.strokeRect(x1, y1, x2 - x1, y2 - y1);
    const text = `${p.label} · ${STATE_LABELS[p.state] ?? p.state}`;
    const top = Math.max(y1, 22);
    ctx.fillStyle = color;
    ctx.fillRect(x1, top - 22, ctx.measureText(text).width + 10, 22);
    ctx.fillStyle = "#fff";
    ctx.fillText(text, x1 + 5, top - 6);
  }
}

export default function LiveView() {
  const loadZones = useCallback(() => listZones(true), []);
  const zones = useLoad(loadZones);
  const [zoneId, setZoneId] = useState("");
  const [phase, setPhase] = useState("idle"); // idle · starting · running · stopping
  const [frame, setFrame] = useState(null); // dernier message `frame` + aller-retour mesuré
  const [alerts, setAlerts] = useState([]);
  const [summary, setSummary] = useState(null);
  const [error, setError] = useState(null);

  const videoRef = useRef(null);
  const displayRef = useRef(null);
  const captureRef = useRef(null); // canvas hors écran : l'image envoyée
  const wsRef = useRef(null);
  const streamRef = useRef(null);
  const runningRef = useRef(false); // vrai entre `session_started` et le clic sur Arrêter
  const startedRef = useRef(false); // une session a bien démarré sur cette connexion
  const sentAtRef = useRef(0);

  const zone = zoneId || zones.data?.[0]?.zone_id || "";
  const zoneRules = zones.data?.find((z) => z.zone_id === zone);
  const active = phase !== "idle";

  // Ferme la webcam et la connexion (fin normale, erreur ou départ de la page).
  const release = useCallback(() => {
    runningRef.current = false;
    streamRef.current?.getTracks().forEach((t) => t.stop());
    streamRef.current = null;
    if (videoRef.current) videoRef.current.srcObject = null;
    const ws = wsRef.current;
    wsRef.current = null;
    if (ws) {
      ws.onclose = null;
      if (ws.readyState === WebSocket.OPEN) {
        if (startedRef.current) ws.send(JSON.stringify({ type: "stop" }));
        ws.close();
      }
    }
    startedRef.current = false;
    setPhase("idle");
  }, []);

  useEffect(() => release, [release]);

  const sendFrame = useCallback(() => {
    const ws = wsRef.current;
    const video = videoRef.current;
    if (!runningRef.current || !ws || ws.readyState !== WebSocket.OPEN || !video?.videoWidth) return;
    const capture = (captureRef.current ??= document.createElement("canvas"));
    const scale = Math.min(1, MAX_WIDTH / video.videoWidth);
    capture.width = Math.round(video.videoWidth * scale);
    capture.height = Math.round(video.videoHeight * scale);
    capture.getContext("2d").drawImage(video, 0, 0, capture.width, capture.height);
    capture.toBlob(
      (blob) => {
        if (!blob || wsRef.current !== ws || ws.readyState !== WebSocket.OPEN) return;
        sentAtRef.current = performance.now();
        ws.send(blob);
      },
      "image/jpeg",
      JPEG_QUALITY,
    );
  }, []);

  const onMessage = useCallback(
    (msg) => {
      switch (msg.type) {
        case "session_started":
          startedRef.current = runningRef.current = true;
          setPhase("running");
          sendFrame();
          break;
        case "frame":
          setFrame({ ...msg, rtt: Math.round(performance.now() - sentAtRef.current) });
          if (displayRef.current && captureRef.current) drawFrame(displayRef.current, captureRef.current, msg);
          sendFrame(); // image suivante seulement après la réponse (C4)
          break;
        case "alert":
          setAlerts((list) => [msg.alert, ...list]);
          break;
        case "session_ended":
          setSummary(msg.summary);
          startedRef.current = false; // déjà terminée : pas de `stop` à renvoyer
          release();
          break;
        case "error":
          setError(new Error(ERROR_TEXT[msg.code] ?? msg.message));
          if (FATAL_ERRORS.has(msg.code) && !startedRef.current) release();
          else sendFrame(); // erreur sur une image : la session continue
          break;
        default:
          break;
      }
    },
    [release, sendFrame],
  );

  const start = async () => {
    if (!zone) return;
    setError(null);
    setAlerts([]);
    setSummary(null);
    setFrame(null);
    setPhase("starting");
    try {
      streamRef.current = await navigator.mediaDevices.getUserMedia({
        video: { width: { ideal: 640 }, height: { ideal: 480 } },
        audio: false,
      });
      videoRef.current.srcObject = streamRef.current;
      await videoRef.current.play();
    } catch (e) {
      setError(new Error(`Webcam refusée ou indisponible : ${e.message}`));
      release();
      return;
    }
    const ws = new WebSocket(liveUrl());
    wsRef.current = ws;
    ws.onopen = () => ws.send(JSON.stringify({ type: "start", zone_id: zone }));
    ws.onmessage = (event) => onMessage(JSON.parse(event.data));
    ws.onclose = () => {
      if (wsRef.current !== ws) return;
      setError(
        new Error(
          startedRef.current
            ? "Connexion au serveur interrompue : la session est close, ses alertes sont conservées."
            : "Connexion refusée : vérifier que le serveur tourne et que vous êtes connecté en responsable HSE.",
        ),
      );
      startedRef.current = false;
      release();
    };
  };

  const stop = () => {
    runningRef.current = false; // plus d'image envoyée ; le serveur répond par `session_ended`
    setPhase("stopping");
    const ws = wsRef.current;
    if (ws?.readyState === WebSocket.OPEN) ws.send(JSON.stringify({ type: "stop" }));
    else release();
  };

  const persons = phase === "running" || phase === "stopping" ? (frame?.persons ?? []) : [];
  const count = (state) => persons.filter((p) => p.state === state).length;

  return (
    <>
      <div className="card form-row">
        <label>
          Zone
          <select value={zone} onChange={(e) => setZoneId(e.target.value)} disabled={!zones.data || active}>
            {(zones.data ?? []).map((z) => (
              <option key={z.zone_id} value={z.zone_id}>
                {z.name}
              </option>
            ))}
          </select>
        </label>
        {active ? (
          <button type="button" className="button-danger" onClick={stop} disabled={phase !== "running"}>
            <Square aria-hidden="true" /> {phase === "stopping" ? "Arrêt…" : "Arrêter"}
          </button>
        ) : (
          <button type="button" onClick={start} disabled={!zone}>
            <Play aria-hidden="true" /> Démarrer la webcam
          </button>
        )}
        {zoneRules && (
          <p className="muted form-note">
            EPI obligatoires : {zoneRules.required_ppe.map(ppeLabel).join(", ")} · seuil de confiance{" "}
            {zoneRules.conf_threshold} · alerte si l'absence dure {zoneRules.persistence_s} s
          </p>
        )}
      </div>

      <ErrorMessage error={error ?? zones.error} />

      <div className="result-layout">
        <div className="card">
          {active && (
            <p className="live-indicator" role="status">
              <span className="live-dot" aria-hidden="true" />
              {phase === "starting" ? "Démarrage de l'analyse…" : "Analyse en cours"}
              {frame && phase !== "starting" && (
                <span className="live-metrics">
                  {frame.fps.toFixed(1)} img/s · réponse {frame.rtt} ms
                </span>
              )}
            </p>
          )}
          <div className="image-wrap camera">
            {active && <span className="camera-tag">{zoneRules?.name} · en direct</span>}
            <canvas ref={displayRef} className="live-canvas" hidden={!frame || !active} />
            {(!frame || !active) && (
              <div className="live-placeholder">
                <Webcam aria-hidden="true" />
                <p>
                  {phase === "starting"
                    ? "Ouverture de la webcam…"
                    : "La webcam s'ouvre seulement après un clic sur « Démarrer ». Aucune image n'est enregistrée, sauf l'image justificative de chaque alerte."}
                </p>
              </div>
            )}
          </div>
          <video ref={videoRef} className="live-hidden" muted playsInline />
          <div className="legend">
            <span><i className="dot dot-compliant" /> Conforme</span>
            <span><i className="dot dot-non_compliant" /> Non conforme</span>
            <span><i className="dot dot-uncertain" /> Incertain</span>
          </div>
        </div>

        <div className="card">
          {summary ? (
            <>
              <h2>Session terminée</h2>
              <div className="stats-grid">
                <StatCard label="Personnes" value={summary.n_persons} hint="estimation (suivi)" icon={UserRound} />
                <StatCard label="Non conformes" value={summary.n_non_compliant} tone="bad" icon={CircleX} />
                <StatCard label="Incertaines" value={summary.n_uncertain} tone="warn" icon={TriangleAlert} />
                <StatCard label="Alertes" value={summary.n_alerts} hint="en attente de validation" tone="orange" icon={BellRing} />
              </div>
            </>
          ) : (
            <>
              <h2>À l'écran</h2>
              <div className="stats-grid">
                <StatCard label="Personnes" value={persons.length} icon={UserRound} />
                <StatCard label="Non conformes" value={count("non_compliant")} tone="bad" icon={CircleX} />
                <StatCard label="Incertaines" value={count("uncertain")} tone="warn" icon={TriangleAlert} />
                <StatCard label="Alertes" value={alerts.length} hint="depuis le démarrage" tone="orange" icon={BellRing} />
              </div>
              {persons.length > 0 && (
                <table>
                  <thead>
                    <tr>
                      <th>Personne</th>
                      <th>État</th>
                      <th>Explication</th>
                    </tr>
                  </thead>
                  <tbody>
                    {persons.map((p) => (
                      <tr key={p.track_id}>
                        <td>{p.label}</td>
                        <td>
                          <StateBadge state={p.state} />
                        </td>
                        <td className="muted">{p.reason}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              )}
            </>
          )}

          <h2>Alertes de la session</h2>
          {alerts.length ? (
            <ul className="plain-list">
              {alerts.map((a) => (
                <li key={a.alert_id}>
                  <strong>Person {a.track_id}</strong> : {ppeLabel(a.ppe)} manquant · confiance{" "}
                  {Math.round(a.confidence * 100)} % · à {a.video_time_s.toFixed(1)} s
                </li>
              ))}
            </ul>
          ) : (
            <p className="muted">
              Aucune alerte : une alerte part quand un EPI manque pendant {zoneRules?.persistence_s ?? "quelques"} s.
            </p>
          )}
          {alerts.length > 0 && <p className="muted">Chaque alerte reste en attente de validation par le responsable HSE.</p>}
        </div>
      </div>
    </>
  );
}
