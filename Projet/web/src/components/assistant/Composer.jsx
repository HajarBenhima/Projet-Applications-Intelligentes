import { ArrowUp, Check, ChevronDown } from "lucide-react";
import { forwardRef, useEffect, useImperativeHandle, useRef, useState } from "react";
import { SOURCES } from "./sources";

const MAX_HEIGHT = 220;

function SourceMenu({ source, onChange, disabled }) {
  const [open, setOpen] = useState(false);
  const ref = useRef(null);
  useEffect(() => {
    if (!open) return undefined;
    const close = (event) => !ref.current?.contains(event.target) && setOpen(false);
    const onKey = (event) => event.key === "Escape" && setOpen(false);
    document.addEventListener("mousedown", close);
    document.addEventListener("keydown", onKey);
    return () => {
      document.removeEventListener("mousedown", close);
      document.removeEventListener("keydown", onKey);
    };
  }, [open]);
  const Current = SOURCES[source].icon;
  return (
    <div className="source-menu" ref={ref}>
      <button type="button" className="source-trigger" aria-haspopup="menu" aria-expanded={open} disabled={disabled}
        onClick={() => setOpen((v) => !v)}>
        <Current aria-hidden="true" /> {SOURCES[source].label} <ChevronDown aria-hidden="true" className="chev" />
      </button>
      {open && (
        <div className="source-popover" role="menu" aria-label="Source des réponses">
          {Object.entries(SOURCES).map(([key, s]) => (
            <button key={key} type="button" role="menuitemradio" aria-checked={key === source} className="source-option"
              onClick={() => { onChange(key); setOpen(false); }}>
              <s.icon aria-hidden="true" />
              <span><strong>{s.label}</strong><small>{s.description}</small></span>
              {key === source && <Check aria-hidden="true" className="source-check" />}
            </button>
          ))}
        </div>
      )}
    </div>
  );
}

// Zone de saisie : hauteur automatique, Entrée pour envoyer, Maj+Entrée pour aller à la ligne.
const Composer = forwardRef(function Composer({ source, onSourceChange, onSend, busy, autoFocus }, outerRef) {
  const [text, setText] = useState("");
  const ref = useRef(null);
  const max = SOURCES[source].maxLength;
  const resize = () => {
    const el = ref.current;
    if (!el) return;
    el.style.height = "auto";
    el.style.height = `${Math.min(el.scrollHeight, MAX_HEIGHT)}px`;
    el.style.overflowY = el.scrollHeight > MAX_HEIGHT ? "auto" : "hidden";
  };
  useImperativeHandle(outerRef, () => ({
    focus: () => ref.current?.focus(),
    fill: (value) => {
      setText(value);
      requestAnimationFrame(() => { resize(); ref.current?.focus(); });
    },
  }));

  useEffect(resize, [text]);
  useEffect(() => { if (autoFocus) ref.current?.focus(); }, [autoFocus]);

  const canSend = text.trim().length > 0 && text.length <= max && !busy;
  const submit = () => {
    if (!canSend) return;
    if (onSend(text)) setText("");
  };

  return (
    <form className={busy ? "composer is-busy" : "composer"} onSubmit={(e) => { e.preventDefault(); submit(); }}>
      <textarea ref={ref} rows={1} value={text} placeholder={SOURCES[source].placeholder} aria-label="Votre question"
        onChange={(e) => setText(e.target.value)}
        onKeyDown={(e) => {
          if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing) {
            e.preventDefault();
            submit();
          }
        }} />
      <div className="composer-bar">
        <SourceMenu source={source} onChange={onSourceChange} disabled={busy} />
        <div className="composer-right">
          {text.length > max * 0.8 && (
            <span className={text.length > max ? "composer-count is-over" : "composer-count"}>{text.length} / {max}</span>
          )}
          <button type="submit" className="send" disabled={!canSend} aria-label={busy ? "Réponse en cours" : "Envoyer"}>
            {busy ? <span className="spinner" aria-hidden="true" /> : <ArrowUp aria-hidden="true" />}
          </button>
        </div>
      </div>
    </form>
  );
});

export default Composer;
