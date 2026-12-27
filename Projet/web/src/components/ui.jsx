import { ImageOff, X } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { evidenceUrl } from "../api/client";
import { STATUS_LABELS, STATE_LABELS } from "../lib/labels";

export function ErrorMessage({ error }) {
  if (!error) return null;
  return <p className="message message-error">{error.message ?? String(error)}</p>;
}

export function Loading({ text = "Chargement…" }) {
  return (
    <p className="loading">
      <span className="spinner" aria-hidden="true" /> {text}
    </p>
  );
}

export function StatusBadge({ status }) {
  return <span className={`badge badge-${status}`}>{STATUS_LABELS[status] ?? status}</span>;
}

export function StateBadge({ state }) {
  return <span className={`badge badge-${state}`}>{STATE_LABELS[state] ?? state}</span>;
}

// Chiffre clé avec icône dans une pastille (tone : ok, bad, warn, orange, blue).
export function StatCard({ label, value, hint, tone = "blue", icon: Icon }) {
  return (
    <div className="stat-card">
      {Icon && <span className={`pill pill-${tone}`}><Icon aria-hidden="true" /></span>}
      <div>
        <div className="stat-label">{label}</div>
        <div className="stat-value">{value}</div>
        {hint && <div className="stat-hint">{hint}</div>}
      </div>
    </div>
  );
}

// Taux en anneau (0 à 1, ou null sans données). tone : ok, bad, warn ou brand (dégradé orange).
export function Ring({ rate, label, tone = "ok", size = 132 }) {
  const r = 52;
  const c = 2 * Math.PI * r;
  const value = rate ?? 0;
  return (
    <div className="ring" style={{ width: size }}>
      <svg viewBox="0 0 120 120" width={size} height={size} role="img"
        aria-label={`${label} : ${rate === null || rate === undefined ? "aucune donnée" : `${Math.round(value * 100)} %`}`}>
        <defs>
          <linearGradient id="ring-brand" x1="0" y1="0" x2="1" y2="1">
            <stop offset="0" stopColor="#ffb547" /><stop offset="0.6" stopColor="#ff7a1a" /><stop offset="1" stopColor="#ff5a5f" />
          </linearGradient>
        </defs>
        <circle cx="60" cy="60" r={r} className="ring-track" />
        <circle cx="60" cy="60" r={r} className={`ring-value ring-${tone}`} strokeDasharray={`${c * value} ${c}`}
          transform="rotate(-90 60 60)" />
        <text x="60" y="58" textAnchor="middle" className="ring-text">
          {rate === null || rate === undefined ? "—" : `${Math.round(value * 100)} %`}
        </text>
        <text x="60" y="78" textAnchor="middle" className="ring-sub">{label}</text>
      </svg>
    </div>
  );
}

// Petit anneau de taux (cartes de zone).
export function MiniRing({ rate }) {
  const r = 26;
  const c = 2 * Math.PI * r;
  const known = rate !== null && rate !== undefined;
  return (
    <div className="mini-ring" role="img" aria-label={known ? `${Math.round(rate * 100)} % de conformité` : "aucune donnée"}>
      <svg viewBox="0 0 64 64">
        <defs>
          <linearGradient id="mini-brand" x1="0" y1="0" x2="1" y2="1">
            <stop offset="0" stopColor="#ffb547" /><stop offset="1" stopColor="#ff5a5f" />
          </linearGradient>
        </defs>
        <circle cx="32" cy="32" r={r} className="mini-track" />
        {known && <circle cx="32" cy="32" r={r} stroke="url(#mini-brand)" strokeDasharray={`${c * rate} 999`} />}
      </svg>
      <b>{known ? `${Math.round(rate * 100)} %` : "—"}</b>
    </div>
  );
}

// Vignette d'image justificative. Si l'image n'est plus disponible (supprimée, durée de conservation
// dépassée), une pastille neutre remplace l'icône d'image cassée du navigateur.
export function EvidenceThumb({ alertId, available = true, className = "thumb", alt = "" }) {
  const [failed, setFailed] = useState(false);
  if (!available || failed) {
    return (
      <span className={`${className} thumb-empty`} title="Image non disponible">
        <ImageOff aria-hidden="true" />
      </span>
    );
  }
  return <img className={className} src={evidenceUrl(alertId)} alt={alt} loading="lazy" onError={() => setFailed(true)} />;
}

// État actif / inactif (zones, comptes).
export function ActivePill({ active, on = "Active", off = "Inactive" }) {
  return <span className={`state-pill ${active ? "is-on" : "is-off"}`}>{active ? on : off}</span>;
}

// Bouton icône avec info-bulle (data-tip) et libellé accessible.
export function IconButton({ label, icon: Icon, className = "", tipSide, ...props }) {
  return (
    <button type="button" className={`ibtn ${className}`} aria-label={label} data-tip={label} data-tip-side={tipSide} {...props}>
      <Icon aria-hidden="true" />
    </button>
  );
}

// Fenêtre modale : Échap ou clic sur le fond la ferment ; le focus va au premier champ.
export function Modal({ title, onClose, children, footer }) {
  const ref = useRef(null);
  useEffect(() => {
    const previous = document.activeElement;
    ref.current?.querySelector("button, input, select, textarea, [tabindex]")?.focus();
    const onKey = (event) => event.key === "Escape" && onClose();
    window.addEventListener("keydown", onKey);
    return () => {
      window.removeEventListener("keydown", onKey);
      previous?.focus?.();
    };
  }, [onClose]);
  return (
    <div className="modal-scrim" onMouseDown={(e) => e.target === e.currentTarget && onClose()}>
      <div className="modal" role="dialog" aria-modal="true" aria-labelledby="modal-title" ref={ref}>
        <div className="modal-head">
          <h2 id="modal-title">{title}</h2>
          <IconButton label="Fermer" icon={X} onClick={onClose} />
        </div>
        <div className="modal-body">{children}</div>
        {footer && <div className="modal-foot">{footer}</div>}
      </div>
    </div>
  );
}
