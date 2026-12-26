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

// Taux en anneau (0 à 1, ou null sans données).
export function Ring({ rate, label, tone = "ok", size = 132 }) {
  const r = 52;
  const c = 2 * Math.PI * r;
  const value = rate ?? 0;
  return (
    <div className="ring" style={{ width: size }}>
      <svg viewBox="0 0 120 120" width={size} height={size} role="img"
        aria-label={`${label} : ${rate === null || rate === undefined ? "aucune donnée" : `${Math.round(value * 100)} %`}`}>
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
