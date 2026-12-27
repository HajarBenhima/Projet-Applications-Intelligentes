import { LogOut } from "lucide-react";
import { useEffect, useState } from "react";
import { NavLink, Outlet, useLocation, useNavigate } from "react-router-dom";
import { listAlerts } from "../api/client";
import { useAuth } from "../auth/context";
import { ROLE_LABELS } from "../lib/labels";
import { MENUS } from "../lib/menus";
import Logo from "./Logo";

const today = () => new Date().toLocaleDateString("fr-FR", { weekday: "long", day: "numeric", month: "long", year: "numeric" });
const MENU_TITLES = { hse: "Espace HSE", admin: "Administration" };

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
  const current = menu.find((item) => pathname.startsWith(item.to));
  const pending = usePendingCount(user.role === "hse", pathname);

  const signOut = async () => {
    await logout();
    navigate("/connexion", { replace: true });
  };

  return (
    <div className="app">
      <aside className="sidebar">
        <Logo />
        <nav className="menu" aria-label="Menu principal">
          <p className="menu-title">{MENU_TITLES[user.role]}</p>
          {menu.map(({ to, label, icon: Icon }) => (
            <NavLink key={to} to={to} className={({ isActive }) => (isActive ? "active" : "")}>
              <Icon aria-hidden="true" /> {label}
              {to === "/alertes" && pending > 0 && (
                <span className="menu-count" aria-label={`${pending} en attente`}>{pending}</span>
              )}
            </NavLink>
          ))}
        </nav>
        <div className="account">
          <span className="avatar" aria-hidden="true">{user.username.slice(0, 1).toUpperCase()}</span>
          <div className="account-name">
            <strong>{user.username}</strong>
            <small>{ROLE_LABELS[user.role] ?? user.role}</small>
          </div>
          <button className="icon-button" onClick={signOut} title="Déconnexion" aria-label="Déconnexion">
            <LogOut />
          </button>
        </div>
      </aside>
      <div className="main">
        <header className="page-header">
          <div>
            <h1>{current?.label ?? "Safety"}</h1>
            {current && <p className="page-subtitle">{current.subtitle}</p>}
          </div>
          <p className="date">{today()}</p>
        </header>
        <main className="content">
          <Outlet />
        </main>
      </div>
    </div>
  );
}
