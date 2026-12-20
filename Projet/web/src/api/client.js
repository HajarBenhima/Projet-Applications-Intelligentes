// Client de l'API Safety. L'adresse vient de VITE_API_URL (fichier web/.env.local).
const API_URL = (import.meta.env.VITE_API_URL ?? "http://127.0.0.1:8000").replace(/\/$/, "");

export async function apiGet(path) {
  const response = await fetch(`${API_URL}${path}`);
  if (!response.ok) {
    throw new Error(`${response.status} ${response.statusText}`);
  }
  return response.json();
}

export const getHealth = () => apiGet("/health");

export { API_URL };