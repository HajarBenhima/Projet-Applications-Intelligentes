import { LogOut, Moon, Sun } from "lucide-react";
import { useEffect, useState } from "react";
import { NavLink, Outlet, useLocation, useNavigate } from "react-router-dom";
import { listAlerts } from "../api/client";
import { useAuth } from "../auth/context";
import { ROLE_LABELS } from "../lib/labels";
import { MENUS } from "../lib/menus";
import { setThemePreference, useTheme } from "../lib/theme";
import Logo from "./Logo";

const today = () => new Date().toLocaleDateString("fr-FR", { weekday: "long", day: "numeric", month: "long", year: "numeric" });

const PROFILE_PAGE = { label: "Mon profil", subtitle: "Compte, préférences et sécurité" };

// Nombre d'alertes en attente, affiché à côté de « Alertes » (rechargé à chaque changement de page).
function usePendingCount(enabled, pathname) {
  const [count, setCount] = useState(null);
  useEffect(() => {
    if (!enabled) return undefined;
    let cancelled = false;
    listAlerts({ status: "pending", page_size: 1 }).then(
      (page) => !cancelled && setCount(page.total),
      () => !cancelled && setCount(null),
    );
    return () => {
      cancelled = true;
    };
  }, [enabled, pathname]);
  return count;
}

export default function Layout() {
  const { user, logout } = useAuth();
  const navigate = useNavigate();
  const { pathname } = useLocation();
  const menu = MENUS[user.role] ?? [];
  const current = pathname.startsWith("/profil") ? PROFILE_PAGE : menu.find((item) => pathname.startsWith(item.to));
  const pending = usePendingCount(user.role === "hse", pathname);
  const { theme } = useTheme();
  // L'assistant occupe tout l'écran : le menu devient une colonne d'icônes et l'en-tête de page disparaît.
  const focus = pathname.startsWith("/assistant");
  // Emplacement à droite de l'en-tête : une page peut y placer ses filtres (le dashboard le fait).
  const [actionsEl, setActionsEl] = useState(null);
  const ownActions = pathname.startsWith("/dashboard");
  const ThemeIcon = theme === "dark" ? Sun : Moon;
  const themeLabel = theme === "dark" ? "Thème clair" : "Thème sombre";
  const toggleTheme = () => setThemePreference(theme === "dark" ? "light" : "dark");

  const signOut = async () => {
    await logout();
    navigate("/connexion", { replace: true });
  };

  return (
    <div className={focus ? "app is-focus" : "app"}>
      <aside className="sidebar">
        <Logo />
        <nav className="menu" aria-label="Menu principal">
          {[menu.filter((item) => !item.group), menu.filter((item) => item.group === "tools")].filter((items) => items.length).map((items, g) => (
            <div className={g === 0 ? "menu-group" : "menu-group menu-group-tools"} key={g}>
              {items.map(({ to, label, icon: Icon }) => (
                <NavLink key={to} to={to} className={({ isActive }) => (isActive ? "active" : "")} data-tip={label} data-tip-side="right">
                  <Icon aria-hidden="true" /> <span className="menu-label">{label}</span>
                  {to === "/alertes" && pending > 0 && (
                    <span className="menu-count" aria-label={`${pending} en attente`}>{pending}</span>
                  )}
                </NavLink>
              ))}
            </div>
          ))}
        </nav>
        <div className="account">
          <button type="button" className="account-action account-theme" onClick={toggleTheme} aria-label={themeLabel}
            data-tip={themeLabel} data-tip-side="right">
            <ThemeIcon aria-hidden="true" />
          </button>
          <button type="button" className="account-action" onClick={signOut} aria-label="Déconnexion" data-tip="Déconnexion" data-tip-side="right">
            <LogOut aria-hidden="true" />
          </button>
          <NavLink to="/profil" className={({ isActive }) => (isActive ? "avatar active" : "avatar")}
            aria-label={`Mon profil : ${user.username}, ${ROLE_LABELS[user.role] ?? user.role}`} data-tip="Mon profil" data-tip-side="right">
            {user.username.slice(0, 1).toUpperCase()}
          </NavLink>
        </div>
      </aside>
      <div className="main">
        {!focus && <header className="page-header">
          <div>
            <h1>{current?.label ?? "Safety"}</h1>
            {current && <p className="page-subtitle">{current.subtitle}</p>}
          </div>
          {ownActions ? <div className="page-actions" ref={setActionsEl} /> : <p className="date">{today()}</p>}
        </header>}
        <main className="content">
          <Outlet context={{ actionsEl: ownActions ? actionsEl : null }} />
        </main>
      </div>
    </div>
  );
}
