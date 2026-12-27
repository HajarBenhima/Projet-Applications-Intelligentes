import { BellRing, LayoutDashboard, MapPinned, MessagesSquare, ScanLine, Users } from "lucide-react";

// Menus selon le rôle (CDC §2) : le responsable HSE analyse et valide ; l'administrateur gère
// les zones et les comptes, sans accès aux alertes. Le premier élément est la page d'accueil du rôle ;
// `group: "tools"` place l'élément dans le second groupe d'icônes de la barre latérale.
export const MENUS = {
  hse: [
    { to: "/dashboard", label: "Dashboard", icon: LayoutDashboard, subtitle: "Conformité au port des EPI" },
    { to: "/analyse", label: "Analyse", icon: ScanLine, subtitle: "Analyser une image ou une vidéo d'une zone" },
    { to: "/alertes", label: "Alertes", icon: BellRing, subtitle: "Vérifier et valider les alertes du système" },
    { to: "/assistant", label: "Assistant", icon: MessagesSquare, subtitle: "Questions sur les résultats et les règles de sécurité", group: "tools" },
  ],
  admin: [
    { to: "/zones", label: "Zones", icon: MapPinned, subtitle: "Zones et EPI obligatoires" },
    { to: "/utilisateurs", label: "Utilisateurs", icon: Users, subtitle: "Comptes et rôles" },
  ],
};
