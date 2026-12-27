import { BellRing, CircleCheck, CircleX, Image as ImageIcon, TriangleAlert, Upload, UserRound, Video, Webcam } from "lucide-react";
import { useCallback, useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { analyzeImage, analyzeVideo, getAnalysis, listZones } from "../api/client";
import LiveView from "../components/live/LiveView";
import { ErrorMessage, Loading, StateBadge, StatCard } from "../components/ui";
import { ppeLabel } from "../lib/labels";
import { useLoad } from "../lib/useLoad";

const STATE_COLORS = { compliant: "#16a34a", non_compliant: "#dc2626", uncertain: "#ca8a04" };
const POLL_MS = 1500;

// Analyse d'une image ou d'une vidéo (routes de Manal, C2). Le résultat est enregistré en base
// par le pipeline (intégration) : les alertes apparaissent ensuite dans la page Alertes.
export default function AnalysisPage() {
  const loadZones = useCallback(() => listZones(true), []);
  const zones = useLoad(loadZones);
  const [mode, setMode] = useState("image");
  const [zoneId, setZoneId] = useState("");
  const [file, setFile] = useState(null);
  const [preview, setPreview] = useState(null);
  const [imageResult, setImageResult] = useState(null);
  const [videoSession, setVideoSession] = useState(null);
  const [sending, setSending] = useState(false);
  const [error, setError] = useState(null);

  const zone = zoneId || zones.data?.[0]?.zone_id || "";
  const zoneRules = zones.data?.find((z) => z.zone_id === zone);

  useEffect(() => () => preview && URL.revokeObjectURL(preview), [preview]);

  const chooseMode = (next) => {
    setMode(next);
    setFile(null);
    setPreview(null);
    setImageResult(null);
    setVideoSession(null);
    setError(null);
  };

  const chooseFile = (event) => {
    const chosen = event.target.files?.[0] ?? null;
    setFile(chosen);
    setPreview(chosen && mode === "image" ? URL.createObjectURL(chosen) : null);
    setImageResult(null);
    setVideoSession(null);
    setError(null);
  };

  const submit = async (event) => {
    event.preventDefault();
    if (!file || !zone) return;
    setSending(true);
    setError(null);
    try {
      if (mode === "image") setImageResult(await analyzeImage(file, zone));
      else setVideoSession((await analyzeVideo(file, zone)).session_id);
    } catch (e) {
      setError(e);
    } finally {
      setSending(false);
    }
  };

  return (
    <section>
      <div className="tabs">
        {[
          ["image", "Image", ImageIcon],
          ["video", "Vidéo", Video],
          ["webcam", "Webcam en direct", Webcam],
        ].map(([key, label, Icon]) => (
          <button key={key} className={mode === key ? "tab active" : "tab"} onClick={() => chooseMode(key)}>
            <Icon aria-hidden="true" /> {label}
          </button>
        ))}
      </div>

      {mode === "webcam" ? (
        <LiveView />
      ) : (
        <form className="card form-row" onSubmit={submit}>
          <label>
            Zone
            <select value={zone} onChange={(e) => setZoneId(e.target.value)} disabled={!zones.data}>
              {(zones.data ?? []).map((z) => (
                <option key={z.zone_id} value={z.zone_id}>
                  {z.name}
                </option>
              ))}
            </select>
          </label>
          <div className="field">
            <span className="field-label">{mode === "image" ? "Image" : "Vidéo"}</span>
            <label className={file ? "file-pick has-file" : "file-pick"}>
              <input
                key={mode}
                type="file"
                accept={mode === "image" ? ".jpg,.jpeg,.png" : ".mp4"}
                onChange={chooseFile}
              />
              <Upload aria-hidden="true" />
              <span className="file-name">{file ? file.name : `Choisir ${mode === "image" ? "une image" : "une vidéo"}`}</span>
              <small>{mode === "image" ? "JPG ou PNG" : "MP4"}</small>
            </label>
          </div>
          <button type="submit" disabled={!file || !zone || sending}>
            {sending ? "Envoi…" : "Analyser"}
          </button>
          {zoneRules && (
            <p className="muted form-note">
              EPI obligatoires : {zoneRules.required_ppe.map(ppeLabel).join(", ")} · seuil de confiance{" "}
              {zoneRules.conf_threshold} · alerte après {zoneRules.persistence_s} s (vidéo)
            </p>
          )}
        </form>
      )}

      <ErrorMessage error={error ?? zones.error} />
      {mode === "image" && preview && (
        <ImageResult preview={preview} result={imageResult} analysing={sending} zoneName={zoneRules?.name} />
      )}
      {mode === "video" && videoSession && <VideoProgress sessionId={videoSession} />}
    </section>
  );
}

function Summary({ summary }) {
  return (
    <div className="stats-grid">
      <StatCard label="Personnes" value={summary.n_persons} icon={UserRound} />
      <StatCard label="Conformes" value={summary.n_compliant} tone="ok" icon={CircleCheck} />
      <StatCard label="Non conformes" value={summary.n_non_compliant} tone="bad" icon={CircleX} />
      <StatCard label="Incertaines" value={summary.n_uncertain} tone="warn" icon={TriangleAlert} />
      <StatCard label="Alertes" value={summary.n_alerts} hint="en attente de validation" tone="orange" icon={BellRing} />
    </div>
  );
}

function AlertList({ alerts }) {
  if (!alerts.length) return <p className="muted">Aucune alerte : aucune non-conformité assez nette ou persistante.</p>;
  return (
    <>
      <ul className="plain-list">
        {alerts.map((a) => (
          <li key={a.alert_id}>
            <strong>Person {a.track_id}</strong> : {ppeLabel(a.ppe)} manquant · confiance {Math.round(a.confidence * 100)} %
            {a.video_time_s ? ` · à ${a.video_time_s.toFixed(1)} s` : ""}
          </li>
        ))}
      </ul>
      <p>
        Ces alertes sont <strong>en attente</strong> : à confirmer, rejeter ou corriger dans la page{" "}
        <Link to="/alertes?status=pending">Alertes</Link>.
      </p>
    </>
  );
}

function ImageResult({ preview, result, analysing, zoneName }) {
  const [size, setSize] = useState(null);
  const [takenAt] = useState(() => new Date().toLocaleString("fr-FR", { dateStyle: "short", timeStyle: "short" }));
  return (
    <div className="result-layout">
      <div className="card image-card">
        <div className="image-wrap camera">
          <span className="camera-tag">{zoneName} · {takenAt}</span>
          <img
            src={preview}
            alt="Image analysée"
            onLoad={(e) => setSize({ w: e.currentTarget.naturalWidth, h: e.currentTarget.naturalHeight })}
          />
          {result && size && (
            <svg className="overlay" viewBox={`0 0 ${size.w} ${size.h}`} preserveAspectRatio="none">
              {result.results.map((r) => {
                const [x1, y1, x2, y2] = r.bbox;
                const color = STATE_COLORS[r.state];
                const stroke = Math.max(2, size.w / 300);
                return (
                  <g key={r.track_id}>
                    <rect x={x1} y={y1} width={x2 - x1} height={y2 - y1} fill="none" stroke={color} strokeWidth={stroke} />
                    <text x={x1 + stroke} y={y1 + size.w / 45} fill={color} fontSize={size.w / 45} fontWeight="700">
                      Person {r.track_id}
                    </text>
                  </g>
                );
              })}
            </svg>
          )}
        </div>
        {analysing && <Loading text="Analyse en cours…" />}
        <div className="legend">
          <span><i className="dot dot-compliant" /> Conforme</span>
          <span><i className="dot dot-non_compliant" /> Non conforme</span>
          <span><i className="dot dot-uncertain" /> Incertain</span>
        </div>
      </div>
      {result && (
        <div className="card">
          <Summary summary={result.summary} />
          <h2>Personnes</h2>
          {result.results.length ? (
            <table>
              <thead>
                <tr>
                  <th>Personne</th>
                  <th>État</th>
                  <th>EPI</th>
                  <th>Explication</th>
                </tr>
              </thead>
              <tbody>
                {result.results.map((r) => (
                  <tr key={r.track_id}>
                    <td>Person {r.track_id}</td>
                    <td>
                      <StateBadge state={r.state} />
                    </td>
                    <td>
                      {r.ppe_missing.length > 0 && (
                        <div className="ppe-missing">Manquant : {r.ppe_missing.map(ppeLabel).join(", ")}</div>
                      )}
                      {r.ppe_uncertain.length > 0 && (
                        <div className="ppe-uncertain">Incertain : {r.ppe_uncertain.map(ppeLabel).join(", ")}</div>
                      )}
                      {r.ppe_missing.length + r.ppe_uncertain.length === 0 && "—"}
                    </td>
                    <td className="muted">{r.reason}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          ) : (
            <p className="muted">Aucune personne détectée.</p>
          )}
          <h2>Alertes</h2>
          <AlertList alerts={result.alerts} />
        </div>
      )}
    </div>
  );
}

function VideoProgress({ sessionId }) {
  const [job, setJob] = useState(null);
  const [error, setError] = useState(null);

  useEffect(() => {
    let cancelled = false;
    let timer;
    const poll = async () => {
      try {
        const data = await getAnalysis(sessionId);
        if (cancelled) return;
        setJob(data);
        if (data.status === "processing") timer = setTimeout(poll, POLL_MS);
      } catch (e) {
        if (!cancelled) setError(e);
      }
    };
    poll();
    return () => {
      cancelled = true;
      clearTimeout(timer);
    };
  }, [sessionId]);

  if (error) return <ErrorMessage error={error} />;
  if (!job) return <Loading text="Vidéo envoyée, démarrage de l'analyse…" />;
  return (
    <div className="card">
      {job.status === "processing" && (
        <>
          <p>Analyse en cours : {Math.round(job.progress * 100)} %</p>
          <progress value={job.progress} max="1" />
        </>
      )}
      {job.status === "failed" && <p className="message message-error">Analyse échouée : {job.error}</p>}
      {job.status === "done" && <p className="message message-ok">Analyse terminée.</p>}
      <Summary summary={job.summary} />
      <h2>Alertes</h2>
      <AlertList alerts={job.alerts} />
    </div>
  );
}
