import { Suspense, lazy } from "react";
import { Navigate, Route, Routes } from "react-router-dom";
import { useAuth } from "./auth/context";
import Layout from "./components/Layout";
import { MENUS } from "./lib/menus";
import RequireRole from "./components/RequireRole";
import { Loading } from "./components/ui";
import LoginPage from "./pages/LoginPage";

// Pages chargées à la première visite (le dashboard embarque la bibliothèque de graphiques).
const AlertsPage = lazy(() => import("./pages/AlertsPage"));
const AnalysisPage = lazy(() => import("./pages/AnalysisPage"));
const AssistantPage = lazy(() => import("./pages/AssistantPage"));
const DashboardPage = lazy(() => import("./pages/DashboardPage"));
const ProfilePage = lazy(() => import("./pages/ProfilePage"));
const UsersPage = lazy(() => import("./pages/UsersPage"));
const ZonesPage = lazy(() => import("./pages/ZonesPage"));

export default function App() {
  const { user, checked } = useAuth();
  if (!checked) return <div className="content"><Loading text="Connexion au serveur…" /></div>;
  const home = user ? MENUS[user.role]?.[0]?.to ?? "/connexion" : "/connexion";

  return (
    <Suspense fallback={<div className="content"><Loading /></div>}>
    <Routes>
      <Route path="/connexion" element={<LoginPage />} />
      <Route element={<RequireRole />}>
        <Route element={<Layout />}>
          <Route path="/profil" element={<ProfilePage />} />
          <Route element={<RequireRole role="hse" />}>
            <Route path="/analyse" element={<AnalysisPage />} />
            <Route path="/alertes" element={<AlertsPage />} />
            <Route path="/dashboard" element={<DashboardPage />} />
            <Route path="/assistant" element={<AssistantPage />} />
          </Route>
          <Route element={<RequireRole role="admin" />}>
            <Route path="/zones" element={<ZonesPage />} />
            <Route path="/utilisateurs" element={<UsersPage />} />
          </Route>
        </Route>
      </Route>
      <Route path="*" element={<Navigate to={home} replace />} />
    </Routes>
    </Suspense>
  );
}
