import { PPE_LABELS, STATUS_LABELS } from "../../lib/labels";

const COLUMN_LABELS = {
  ppe: "EPI", validated: "Validées", pending: "En attente", rejected: "Rejetées", total: "Total",
  persons_with_alert: "Personnes sans l'EPI", persons_analysed: "Personnes analysées",
  non_compliance_rate: "Taux sans l'EPI", day: "Jour", name: "Zone", zone_id: "Zone", persons: "Personnes",
  compliant: "Conformes", non_compliant: "Non conformes", uncertain: "Incertaines", compliance_rate: "Taux de conformité",
  alerts_total: "Alertes", alerts_validated: "Validées", alerts_pending: "En attente", reject_reason: "Motif",
  count: "Nombre", sessions: "Sessions", confirmed: "Confirmées", corrected: "Corrigées",
  persons_validated: "Personnes (validées)", checked: "Vérifiées", false_alert_rate: "Taux de fausses alertes",
};

function cell(key, value) {
  if (value === null || value === undefined) return "—";
  if (key === "ppe") return PPE_LABELS[value] ?? value;
  if (key in STATUS_LABELS && typeof value === "string") return STATUS_LABELS[value];
  if (key.endsWith("rate") && typeof value === "number") return `${Math.round(value * 100)} %`;
  return String(value);
}

function DataTable({ rows }) {
  const columns = Object.keys(rows[0]).filter((c) => c !== "zone_id" || !("name" in rows[0]));
  return (
    <table className="small">
      <thead>
        <tr>{columns.map((c) => <th key={c}>{COLUMN_LABELS[c] ?? c}</th>)}</tr>
      </thead>
      <tbody>
        {rows.map((row, i) => (
          <tr key={i}>{columns.map((c) => <td key={c}>{cell(c, row[c])}</td>)}</tr>
        ))}
      </tbody>
    </table>
  );
}

// Données brutes de la requête, pour que le responsable HSE vérifie d'où vient le chiffre.
export default function DataView({ data }) {
  const tables = [];
  const values = [];
  const walk = (obj) => {
    Object.entries(obj).forEach(([key, value]) => {
      if (Array.isArray(value)) {
        if (value.length && typeof value[0] === "object") tables.push([key, value]);
      } else if (value && typeof value === "object") walk(value);
      else if (key !== "timezone") values.push([key, value]);
    });
  };
  walk(data);
  return (
    <details className="data-view">
      <summary>Voir les données utilisées</summary>
      {values.length > 0 && (
        <dl className="facts">
          {values.map(([k, v], i) => (
            <div key={`${k}-${i}`} className="fact"><dt>{COLUMN_LABELS[k] ?? k}</dt><dd>{cell(k, v)}</dd></div>
          ))}
        </dl>
      )}
      {tables.map(([key, rows]) => <DataTable key={key} rows={rows} />)}
    </details>
  );
}

