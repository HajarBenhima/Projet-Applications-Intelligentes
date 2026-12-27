import { Navigate, Outlet, useOutletContext } from "react-router-dom";
import { useAuth } from "../auth/context";
import { MENUS } from "../lib/menus";

// Page réservée à un rôle : sinon retour à la connexion ou à la première page du rôle.
// Le serveur vérifie aussi chaque appel (401 / 403) : ceci ne sert qu'à l'affichage.
export default function RequireRole({ role }) {
  const { user } = useAuth();
  const context = useOutletContext(); // transmis tel quel aux pages (emplacement des filtres dans l'en-tête)
  if (!user) return <Navigate to="/connexion" replace />;
  if (role && user.role !== role) return <Navigate to={MENUS[user.role]?.[0]?.to ?? "/connexion"} replace />;
  return <Outlet context={context} />;
}
