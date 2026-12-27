import { Check, Copy, HardHat, Pencil, RefreshCw, TriangleAlert } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { PPE_LABELS } from "../../lib/labels";
import { IconButton } from "../ui";
import DataView from "./DataView";
import Markdown from "./Markdown";
import { SOURCES, answerAsText } from "./sources";

const time = (at) => new Date(at).toLocaleTimeString("fr-FR", { hour: "2-digit", minute: "2-digit" });
const seconds = (s) => (s < 10 ? s.toFixed(1) : String(Math.round(s))).replace(".", ",");

function CopyButton({ text }) {
  const [copied, setCopied] = useState(false);
  const copy = async () => {
    await navigator.clipboard.writeText(text);
    setCopied(true);
    setTimeout(() => setCopied(false), 1600);
  };
  return <IconButton label={copied ? "Copié" : "Copier"} icon={copied ? Check : Copy} onClick={copy} className={copied ? "is-done" : ""} />;
}

function Avatar() {
  return <span className="msg-avatar" aria-hidden="true"><HardHat /></span>;
}

export function UserMessage({ message, canEdit, onEdit, animate }) {
  const [editing, setEditing] = useState(false);
  const [draft, setDraft] = useState(message.text);
  const ref = useRef(null);
  useEffect(() => {
    if (!editing || !ref.current) return;
    ref.current.focus();
    ref.current.style.height = "auto";
    ref.current.style.height = `${ref.current.scrollHeight}px`;
  }, [editing]);

  if (editing) {
    const submit = () => {
      setEditing(false);
      if (draft.trim() && draft.trim() !== message.text) onEdit(draft);
    };
    return (
      <div className="msg msg-user is-editing">
        <div className="msg-edit">
          <textarea ref={ref} value={draft} rows={1} maxLength={SOURCES[message.source].maxLength}
            aria-label="Modifier la question"
            onChange={(e) => {
              setDraft(e.target.value);
              e.target.style.height = "auto";
              e.target.style.height = `${e.target.scrollHeight}px`;
            }}
            onKeyDown={(e) => {
              if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing) { e.preventDefault(); submit(); }
              if (e.key === "Escape") { setEditing(false); setDraft(message.text); }
            }} />
          <div className="msg-edit-actions">
            <button type="button" className="button-ghost" onClick={() => { setEditing(false); setDraft(message.text); }}>Annuler</button>
            <button type="button" onClick={submit} disabled={!draft.trim()}>Envoyer</button>
          </div>
        </div>
      </div>
    );
  }

  return (
    <div className={`msg msg-user${animate ? " is-new" : ""}`}>
      <div className="msg-bubble">{message.text}</div>
      <div className="msg-actions">
        <span className="msg-time">{time(message.at)}</span>
        <CopyButton text={message.text} />
        {canEdit && <IconButton label="Modifier" icon={Pencil} onClick={() => { setDraft(message.text); setEditing(true); }} />}
      </div>
    </div>
  );
}

function Sources({ sources, highlight }) {
  return (
    <ol className="msg-sources">
      {sources.map((s, i) => (
        <li key={i} id={undefined} className={highlight === i + 1 ? "is-highlight" : ""}>
          <span className="msg-source-n">{i + 1}</span>
          <div>
            <strong>{s.document}</strong> <span className="muted">· page {s.page}</span>
            <p>« {s.excerpt} »</p>
          </div>
        </li>
      ))}
    </ol>
  );
}

function DataMeta({ a }) {
  const f = a.filters;
  if (!a.understood || !f) return null;
  const items = [a.intent_label, f.period_label, f.zone_name, f.ppe && PPE_LABELS[f.ppe]].filter(Boolean);
  return (
    <div className="msg-meta" aria-label="Requête utilisée">
      {items.map((item) => <span key={item}>{item}</span>)}
    </div>
  );
}

// Qui a rédigé la réponse : utile pour savoir si le chiffre vient du code ou du modèle de langage.
function origin(source, a) {
  if (source === "data") {
    if (!a.understood || !a.data) return null;
    return a.phrased_by === "llm" ? "Rédigée par le modèle local" : "Calculée sans le modèle de langage";
  }
  return a.answer.startsWith("Le modèle de langage n'est pas disponible") ? "Extraits des documents (mode de secours)" : null;
}

export function AssistantMessage({ message, isLast, onRegenerate, busy, animate }) {
  const [highlight, setHighlight] = useState(null);
  const listRef = useRef(null);
  const { source, answer: a } = message;
  const cite = (n) => {
    setHighlight(n);
    listRef.current?.querySelectorAll("li")[n - 1]?.scrollIntoView({ block: "nearest", behavior: "smooth" });
    setTimeout(() => setHighlight(null), 1800);
  };
  const by = origin(source, a);

  return (
    <div className={`msg msg-assistant${animate ? " is-new" : ""}`}>
      <Avatar />
      <div className="msg-body">
        <div className="msg-from">{SOURCES[source].label}</div>
        <Markdown text={a.answer} sources={source === "knowledge" ? a.sources : []} onCite={cite} />
        {source === "data" && <DataMeta a={a} />}
        {source === "data" && a.fallback_reason && (
          <p className="msg-note">Réponse calculée sans le modèle de langage ({a.fallback_reason}).</p>
        )}
        {source === "data" && a.data && <DataView data={a.data} />}
        {source === "knowledge" && a.sources.length > 0 && <div ref={listRef}><Sources sources={a.sources} highlight={highlight} /></div>}
        {source === "knowledge" && !a.found && (
          <p className="msg-note">Information absente des documents indexés : aucune réponse inventée.</p>
        )}
        <div className="msg-actions">
          <CopyButton text={answerAsText(source, a)} />
          {isLast && <IconButton label="Régénérer" icon={RefreshCw} onClick={onRegenerate} disabled={busy} />}
          <span className="msg-time">
            {time(message.at)} · {seconds(message.seconds)} s{by && ` · ${by}`}
          </span>
        </div>
      </div>
    </div>
  );
}

export function ErrorRow({ message, isLast, onRetry, busy }) {
  return (
    <div className="msg msg-assistant is-error">
      <span className="msg-avatar is-error" aria-hidden="true"><TriangleAlert /></span>
      <div className="msg-body">
        <div className="msg-from">{SOURCES[message.source].label}</div>
        <p className="msg-error-text">La réponse n'a pas pu être obtenue : {message.text}</p>
        {isLast && (
          <button type="button" className="button-ghost msg-retry" onClick={onRetry} disabled={busy}>
            <RefreshCw aria-hidden="true" /> Réessayer
          </button>
        )}
      </div>
    </div>
  );
}

// Pas de streaming côté serveur : on affiche honnêtement l'attente et le temps écoulé.
export function Thinking({ pending }) {
  const [now, setNow] = useState(() => Date.now());
  useEffect(() => {
    const timer = setInterval(() => setNow(Date.now()), 1000);
    return () => clearInterval(timer);
  }, []);
  const elapsed = Math.max(0, Math.round((now - pending.startedAt) / 1000));
  return (
    <div className="msg msg-assistant is-new" aria-live="polite">
      <Avatar />
      <div className="msg-body">
        <div className="msg-from">{SOURCES[pending.source].label}</div>
        <div className="thinking">
          <span className="thinking-dots" aria-hidden="true"><i /><i /><i /></span>
          {SOURCES[pending.source].thinking}… <span className="muted">{elapsed} s</span>
        </div>
        {elapsed >= 6 && <p className="msg-note">Le modèle local tourne sur ce poste : une réponse prend souvent 30 à 40 secondes.</p>}
      </div>
    </div>
  );
}
