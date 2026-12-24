// Client de l'API Safety.
// Les appels passent par le proxy de Vite (vite.config.js) : même adresse que la page,
// donc le cookie de connexion (httpOnly) est envoyé automatiquement (docs/auth.md).
// VITE_API_URL ne sert que si l'API est servie depuis une autre adresse.
const API_URL = (import.meta.env.VITE_API_URL ?? "").replace(/\/$/, "");

export class ApiError extends Error {
  constructor(status, message) {
    super(message);
    this.status = status; // 401 : non connecté · 403 : rôle insuffisant · 422 : données invalides
  }
}

export async function apiRequest(path, { method = "GET", body } = {}) {
  const response = await fetch(`${API_URL}${path}`, {
    method,
    credentials: "include",
    headers: body === undefined ? undefined : { "Content-Type": "application/json" },
    body: body === undefined ? undefined : JSON.stringify(body),
  });
  if (!response.ok) {
    let message = `${response.status} ${response.statusText}`;
    try {
      const data = await response.json();
      if (typeof data.detail === "string") message = data.detail;
    } catch {
      // réponse sans JSON : on garde le statut HTTP
    }
    throw new ApiError(response.status, message);
  }
  return response.status === 204 ? null : response.json();
}

export const apiGet = (path) => apiRequest(path);

export const getHealth = () => apiGet("/health");

// Authentification (docs/auth.md)
export const login = (username, password) =>
  apiRequest("/api/auth/login", { method: "POST", body: { username, password } });
export const logout = () => apiRequest("/api/auth/logout", { method: "POST" });
export const getMe = () => apiGet("/api/auth/me");
