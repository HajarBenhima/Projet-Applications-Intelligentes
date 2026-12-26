import { LogOut } from "lucide-react";
import { NavLink, Outlet, useLocation, useNavigate } from "react-router-dom";
import { useAuth } from "../auth/context";
import { ROLE_LABELS } from "../lib/labels";
import { MENUS } from "../lib/menus";
import Logo from "./Logo";

const today = () => new Date().toLocaleDateString("fr-FR", { weekday: "long", day: "numeric", month: "long", year: "numeric" });

export default function Layout() {
  const { user, logout } = useAuth();
  const navigate = useNavigate();
  const { pathname } = useLocation();
  const menu = MENUS[user.role] ?? [];
  const current = menu.find((item) => pathname.startsWith(item.to));

  const signOut = async () => {
    await logout();
    navigate("/connexion", { replace: true });
  };

  return (
    <div className="app">
      <header className="topbar">
        <div className="topbar-inner">
          <Logo />
          <nav className="menu">
            {menu.map(({ to, label, icon: Icon }) => (
              <NavLink key={to} to={to} className={({ isActive }) => (isActive ? "active" : "")}>
                <Icon aria-hidden="true" /> {label}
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
        </div>
      </header>
      <div className="main">
        <div className="page-header">
          <div>
            <p className="greeting">Bonjour, {user.username}</p>
            <p className="date">{today()}</p>
          </div>
          {current && <p className="page-subtitle">{current.subtitle}</p>}
        </div>
        <main className="content">
          <Outlet />
        </main>
      </div>
    </div>
  );
}
