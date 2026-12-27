import { CircleCheck, CircleX, HardHat, ScanLine, Shirt, TriangleAlert, UserRound } from "lucide-react";
import { useCallback, useState } from "react";
import { Link } from "react-router-dom";
import { Bar, BarChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { getStats, listAlerts, listZones } from "../api/client";
import { ErrorMessage, EvidenceThumb, Loading, MiniRing, StatCard } from "../components/ui";
import { PPE_LABELS, REJECT_REASONS, formatDate, isoDay, pct, periodToQuery, ppeLabel } from "../lib/labels";
import { useLoad } from "../lib/useLoad";

const PRESETS = [
  ["7", "7 jours"],
  ["30", "30 jours"],
  ["all", "Tout"],
  ["custom", "Période"],
];
const PERIOD_TEXT = { 7: "sur les 7 derniers jours", 30: "sur les 30 derniers jours", all: "sur toutes les données", custom: "sur la période choisie" };
const PPE_ICONS = { helmet: HardHat, vest: Shirt };
const PPE_TONES = { helmet: ["pill-bad", "linear-gradient(90deg,#ff8a9a,#f0475b)"], vest: ["pill-warn", "linear-gradient(90deg,#ffd27a,#f5a524)"] };

function presetDates(preset) {
  if (preset === "all" || preset === "custom") return { from: "", to: "" };
  const from = new Date();
  from.setDate(from.getDate() - (Number(preset) - 1));
  return { from: isoDay(from), to: isoDay(new Date()) };
}

const dm = (iso) => `${iso.slice(8, 10)}/${iso.slice(5, 7)}`;

// Journées sans alerte ajoutées avec 0, sur toute la période affichée : la courbe ne relie pas deux
// jours éloignés comme s'ils se suivaient, et un seul jour d'alertes reste lisible (au moins 7 jours).
function fillDays(days, from, to) {
  if (!days.length && !(from && to)) return days;
  const byDay = Object.fromEntries(days.map((d) => [d.day, d]));
  const out = [];
  const last = new Date(`${to || days[days.length - 1].day}T12:00:00Z`);
  const current = new Date(`${from || days[0].day}T12:00:00Z`);
  const minStart = new Date(last);
  minStart.setUTCDate(minStart.getUTCDate() - 6);
  if (current > minStart) current.setTime(minStart.getTime());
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
  const loadQueue = useCallback(
    () => listAlerts({ status: "pending", zone_id: zoneId, ppe, ...periodToQuery(from, to), page_size: 3 }),
    [from, to, zoneId, ppe],
  );
  const queue = useLoad(loadQueue);
  const s = stats.data;

  return (
    <section>
      <div className="dash-filters">
        <div className="segmented" role="group" aria-label="Période">
          {PRESETS.map(([value, label]) => (
            <button key={value} type="button" aria-pressed={preset === value} onClick={() => setPreset(value)}>{label}</button>
          ))}
        </div>
        {preset === "custom" && (
          <>
            <input type="date" aria-label="Du" value={custom.from} onChange={(e) => setCustom({ ...custom, from: e.target.value })} />
            <input type="date" aria-label="Au" value={custom.to} onChange={(e) => setCustom({ ...custom, to: e.target.value })} />
          </>
        )}
        <select aria-label="Zone" value={zoneId} onChange={(e) => setZoneId(e.target.value)}>
          <option value="">Toutes les zones</option>
          {(zones.data ?? []).map((z) => (
            <option key={z.zone_id} value={z.zone_id}>{z.name}</option>
          ))}
        </select>
        <select aria-label="EPI" value={ppe} onChange={(e) => setPpe(e.target.value)}>
          <option value="">Tous les EPI</option>
          {Object.entries(PPE_LABELS).map(([value, label]) => (
            <option key={value} value={value}>{label}</option>
          ))}
        </select>
        {stats.loading && <Loading text="Mise à jour…" />}
      </div>

      <ErrorMessage error={stats.error ?? zones.error} />
      {s && <Dashboard s={s} ppe={ppe} period={PERIOD_TEXT[preset]} queue={queue.data} from={from} to={to} />}
    </section>
  );
}

function Hero({ s, ppe, period }) {
  const ppeRow = ppe ? s.ppe_non_compliance.find((r) => r.ppe === ppe) : null;
  const rate = ppeRow
    ? (ppeRow.non_compliance_rate === null ? null : 1 - ppeRow.non_compliance_rate)
    : s.people.compliance_rate;
  const len = 2 * Math.PI * 84 * (rate ?? 0);
  const worst = !ppe && s.per_zone.length > 1
    ? [...s.per_zone].filter((z) => z.compliance_rate !== null).sort((a, b) => a.compliance_rate - b.compliance_rate)[0]
    : null;
  const topPpe = [...s.missing_ppe].sort((a, b) => (b.validated + b.pending) - (a.validated + a.pending))[0];

  const detail = [];
  if (worst) detail.push(`La zone la moins conforme est « ${worst.name} » (${pct(worst.compliance_rate)}).`);
  if (topPpe && topPpe.validated + topPpe.pending > 0) detail.push(`L'EPI le plus souvent manquant est le ${ppeLabel(topPpe.ppe).toLowerCase()}.`);
  detail.push(s.alerts.pending > 0
    ? `${s.alerts.pending} alerte${s.alerts.pending > 1 ? "s attendent" : " attend"} votre décision.`
    : "Aucune alerte en attente de validation.");

  return (
    <section className="hero">
      <div className="hero-copy">
        <span className="hero-chip"><i aria-hidden="true" />{s.people.sessions} analyse{s.people.sessions > 1 ? "s" : ""} {period}</span>
        <h2>
          {rate === null
            ? "Pas encore de personne classée sur cette période"
            : `${pct(rate)} des personnes portaient ${ppeRow ? `le ${ppeLabel(ppe).toLowerCase()}` : "tous leurs EPI"}`}
        </h2>
        <p>{detail.join(" ")}</p>
        <div className="hero-actions">
          {s.alerts.pending > 0 && (
            <Link className="btn-link" to="/alertes?status=pending"><CircleCheck aria-hidden="true" />Valider les alertes</Link>
          )}
          <Link className={`btn-link${s.alerts.pending > 0 ? " glass" : ""}`} to="/analyse"><ScanLine aria-hidden="true" />Nouvelle analyse</Link>
        </div>
      </div>
      <div className="gauge" role="img" aria-label={`Taux de conformité : ${pct(rate)}`}>
        <svg viewBox="0 0 200 200" aria-hidden="true">
          <defs>
            <linearGradient id="gauge-brand" x1="0" y1="0" x2="1" y2="1">
              <stop offset="0" stopColor="#ffb547" /><stop offset="0.6" stopColor="#ff7a1a" /><stop offset="1" stopColor="#ff5a5f" />
            </linearGradient>
          </defs>
          <circle className="gauge-track" cx="100" cy="100" r="84" />
          {rate !== null && <circle className="gauge-value" cx="100" cy="100" r="84" strokeDasharray={`${len} 999`} />}
        </svg>
        <div className="gauge-val"><b>{pct(rate)}</b><span>conformité</span></div>
      </div>
    </section>
  );
}

function AlertsTooltip({ active, payload, label }) {
  if (!active || !payload?.length) return null;
  const d = payload[0].payload;
  return (
    <div className="chart-tooltip">
      <b>{label}</b>
      <span>{d.total} alerte{d.total > 1 ? "s" : ""} · {d.validated} validée{d.validated > 1 ? "s" : ""}</span>
      <span>{d.pending} en attente · {d.rejected} rejetée{d.rejected > 1 ? "s" : ""}</span>
    </div>
  );
}

function Dashboard({ s, ppe, period, queue, from, to }) {
  const ppeRow = ppe ? s.ppe_non_compliance.find((r) => r.ppe === ppe) : null;
  const empty = s.people.sessions === 0 && s.alerts.total === 0;
  if (empty) {
    return (
      <div className="card empty-card">
        <ScanLine aria-hidden="true" />
        <h2>Aucune donnée pour ces filtres</h2>
        <p className="muted">Les chiffres apparaissent ici dès qu'une image, une vidéo ou une session webcam a été analysée.</p>
        <Link className="btn-link" to="/analyse"><ScanLine aria-hidden="true" />Lancer une analyse</Link>
      </div>
    );
  }
  const days = fillDays(s.alerts_per_day, from, to).map((d) => ({ ...d, name: dm(d.day) }));
  const maxMissing = Math.max(1, ...s.missing_ppe.map((r) => r.validated + r.pending));

  return (
    <>
      <Hero s={s} ppe={ppe} period={period} />

      <div className="stats-grid">
        {ppeRow ? (
          <>
            <StatCard label={`Personnes soumises au ${ppeLabel(ppe).toLowerCase()}`} value={ppeRow.persons_analysed}
              hint="zones où il est obligatoire" icon={PPE_ICONS[ppe]} />
            <StatCard label={`Sans ${ppeLabel(ppe).toLowerCase()} (validées)`} value={ppeRow.persons_with_alert} tone="bad" icon={CircleX} />
            <StatCard label="Alertes validées" value={s.alerts.validated} hint={`concernant ${s.alerts.persons_validated} personne(s)`}
              tone="orange" icon={CircleCheck} />
            <StatCard label="Fausses alertes" value={s.alerts.rejected} hint="rejetées après vérification" tone="warn" icon={TriangleAlert} />
          </>
        ) : (
          <>
            <StatCard label="Personnes détectées" value={s.people.persons} hint={`${s.people.sessions} session(s) d'analyse`} icon={UserRound} />
            <StatCard label="Conformes" value={s.people.compliant} hint="tous les EPI de la zone" tone="ok" icon={CircleCheck} />
            <StatCard label="Non conformes" value={s.people.non_compliant} hint="au moins un EPI manquant" tone="bad" icon={CircleX} />
            <StatCard label="Incertaines" value={s.people.uncertain} hint="non comptées dans le taux" tone="warn" icon={TriangleAlert} />
          </>
        )}
      </div>

      <div className="dash-grid">
        <section className="card">
          <div className="card-head">
            <h2>Alertes par jour</h2>
            <div className="chart-legend">
              <span><i style={{ background: "#7c5cff" }} />Validées</span>
              <span><i style={{ background: "#f5a524" }} />En attente</span>
              <span><i style={{ background: "#c3c8d6" }} />Rejetées</span>
            </div>
          </div>
          {days.some((d) => d.total > 0) ? (
            <ResponsiveContainer width="100%" height={230}>
              <BarChart data={days} margin={{ top: 10, right: 4, left: -22, bottom: 0 }} barCategoryGap="22%">
                <CartesianGrid stroke="#eef0f6" vertical={false} />
                <XAxis dataKey="name" tickLine={false} axisLine={false} tick={{ fill: "#5f6782", fontSize: 12 }}
                  interval="preserveStartEnd" minTickGap={18} />
                <YAxis allowDecimals={false} tickLine={false} axisLine={false} tick={{ fill: "#5f6782", fontSize: 12 }} />
                <Tooltip content={<AlertsTooltip />} cursor={{ fill: "rgba(14, 22, 48, 0.04)" }} />
                <Bar dataKey="validated" stackId="a" fill="#7c5cff" maxBarSize={22} />
                <Bar dataKey="pending" stackId="a" fill="#f5a524" maxBarSize={22} />
                <Bar dataKey="rejected" stackId="a" fill="#c3c8d6" radius={[5, 5, 0, 0]} maxBarSize={22} />
              </BarChart>
            </ResponsiveContainer>
          ) : (
            <p className="muted">Aucune alerte sur la période.</p>
          )}

          <div className="zone-cards">
            {s.per_zone.map((z) => (
              <div className="zone-card" key={z.zone_id}>
                <MiniRing rate={ppe ? null : z.compliance_rate} />
                <div>
                  <h3>{z.name}</h3>
                  <p>{z.persons} personne{z.persons > 1 ? "s" : ""} · {z.alerts_total} alerte{z.alerts_total > 1 ? "s" : ""} dont {z.alerts_validated} validée{z.alerts_validated > 1 ? "s" : ""}</p>
                  {z.alerts_pending > 0
                    ? <span className="tag tag-bad">{z.alerts_pending} à valider</span>
                    : <span className="tag tag-ok">Rien à valider</span>}
                </div>
              </div>
            ))}
          </div>

          {s.false_alerts.length > 0 && (
            <div className="reasons-block">
              <h3>Fausses alertes, par motif</h3>
              <ul className="reasons">
                {s.false_alerts.map((r) => (
                  <li key={`${r.reject_reason}-${r.zone_id}`}>
                    <span>
                      {REJECT_REASONS[r.reject_reason]?.replace(" (commentaire obligatoire)", "") ?? "Non précisé"}
                      <span className="muted"> ({s.per_zone.find((z) => z.zone_id === r.zone_id)?.name ?? r.zone_id})</span>
                    </span>
                    <b>{r.count}</b>
                  </li>
                ))}
              </ul>
            </div>
          )}
        </section>

        <div className="dash-col">
          <section className="card">
            <h2>EPI les plus manquants</h2>
            <div className="ppe-bars">
              {s.missing_ppe.map((r) => {
                const Icon = PPE_ICONS[r.ppe] ?? TriangleAlert;
                const [pill, gradient] = PPE_TONES[r.ppe] ?? ["pill-bad", "var(--red)"];
                const n = r.validated + r.pending;
                const rateRow = s.ppe_non_compliance.find((x) => x.ppe === r.ppe);
                return (
                  <div className="ppe-bar" key={r.ppe}>
                    <span className={`pill ${pill}`}><Icon aria-hidden="true" /></span>
                    <div>
                      <div className="ppe-bar-top">
                        {ppeLabel(r.ppe)}
                        <span>{n} alerte{n > 1 ? "s" : ""}</span>
                      </div>
                      <div className="bar-track"><i style={{ width: `${(n / maxMissing) * 100}%`, background: gradient }} /></div>
                      <small className="ppe-bar-note">
                        {r.validated} validée{r.validated > 1 ? "s" : ""} · {r.pending} en attente
                        {rateRow?.non_compliance_rate != null && r.validated > 0 && ` · ${pct(rateRow.non_compliance_rate)} des personnes sans`}
                      </small>
                    </div>
                  </div>
                );
              })}
            </div>
          </section>

          <section className="card">
            <div className="card-head">
              <h2>À valider</h2>
              <Link to="/alertes?status=pending">Tout voir</Link>
            </div>
            {queue?.items?.length ? (
              <div className="queue">
                {queue.items.map((a) => (
                  <Link className="queue-item" key={a.alert_id} to="/alertes?status=pending">
                    <EvidenceThumb alertId={a.alert_id} available={a.evidence_available} className="queue-thumb" />
                    <div>
                      <strong>{s.per_zone.find((z) => z.zone_id === a.zone_id)?.name ?? a.zone_id}, {a.person_label}</strong>
                      <small>{formatDate(a.timestamp)} · confiance {a.confidence.toFixed(2).replace(".", ",")}</small>
                      <div className="queue-tags"><span className="tag tag-bad">{ppeLabel(a.effective_ppe)}</span></div>
                    </div>
                  </Link>
                ))}
              </div>
            ) : (
              <p className="muted">Aucune alerte en attente. Tout est vérifié.</p>
            )}
          </section>
        </div>
      </div>

      <p className="muted small">
        L'historique complet des alertes est dans la page <Link to="/alertes?status=">Alertes</Link>. Journées au fuseau {s.timezone}.
      </p>
    </>
  );
}
