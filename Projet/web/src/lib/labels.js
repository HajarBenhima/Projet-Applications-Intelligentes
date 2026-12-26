// Libellés affichés et petits formats communs à toutes les pages.

export const PPE_LABELS = { helmet: "Casque", vest: "Gilet" };
export const STATUS_LABELS = { pending: "En attente", confirmed: "Confirmée", corrected: "Corrigée", rejected: "Rejetée" };
export const STATE_LABELS = { compliant: "Conforme", non_compliant: "Non conforme", uncertain: "Incertain" };
export const ROLE_LABELS = { hse: "Responsable HSE", admin: "Administrateur" };
export const SOURCE_LABELS = { image: "Image", video: "Vidéo", webcam: "Webcam" };
export const REJECT_REASONS = {
  ppe_worn_not_detected: "EPI porté mais non détecté",
  wrong_association: "EPI attribué à la mauvaise personne",
  not_a_person: "Pas une personne",
  other: "Autre (commentaire obligatoire)",
};

export const ppeLabel = (ppe) => PPE_LABELS[ppe] ?? ppe;

export function formatDate(iso) {
  if (!iso) return "—";
  return new Date(iso).toLocaleString("fr-FR", { dateStyle: "short", timeStyle: "medium" });
}

export function pct(rate) {
  return rate === null || rate === undefined ? "—" : `${Math.round(rate * 100)} %`;
}

// Champs date (AAAA-MM-JJ) de l'interface → période [start, end[ de l'API, en heure locale.
export function periodToQuery(from, to) {
  const start = from ? new Date(`${from}T00:00:00`) : null;
  let end = null;
  if (to) {
    end = new Date(`${to}T00:00:00`);
    end.setDate(end.getDate() + 1); // le jour de fin est inclus
  }
  return { start: start?.toISOString() ?? null, end: end?.toISOString() ?? null };
}

export function isoDay(date) {
  const d = new Date(date);
  d.setMinutes(d.getMinutes() - d.getTimezoneOffset());
  return d.toISOString().slice(0, 10);
}
