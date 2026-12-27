import { BellRing, KeyRound, LayoutDashboard, LogOut, MapPinned, MessagesSquare, Monitor, Moon, ScanLine, Sun, Users } from "lucide-react";
import { useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { useAuth } from "../auth/context";
import { ActivePill } from "../components/ui";
import { ROLE_LABELS } from "../lib/labels";
import { setThemePreference, useTheme } from "../lib/theme";

// Ce que chaque rôle peut faire (CDC §2, ADR 022) : l'administrateur n'a pas accès aux alertes.
const RIGHTS = [
  { icon: LayoutDashboard, label: "Dashboard", hint: "Taux de conformité, EPI manquants, zones", roles: ["hse"] },
  { icon: ScanLine, label: "Analyse", hint: "Image, vidéo et webcam en direct", roles: ["hse"] },
  { icon: BellRing, label: "Alertes", hint: "Image justificative, confirmation, rejet ou correction", roles: ["hse"] },
  { icon: MessagesSquare, label: "Assistant", hint: "Questions sur les résultats et les documents de sécurité", roles: ["hse"] },
  { icon: MapPinned, label: "Zones", hint: "EPI obligatoires, seuils et délais par zone", roles: ["admin"] },
  { icon: Users, label: "Utilisateurs", hint: "Création des comptes, rôles et mots de passe", roles: ["admin"] },
];
const THEMES = [
  ["light", "Clair", Sun],
  ["dark", "Sombre", Moon],
  ["system", "Système", Monitor],
];
const historyKey = (username) => `safety.assistant.v1.${username}`;

function storedConversations(username) {
  try {
    const list = JSON.parse(localStorage.getItem(historyKey(username)) ?? "[]");
    return Array.isArray(list) ? list.length : 0;
  } catch {
    return 0;
  }
}

// Profil du compte connecté. Le serveur n'expose que l'identifiant et le rôle (GET /api/auth/me) ;
// un mot de passe se change par un administrateur, depuis la page Utilisateurs.
export default function ProfilePage() {
  const { user, logout } = useAuth();
  const navigate = useNavigate();
  const { preference } = useTheme();
  const [count, setCount] = useState(() => storedConversations(user.username));
  const [confirm, setConfirm] = useState(false);
  const role = ROLE_LABELS[user.role] ?? user.role;

  const signOut = async () => {
    await logout();
    navigate("/connexion", { replace: true });
  };
  const clearHistory = () => {
    localStorage.removeItem(historyKey(user.username));
    setCount(0);
    setConfirm(false);
  };

  return (
    <section className="profile">
      <div className="card profile-id">
        <span className="profile-avatar" aria-hidden="true">{user.username.slice(0, 1).toUpperCase()}</span>
        <h2>{user.username}</h2>
        <span className="profile-role">{role}</span>
        <p className="profile-status"><ActivePill active on="Session ouverte" /></p>
        <button type="button" className="button-ghost profile-logout" onClick={signOut}>
          <LogOut aria-hidden="true" /> Se déconnecter
        </button>
      </div>

      <div className="profile-stack">
        <section className="card profile-section">
          <h2>Votre rôle</h2>
          <p>Les pages accessibles dépendent du rôle du compte, fixé par l'administrateur.</p>
          <ul className="rights">
            {RIGHTS.filter((r) => r.roles.includes(user.role)).map(({ icon: Icon, label, hint }) => (
              <li key={label}>
                <span className="pill pill-orange"><Icon aria-hidden="true" /></span>
                <div><strong>{label}</strong><small>{hint}</small></div>
              </li>
            ))}
          </ul>
          {user.role === "admin" && (
            <p className="msg-note">Les alertes et leurs images justificatives sont réservées aux responsables HSE.</p>
          )}
        </section>

        <section className="card profile-section">
          <h2>Préférences et sécurité</h2>
          <div className="setting">
            <div>
              <h3>Thème</h3>
              <p>« Système » suit le réglage clair ou sombre de votre appareil.</p>
            </div>
            <div className="segmented" role="radiogroup" aria-label="Thème">
              {THEMES.map(([value, label, Icon]) => (
                <button key={value} type="button" role="radio" aria-checked={preference === value} aria-pressed={preference === value}
                  onClick={() => setThemePreference(value)}>
                  <Icon aria-hidden="true" /> {label}
                </button>
              ))}
            </div>
          </div>
          <div className="setting">
            <div>
              <h3>Mot de passe</h3>
              <p>
                {user.role === "admin"
                  ? "Changez votre mot de passe depuis la liste des comptes (10 caractères minimum)."
                  : "Seul un administrateur peut changer le mot de passe d'un compte : contactez-le si besoin."}
              </p>
            </div>
            {user.role === "admin" && (
              <Link className="btn-link" to="/utilisateurs"><KeyRound aria-hidden="true" /> Changer le mot de passe</Link>
            )}
          </div>
          {user.role === "hse" && (
            <div className="setting">
              <div>
                <h3>Historique de l'assistant</h3>
                <p>
                  {count} conversation{count > 1 ? "s" : ""}, enregistrée{count > 1 ? "s" : ""} dans ce navigateur uniquement.
                </p>
              </div>
              {confirm ? (
                <div className="setting-confirm">
                  <button type="button" className="button-ghost" onClick={() => setConfirm(false)}>Annuler</button>
                  <button type="button" className="button-danger" onClick={clearHistory}>Tout effacer</button>
                </div>
              ) : (
                <button type="button" className="button-danger" disabled={count === 0} onClick={() => setConfirm(true)}>
                  Effacer l'historique
                </button>
              )}
            </div>
          )}
        </section>
      </div>
    </section>
  );
}
