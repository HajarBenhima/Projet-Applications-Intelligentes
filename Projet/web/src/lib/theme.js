import { useSyncExternalStore } from "react";

// Thème de l'interface : "light", "dark" ou "system" (suit le réglage de l'appareil).
// Le choix est gardé dans le navigateur ; index.html l'applique avant le premier rendu (pas de flash).
const KEY = "safety.theme";
const media = window.matchMedia("(prefers-color-scheme: dark)");
const listeners = new Set();

export function getThemePreference() {
  const value = localStorage.getItem(KEY);
  return value === "light" || value === "dark" ? value : "system";
}

function resolved(pref) {
  return pref === "system" ? (media.matches ? "dark" : "light") : pref;
}

function apply() {
  document.documentElement.dataset.theme = resolved(getThemePreference());
  listeners.forEach((l) => l());
}

export function setThemePreference(pref) {
  if (pref === "system") localStorage.removeItem(KEY);
  else localStorage.setItem(KEY, pref);
  apply();
}

media.addEventListener("change", () => getThemePreference() === "system" && apply());

function subscribe(listener) {
  listeners.add(listener);
  return () => listeners.delete(listener);
}

// { preference, theme } : la préférence choisie et le thème réellement affiché.
export function useTheme() {
  const preference = useSyncExternalStore(subscribe, getThemePreference);
  return { preference, theme: resolved(preference) };
}
