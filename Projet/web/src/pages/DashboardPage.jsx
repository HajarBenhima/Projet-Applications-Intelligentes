import { CircleCheck, CircleX, HardHat, ScanLine, Shirt, TriangleAlert, UserRound } from "lucide-react";
import { useCallback, useState } from "react";
import { createPortal } from "react-dom";
import { Link, useOutletContext } from "react-router-dom";
import { Area, AreaChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { getStats, listAlerts, listZones } from "../api/client";
import { ErrorMessage, EvidenceThumb, MiniRing, StatCard } from "../components/ui";
import { PPE_LABELS, REJECT_REASONS, formatDate, isoDay, pct, periodToQuery, ppeLabel } from "../lib/labels";
import { useLoad } from "../lib/useLoad";

const PRESETS = [
  ["1", "Aujourd'hui"],
  ["7", "7 jours"],
  ["30", "30 jours"],
];
const PERIOD_TEXT = { 1: "aujourd'hui", 7: "sur les 7 derniers jours", 30: "sur les 30 derniers jours" };
const PPE_ICONS = { helmet: HardHat, vest: Shirt };
const PPE_TONES = { helmet: ["pill-bad", "linear-gradient(90deg,#ff8a9a,#f0475b)"], vest: ["pill-warn", "linear-gradient(90deg,#ffd27a,#f5a524)"] };

function presetDates(preset) {
  const from = new Date();
  from.setDate(from.getDate() - (Number(preset) - 1));
  return { from: isoDay(from), to: isoDay(new Date()) };
}

const MONTHS = ["janv.", "févr.", "mars", "avr.", "mai", "juin", "juil.", "août", "sept.", "oct.", "nov.", "déc."];
// Axe des jours : « 21 déc. » pour le premier jour (et chaque 1er du mois), puis « 22 », « 23 »…
const dayTick = (iso, index) => {
  const day = Number(iso.slice(8, 10));
  return index === 0 || day === 1 ? `${day} ${MONTHS[Number(iso.slice(5, 7)) - 1]}` : String(day);
};
const longDay = (iso) => `${Number(iso.slice(8, 10))} ${MONTHS[Number(iso.slice(5, 7)) - 1]}`;

// Journées sans alerte ajoutées avec 0, sur toute la période affichée : la courbe ne relie pas deux
// jours éloignés comme s'ils se suivaient.
function fillDays(days, from, to) {
  if (!days.length && !(from && to)) return days;
  const byDay = Object.fromEntries(days.map((d) => [d.day, d]));
  const out = [];
  const last = new Date(`${to || days[days.length - 1].day}T12:00:00Z`);
  const current = new Date(`${from || days[0].day}T12:00:00Z`);
  while (current <= last) {
    const day = current.toISOString().slice(0, 10);
    out.push(byDay[day] ?? { day, total: 0, validated: 0, pending: 0, rejected: 0 });
    current.setUTCDate(current.getUTCDate() + 1);
  }
  return out;
}

// Dashboard HSE (CDC §6) : chiffres de GET /api/stats, les mêmes que le Data Assistant (ADR 026).
export default function DashboardPage() {
  const [preset, setPreset] = useState("7");
  const { actionsEl } = useOutletContext() ?? {};
  const [zoneId, setZoneId] = useState("");
  const [ppe, setPpe] = useState("");

  const loadZones = useCallback(() => listZones(), []);
  const zones = useLoad(loadZones);
  const dates = presetDates(preset);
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

  const filters = (
    <div className="dash-filters">
      {stats.loading && <span className="spinner" role="status" aria-label="Mise à jour" />}
      <div className="segmented" role="group" aria-label="Période">
        {PRESETS.map(([value, label]) => (
          <button key={value} type="button" aria-pressed={preset === value} onClick={() => setPreset(value)}>{label}</button>
        ))}
      </div>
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
    </div>
  );

  return (
    <section>
      {actionsEl ? createPortal(filters, actionsEl) : filters}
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

// Étiquette au-dessus du point survolé : « 9 alertes », puis le nombre de validées.
function AlertsTooltip({ active, payload }) {
  if (!active || !payload?.length) return null;
  const d = payload[0].payload;
  return (
    <div className="chart-pill">
      <b>{d.total} alerte{d.total > 1 ? "s" : ""}</b>
      <span>{longDay(d.day)} · {d.validated} validée{d.validated > 1 ? "s" : ""}</span>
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
  const days = fillDays(s.alerts_per_day, from, to);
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
              <span><i className="legend-line" />Toutes les alertes</span>
              <span><i className="legend-dash" />Validées</span>
            </div>
          </div>
          {days.length > 1 && days.some((d) => d.total > 0) ? (
            <ResponsiveContainer width="100%" height={240}>
              <AreaChart data={days} margin={{ top: 36, right: 6, left: 6, bottom: 0 }}>
                <defs>
                  <linearGradient id="area-total" x1="0" y1="0" x2="0" y2="1">
                    <stop offset="0" stopColor="#ff7a1a" stopOpacity={0.26} /><stop offset="1" stopColor="#ff7a1a" stopOpacity={0} />
                  </linearGradient>
                  <linearGradient id="area-validated" x1="0" y1="0" x2="0" y2="1">
                    <stop offset="0" stopColor="#7c5cff" stopOpacity={0.14} /><stop offset="1" stopColor="#7c5cff" stopOpacity={0} />
                  </linearGradient>
                </defs>
                <CartesianGrid vertical={false} />
                <XAxis dataKey="day" tickFormatter={dayTick} tickLine={false} axisLine={false} tickMargin={12}
                  tick={{ fontSize: 12 }} interval="preserveStartEnd" minTickGap={14} padding={{ left: 4, right: 4 }} />
                <YAxis hide allowDecimals={false} domain={[0, (max) => Math.max(2, Math.ceil(max * 1.15))]} />
                <Tooltip content={<AlertsTooltip />} cursor={false} position={{ y: 0 }} offset={0} isAnimationActive={false} />
                <Area type="monotone" dataKey="total" stroke="#ff7a1a" strokeWidth={3} fill="url(#area-total)"
                  activeDot={{ r: 7, fill: "#fff", stroke: "#ff7a1a", strokeWidth: 3 }} dot={false} />
                <Area type="monotone" dataKey="validated" stroke="#7c5cff" strokeWidth={2.5} strokeDasharray="6 6"
                  fill="url(#area-validated)" dot={false} activeDot={false} />
              </AreaChart>
            </ResponsiveContainer>
          ) : days.length === 1 && days[0].total > 0 ? (
            <p className="chart-single">
              <b>{days[0].total} alerte{days[0].total > 1 ? "s" : ""}</b> aujourd'hui, dont {days[0].validated} validée{days[0].validated > 1 ? "s" : ""}
              {" "}et {days[0].pending} en attente.
            </p>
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
