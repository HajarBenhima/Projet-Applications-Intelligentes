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

// Message lisible pour les erreurs de validation de FastAPI (liste d'erreurs Pydantic).
function detailMessage(detail) {
  if (typeof detail === "string") return detail;
  if (Array.isArray(detail)) {
    return detail
      .map((e) => `${(e.loc ?? []).filter((p) => p !== "body").join(".")} : ${e.msg}`)
      .join(" · ");
  }
  return null;
}

export async function apiRequest(path, { method = "GET", body } = {}) {
  const isForm = body instanceof FormData;
  const response = await fetch(`${API_URL}${path}`, {
    method,
    credentials: "include",
    headers: body === undefined || isForm ? undefined : { "Content-Type": "application/json" },
    body: body === undefined ? undefined : isForm ? body : JSON.stringify(body),
  });
  if (!response.ok) {
    let message = `${response.status} ${response.statusText}`;
    try {
      const data = await response.json();
      message = detailMessage(data.detail) ?? message;
    } catch {
      // réponse sans JSON : on garde le statut HTTP
    }
    if (response.status === 503 && message.startsWith("503")) {
      message = "Base de données indisponible : vérifiez que PostgreSQL (Docker) est lancé.";
    }
    throw new ApiError(response.status, message);
  }
  return response.status === 204 ? null : response.json();
}

// Paramètres d'URL : les valeurs vides sont ignorées.
export function toQuery(params = {}) {
  const query = new URLSearchParams();
  Object.entries(params).forEach(([key, value]) => {
    if (value !== null && value !== undefined && value !== "") query.append(key, value);
  });
  const text = query.toString();
  return text ? `?${text}` : "";
}

export const apiGet = (path) => apiRequest(path);
const post = (path, body) => apiRequest(path, { method: "POST", body });

export const getHealth = () => apiGet("/health");

// Authentification (docs/auth.md)
export const login = (username, password) => post("/api/auth/login", { username, password });
export const logout = () => post("/api/auth/logout");
export const getMe = () => apiGet("/api/auth/me");

// Zones (C3)
export const listZones = (activeOnly = false) => apiGet(`/api/zones${toQuery({ active: activeOnly || null })}`);
export const createZone = (zone) => post("/api/zones", zone);
export const updateZone = (zoneId, zone) => apiRequest(`/api/zones/${zoneId}`, { method: "PUT", body: zone });
export const deleteZone = (zoneId) => apiRequest(`/api/zones/${zoneId}`, { method: "DELETE" });

// Comptes (administrateur)
export const listUsers = () => apiGet("/api/users");
export const createUser = (user) => post("/api/users", user);
export const updateUser = (userId, changes) => apiRequest(`/api/users/${userId}`, { method: "PATCH", body: changes });

// Analyse d'image et de vidéo (C2, routes de Manal)
function analysisForm(file, zoneId) {
  const form = new FormData();
  form.append("file", file);
  form.append("zone_id", zoneId);
  return form;
}
export const analyzeImage = (file, zoneId) => post("/api/analysis/image", analysisForm(file, zoneId));
export const analyzeVideo = (file, zoneId) => post("/api/analysis/video", analysisForm(file, zoneId));
export const getAnalysis = (sessionId) => apiGet(`/api/analysis/${sessionId}`);

// Alertes et validation (ADR 023)
export const listAlerts = (filters) => apiGet(`/api/alerts${toQuery(filters)}`);
export const getAlert = (alertId) => apiGet(`/api/alerts/${alertId}`);
export const validateAlert = (alertId, decision) => post(`/api/alerts/${alertId}/validations`, decision);
export const evidenceUrl = (alertId) => `${API_URL}/api/alerts/${alertId}/evidence`;
export const deleteEvidence = (alertId) => apiRequest(`/api/alerts/${alertId}/evidence`, { method: "DELETE" });
export const holdEvidence = (alertId, reason) =>
  apiRequest(`/api/alerts/${alertId}/evidence/hold`, { method: "PUT", body: { reason } });
export const releaseEvidence = (alertId) => apiRequest(`/api/alerts/${alertId}/evidence/hold`, { method: "DELETE" });

// Statistiques (ADR 026) et assistants
export const getStats = (filters) => apiGet(`/api/stats${toQuery(filters)}`);
export const askData = (question) => post("/api/assistant/data", { question });
export const askKnowledge = (question) => post("/api/assistant/knowledge", { question });
