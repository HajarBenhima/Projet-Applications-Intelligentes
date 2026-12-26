import { BellRing, CircleCheck, CircleX, Clock, HardHat, Shirt, TriangleAlert, UserRound } from "lucide-react";
import { useCallback, useState } from "react";
import { Link } from "react-router-dom";
import { Bar, BarChart, CartesianGrid, Legend, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { getStats, listZones } from "../api/client";
import { ErrorMessage, Loading, Ring, StatCard } from "../components/ui";
import { PPE_LABELS, REJECT_REASONS, isoDay, pct, periodToQuery, ppeLabel } from "../lib/labels";
import { useLoad } from "../lib/useLoad";

const COLORS = { validated: "#dc2626", pending: "#eab308", rejected: "#94a3b8", rate: "#f26b1d" };
const PRESETS = [
  ["7", "7 derniers jours"],
  ["30", "30 derniers jours"],
  ["all", "Toutes les données"],
  ["custom", "Période choisie"],
];

function presetDates(preset) {
  if (preset === "all" || preset === "custom") return { from: "", to: "" };
  const from = new Date();
  from.setDate(from.getDate() - (Number(preset) - 1));
  return { from: isoDay(from), to: isoDay(new Date()) };
}

const dm = (iso) => `${iso.slice(8, 10)}/${iso.slice(5, 7)}`;

// Journées sans alerte ajoutées avec 0 : la courbe ne relie pas deux jours éloignés comme s'ils se suivaient.
function fillDays(days) {
  if (days.length < 2) return days;
  const byDay = Object.fromEntries(days.map((d) => [d.day, d]));
  const out = [];
  const current = new Date(`${days[0].day}T12:00:00Z`);
  const last = new Date(`${days[days.length - 1].day}T12:00:00Z`);
  while (current <= last) {
    const day = current.toISOString().slice(0, 10);
    out.push(byDay[day] ?? { day, total: 0, validated: 0, pending: 0, rejected: 0 });
    current.setUTCDate(current.getUTCDate() + 1);
  }
  return out;
}

// Dashboard HSE (CDC §6) : chiffres de GET /api/stats, les mêmes que le Data Assistant (ADR 026).
export default function DashboardPage() {
  const [preset, setPreset] = useState("30");
  const [custom, setCustom] = useState({ from: "", to: "" });
  const [zoneId, setZoneId] = useState("");
  const [ppe, setPpe] = useState("");

  const loadZones = useCallback(() => listZones(), []);
  const zones = useLoad(loadZones);
  const dates = preset === "custom" ? custom : presetDates(preset);
  const from = dates.from;
  const to = dates.to;
  const loadStats = useCallback(
    () => getStats({ ...periodToQuery(from, to), zone_id: zoneId, ppe }),
    [from, to, zoneId, ppe],
  );
  const stats = useLoad(loadStats);
  const s = stats.data;

  return (
    <section>
      <h1>Dashboard</h1>
      <div className="card filters">
        <label>
          Période
          <select value={preset} onChange={(e) => setPreset(e.target.value)}>
            {PRESETS.map(([value, label]) => (
              <option key={value} value={value}>{label}</option>
            ))}
          </select>
        </label>
        {preset === "custom" && (
          <>
            <label>
              Du
              <input type="date" value={custom.from} onChange={(e) => setCustom({ ...custom, from: e.target.value })} />
            </label>
            <label>
              Au
              <input type="date" value={custom.to} onChange={(e) => setCustom({ ...custom, to: e.target.value })} />
            </label>
          </>
        )}
        <label>
          Zone
          <select value={zoneId} onChange={(e) => setZoneId(e.target.value)}>
            <option value="">Toutes</option>
            {(zones.data ?? []).map((z) => (
              <option key={z.zone_id} value={z.zone_id}>{z.name}</option>
            ))}
          </select>
        </label>
        <label>
          EPI
          <select value={ppe} onChange={(e) => setPpe(e.target.value)}>
            <option value="">Tous</option>
            {Object.entries(PPE_LABELS).map(([value, label]) => (
              <option key={value} value={value}>{label}</option>
            ))}
          </select>
        </label>
        {stats.loading && <Loading text="Mise à jour…" />}
      </div>

      <ErrorMessage error={stats.error ?? zones.error} />
      {s && <Dashboard s={s} ppe={ppe} />}
    </section>
  );
}

function Dashboard({ s, ppe }) {
  // Avec un filtre EPI, les cartes de personnes et le taux global (non filtrables) sont remplacés
  // par ceux de l'EPI choisi (ADR 026, Conséquences).
  const ppeRow = ppe ? s.ppe_non_compliance.find((r) => r.ppe === ppe) : null;
  const empty = s.people.sessions === 0 && s.alerts.total === 0;

  return (
    <>
      <div className="dashboard-top">
      <div className="card ring-card">
        {ppeRow ? (
          <Ring rate={ppeRow.non_compliance_rate === null ? null : 1 - ppeRow.non_compliance_rate}
            label={`conformité ${ppeLabel(ppe).toLowerCase()}`} />
        ) : (
          <Ring rate={s.people.compliance_rate} label="conformité" />
        )}
        <p className="muted small">
          {ppeRow
            ? `${ppeRow.persons_analysed - ppeRow.persons_with_alert} personnes sur ${ppeRow.persons_analysed} avec le ${ppeLabel(ppe).toLowerCase()}`
            : `${s.people.compliant} conformes sur ${s.people.compliant + s.people.non_compliant} personnes classées ; ${s.alerts.rejected} fausse(s) alerte(s)`}
        </p>
      </div>
      <div className="stats-grid">
        {ppeRow ? (
          <>
            <StatCard label={`Personnes soumises au ${ppeLabel(ppe).toLowerCase()}`} value={ppeRow.persons_analysed}
              hint="zones où il est obligatoire" icon={ppe === "helmet" ? HardHat : Shirt} />
            <StatCard label={`Sans ${ppeLabel(ppe).toLowerCase()} (validées)`} value={ppeRow.persons_with_alert} tone="bad"
              icon={CircleX} />
          </>
        ) : (
          <>
            <StatCard label="Personnes détectées" value={s.people.persons} hint={`${s.people.sessions} session(s) d'analyse`}
              icon={UserRound} />
            <StatCard label="Conformes" value={s.people.compliant} tone="ok" icon={CircleCheck} />
            <StatCard label="Non conformes" value={s.people.non_compliant} tone="bad" icon={CircleX} />
            <StatCard label="Incertaines" value={s.people.uncertain} hint="hors taux" tone="warn" icon={TriangleAlert} />
          </>
        )}
        <StatCard label="Alertes validées" value={s.alerts.validated}
          hint={`concernant ${s.alerts.persons_validated} personne(s)`} tone="orange" icon={BellRing} />
        <StatCard label="En attente" value={<Link to="/alertes?status=pending">{s.alerts.pending}</Link>}
          hint="à valider" tone="warn" icon={Clock} />
      </div>
      </div>

      {empty ? (
        <div className="card"><p className="muted">Aucune donnée pour ces filtres.</p></div>
      ) : (
        <div className="charts">
          <div className="card">
            <h2>EPI les plus manquants</h2>
            <ResponsiveContainer width="100%" height={240}>
              <BarChart data={s.missing_ppe.map((r) => ({ ...r, name: ppeLabel(r.ppe) }))}>
                <CartesianGrid strokeDasharray="3 3" vertical={false} />
                <XAxis dataKey="name" />
                <YAxis allowDecimals={false} />
                <Tooltip />
                <Legend />
                <Bar isAnimationActive={false} dataKey="validated" name="Validées" stackId="a" fill={COLORS.validated} />
                <Bar isAnimationActive={false} dataKey="pending" name="En attente" stackId="a" fill={COLORS.pending} />
              </BarChart>
            </ResponsiveContainer>
          </div>

          <div className="card">
            <h2>Taux de non-conformité par EPI</h2>
            <ResponsiveContainer width="100%" height={240}>
              <BarChart data={s.ppe_non_compliance.map((r) => ({
                name: ppeLabel(r.ppe), rate: r.non_compliance_rate === null ? 0 : Math.round(r.non_compliance_rate * 100),
                detail: `${r.persons_with_alert} / ${r.persons_analysed}`,
              }))}>
                <CartesianGrid strokeDasharray="3 3" vertical={false} />
                <XAxis dataKey="name" />
                <YAxis unit=" %" domain={[0, 100]} />
                <Tooltip formatter={(value, _name, item) => [`${value} % (${item.payload.detail} personnes)`, "Sans l'EPI"]} />
                <Bar isAnimationActive={false} dataKey="rate" name="Sans l'EPI" fill={COLORS.rate} />
              </BarChart>
            </ResponsiveContainer>
            <p className="muted small">Personnes avec une alerte validée ÷ personnes analysées là où l'EPI est obligatoire.</p>
          </div>

          <div className="card wide">
            <h2>Évolution des alertes par jour</h2>
            <ResponsiveContainer width="100%" height={260}>
              <LineChart data={fillDays(s.alerts_per_day).map((d) => ({ ...d, name: dm(d.day) }))}>
                <CartesianGrid strokeDasharray="3 3" vertical={false} />
                <XAxis dataKey="name" />
                <YAxis allowDecimals={false} />
                <Tooltip />
                <Legend />
                <Line type="linear" isAnimationActive={false} dataKey="validated" name="Validées" stroke={COLORS.validated} strokeWidth={2} />
                <Line type="linear" isAnimationActive={false} dataKey="pending" name="En attente" stroke={COLORS.pending} strokeWidth={2} />
                <Line type="linear" isAnimationActive={false} dataKey="rejected" name="Rejetées" stroke={COLORS.rejected} strokeWidth={2} />
              </LineChart>
            </ResponsiveContainer>
          </div>

          <div className="card wide">
            <h2>Comparaison des zones</h2>
            <table>
              <thead>
                <tr>
                  <th>Zone</th>
                  <th>Personnes</th>
                  {!ppe && <th>Taux de conformité</th>}
                  <th>Alertes</th>
                  <th>Validées</th>
                  <th>En attente</th>
                </tr>
              </thead>
              <tbody>
                {s.per_zone.map((z) => (
                  <tr key={z.zone_id}>
                    <td>{z.name}</td>
                    <td>{z.persons}</td>
                    {!ppe && <td>{pct(z.compliance_rate)}</td>}
                    <td>{z.alerts_total}</td>
                    <td>{z.alerts_validated}</td>
                    <td>{z.alerts_pending}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>

          <div className="card wide">
            <h2>Fausses alertes par motif</h2>
            {s.false_alerts.length ? (
              <table>
                <thead>
                  <tr><th>Motif</th><th>Zone</th><th>Nombre</th></tr>
                </thead>
                <tbody>
                  {s.false_alerts.map((r) => (
                    <tr key={`${r.reject_reason}-${r.zone_id}`}>
                      <td>{REJECT_REASONS[r.reject_reason]?.replace(" (commentaire obligatoire)", "") ?? "Non précisé"}</td>
                      <td>{s.per_zone.find((z) => z.zone_id === r.zone_id)?.name ?? r.zone_id}</td>
                      <td>{r.count}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            ) : (
              <p className="muted">Aucune fausse alerte.</p>
            )}
            <p className="muted small">Sert à repérer les erreurs du modèle et à régler les seuils des zones.</p>
          </div>
        </div>
      )}
      <p className="muted small">
        L'historique complet des alertes est dans la page <Link to="/alertes?status=">Alertes</Link>. Journées au fuseau{" "}
        {s.timezone}.
      </p>
    </>
  );
}
