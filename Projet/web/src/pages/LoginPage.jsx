import { Check, Eye, EyeOff, UserRound } from "lucide-react";
import { useState } from "react";
import { Navigate, useNavigate } from "react-router-dom";
import { useAuth } from "../auth/context";
import Logo from "../components/Logo";
import WorkerIllustration from "../components/WorkerIllustration";
import { ErrorMessage } from "../components/ui";
import { MENUS } from "../lib/menus";
import "./login.css";

// Connexion (docs/auth.md). Pas d'inscription : les comptes sont créés par l'administrateur.
export default function LoginPage() {
  const { user, login } = useAuth();
  const navigate = useNavigate();
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [showPassword, setShowPassword] = useState(false);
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
    <main className="auth">
      <div className="auth-card">
        <form className="auth-form" onSubmit={submit}>
          <div className="auth-logo-mobile"><Logo /></div>
          <h1>Bon retour</h1>
          <p className="auth-lead">Suivez le port des EPI sur vos zones.</p>

          <label className="auth-field">
            <span className="auth-label">Identifiant</span>
            <span className="auth-input">
              <input value={username} onChange={(e) => setUsername(e.target.value)} autoComplete="username"
                placeholder="ex. hse.dupont" required autoFocus />
              <UserRound aria-hidden="true" />
            </span>
          </label>
          <label className="auth-field">
            <span className="auth-label">Mot de passe</span>
            <span className="auth-input">
              <input type={showPassword ? "text" : "password"} value={password} onChange={(e) => setPassword(e.target.value)}
                autoComplete="current-password" placeholder="Votre mot de passe" required />
              <button type="button" className="auth-eye" onClick={() => setShowPassword((v) => !v)}
                aria-label={showPassword ? "Masquer le mot de passe" : "Afficher le mot de passe"} aria-pressed={showPassword}>
                {showPassword ? <EyeOff aria-hidden="true" /> : <Eye aria-hidden="true" />}
              </button>
            </span>
          </label>

          <ErrorMessage error={error} />
          <button type="submit" className="auth-submit" disabled={sending || !username.trim() || !password}>
            {sending ? <><span className="spinner" aria-hidden="true" /> Connexion…</> : "Se connecter"}
          </button>
          <p className="auth-foot">Pas de compte ? <strong>L'administrateur crée les accès.</strong></p>
        </form>

        <aside className="auth-visual" aria-hidden="true">
          <div className="auth-brand"><Logo /></div>
          <div className="auth-scene">
            <WorkerIllustration />
            <span className="auth-chip auth-chip-helmet"><i><Check /></i> Casque détecté <b>0,94</b></span>
            <span className="auth-chip auth-chip-vest"><i><Check /></i> Gilet haute visibilité</span>
            <div className="auth-stat">
              <svg viewBox="0 0 44 44"><circle cx="22" cy="22" r="17" /><circle cx="22" cy="22" r="17" className="v" /></svg>
              <div><b>Conforme</b><small>Zone chantier, casque et gilet</small></div>
            </div>
          </div>
        </aside>
      </div>
    </main>
  );
}
