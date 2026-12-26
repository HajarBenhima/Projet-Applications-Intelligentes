import { BellRing, LayoutDashboard, ScanLine } from "lucide-react";
import { useState } from "react";
import { Navigate, useNavigate } from "react-router-dom";
import { useAuth } from "../auth/context";
import Logo from "../components/Logo";
import { ErrorMessage } from "../components/ui";
import { MENUS } from "../lib/menus";

const FEATURES = [
  [ScanLine, "Détection du casque et du gilet", "Image, vidéo ou webcam, selon les règles de chaque zone"],
  [BellRing, "Alertes vérifiées par le responsable HSE", "Image justificative, confirmation, rejet ou correction"],
  [LayoutDashboard, "Dashboard et assistant", "Taux de conformité, EPI manquants, questions en langage naturel"],
];

// Casque de chantier dessiné (aucune photo : pas de droits d'image).
function HelmetIllustration() {
  return (
    <svg className="login-illustration" viewBox="0 0 240 160" aria-hidden="true">
      <ellipse cx="120" cy="140" rx="92" ry="10" fill="#f6d9c4" />
      <path d="M38 118c0-46 36-82 82-82s82 36 82 82z" fill="#f26b1d" />
      <path d="M104 38h32v80h-32z" fill="#e05a10" />
      <path d="M58 118c4-30 22-54 46-64" stroke="#ff9a5c" strokeWidth="6" fill="none" strokeLinecap="round" />
      <rect x="22" y="112" width="196" height="16" rx="8" fill="#d9540c" />
      <rect x="96" y="70" width="48" height="16" rx="4" fill="#fff" opacity="0.9" />
      <path d="M104 78l8 6 16-12" stroke="#16a34a" strokeWidth="4" fill="none" strokeLinecap="round" strokeLinejoin="round" />
    </svg>
  );
}

export default function LoginPage() {
  const { user, login } = useAuth();
  const navigate = useNavigate();
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState(null);
  const [sending, setSending] = useState(false);

  if (user) return <Navigate to={MENUS[user.role]?.[0]?.to ?? "/"} replace />;

  const submit = async (event) => {
    event.preventDefault();
    setSending(true);
    setError(null);
    try {
      const me = await login(username.trim(), password);
      navigate(MENUS[me.role]?.[0]?.to ?? "/", { replace: true });
    } catch (e) {
      setError(e);
      setPassword("");
    } finally {
      setSending(false);
    }
  };

  return (
    <div className="login-page">
      <section className="login-visual">
        <Logo size="lg" />
        <h1>Surveillance intelligente du port des EPI</h1>
        <HelmetIllustration />
        <ul className="features">
          {FEATURES.map(([Icon, title, text]) => (
            <li key={title}>
              <span className="pill pill-orange"><Icon aria-hidden="true" /></span>
              <div><strong>{title}</strong><p>{text}</p></div>
            </li>
          ))}
        </ul>
      </section>
      <section className="login-form-side">
        <form className="login-card" onSubmit={submit}>
          <h2>Connexion</h2>
          <p className="muted">Accès réservé aux responsables HSE et aux administrateurs.</p>
          <label>
            Identifiant
            <input value={username} onChange={(e) => setUsername(e.target.value)} autoComplete="username" required autoFocus />
          </label>
          <label>
            Mot de passe
            <input type="password" value={password} onChange={(e) => setPassword(e.target.value)}
              autoComplete="current-password" required />
          </label>
          <ErrorMessage error={error} />
          <button type="submit" disabled={sending}>{sending ? "Connexion…" : "Se connecter"}</button>
        </form>
      </section>
    </div>
  );
}
