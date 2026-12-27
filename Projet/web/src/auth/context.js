import { createContext, useContext } from "react";

export const AuthContext = createContext(null);

// Compte connecté ({id, username, role} ou null) et actions de connexion.
export const useAuth = () => useContext(AuthContext);
