import { Check, ChevronRight, Copy, FileText, Pencil, RefreshCw, Table2, TriangleAlert } from "lucide-react";
import { useEffect, useId, useRef, useState } from "react";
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

// « OSHA_3151_PPE_2023.pdf » devient « OSHA 3151 PPE 2023 » : plus lisible dans une pastille.
const docName = (document) => document.replace(/\.pdf$/i, "").replace(/[_-]+/g, " ");

// Sources repliées en pastilles ; l'extrait s'ouvre au clic (ou depuis un renvoi [n] du texte).
function Sources({ sources, open, onToggle }) {
  const current = open ? sources[open - 1] : null;
  return (
    <div className="msg-sources">
      <div className="msg-source-chips" role="list" aria-label="Sources">
        {sources.map((s, i) => (
          <button key={i} type="button" role="listitem" className={open === i + 1 ? "source-chip is-open" : "source-chip"}
            aria-expanded={open === i + 1} onClick={() => onToggle(open === i + 1 ? null : i + 1)}>
            <span className="source-chip-n">{i + 1}</span>
            <span className="source-chip-doc">{docName(s.document)}</span>
            <span className="source-chip-page">p.{"\u00a0"}{s.page}</span>
          </button>
        ))}
      </div>
      {current && (
        <figure className="source-excerpt" key={open}>
          <blockquote>{current.excerpt}</blockquote>
          <figcaption><FileText aria-hidden="true" /> {current.document}, page {current.page}</figcaption>
        </figure>
      )}
    </div>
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
  const [open, setOpen] = useState(null);
  const [dataOpen, setDataOpen] = useState(false);
  const dataId = useId();
  const { source, answer: a } = message;
  const by = origin(source, a);
  const details = [SOURCES[source].label, `${seconds(message.seconds)} s`, by].filter(Boolean).join(" · ");

  return (
    <div className={`msg msg-assistant${isLast ? " is-last" : ""}${animate ? " is-new" : ""}`}>
      <Markdown text={a.answer} sources={source === "knowledge" ? a.sources : []} onCite={setOpen} />
      {source === "data" && a.fallback_reason && (
        <p className="msg-note">Réponse calculée sans le modèle de langage ({a.fallback_reason}).</p>
      )}
      {source === "knowledge" && !a.found && (
        <p className="msg-note">Information absente des documents indexés : aucune réponse inventée.</p>
      )}
      {source === "data" && (a.data || a.understood) && (
        <div className="msg-extras">
          <DataMeta a={a} />
          {a.data && (
            <button type="button" className={dataOpen ? "data-toggle is-open" : "data-toggle"} aria-expanded={dataOpen}
              aria-controls={dataId} onClick={() => setDataOpen((v) => !v)}>
              <Table2 aria-hidden="true" /> Données utilisées <ChevronRight aria-hidden="true" className="chev" />
            </button>
          )}
        </div>
      )}
      {source === "data" && a.data && dataOpen && <DataView data={a.data} id={dataId} />}
      {source === "knowledge" && a.sources.length > 0 && <Sources sources={a.sources} open={open} onToggle={setOpen} />}
      <div className="msg-actions">
        <CopyButton text={answerAsText(source, a)} />
        {isLast && <IconButton label="Régénérer" icon={RefreshCw} onClick={onRegenerate} disabled={busy} />}
        <span className="msg-time" title={new Date(message.at).toLocaleString("fr-FR")}>{time(message.at)} · {details}</span>
      </div>
    </div>
  );
}

export function ErrorRow({ message, isLast, onRetry, busy }) {
  return (
    <div className="msg msg-assistant is-error">
      <div className="msg-error">
        <TriangleAlert aria-hidden="true" />
        <p>La réponse n'a pas pu être obtenue : {message.text}</p>
      </div>
      {isLast && (
        <button type="button" className="button-ghost msg-retry" onClick={onRetry} disabled={busy}>
          <RefreshCw aria-hidden="true" /> Réessayer
        </button>
      )}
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
    <div className="msg msg-assistant is-thinking is-new" aria-live="polite">
      <div className="thinking">
        <span className="thinking-dots" aria-hidden="true"><i /><i /><i /></span>
        <span>{SOURCES[pending.source].thinking}…</span> <span className="thinking-time">{elapsed} s</span>
      </div>
      {elapsed >= 6 && <p className="msg-note">Le modèle local tourne sur ce poste : une réponse prend souvent 30 à 40 secondes.</p>}
    </div>
  );
}
