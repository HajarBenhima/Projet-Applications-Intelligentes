import { useCallback, useState } from "react";
import { useSearchParams } from "react-router-dom";
import {
  deleteEvidence, evidenceUrl, getAlert, holdEvidence, listAlerts, listZones, releaseEvidence, validateAlert,
} from "../api/client";
import { ErrorMessage, EvidenceThumb, Loading, StatusBadge } from "../components/ui";
import { PPE_LABELS, REJECT_REASONS, STATUS_LABELS, formatDate, periodToQuery, ppeLabel } from "../lib/labels";
import { useLoad } from "../lib/useLoad";

const PAGE_SIZE = 20;

// Liste des alertes, image justificative et validation par le responsable HSE (CDC §4, ADR 023).
export default function AlertsPage() {
  const [params] = useSearchParams();
  const [filters, setFilters] = useState({
    status: params.get("status") ?? "pending", zone_id: "", ppe: "", from: "", to: "",
  });
  const [page, setPage] = useState(1);
  const [selected, setSelected] = useState(null);
  const [reloadKey, setReloadKey] = useState(0);

  const loadZones = useCallback(() => listZones(), []);
  const zones = useLoad(loadZones);
  const loadAlerts = useCallback(
    () => listAlerts({
      status: filters.status, zone_id: filters.zone_id, ppe: filters.ppe,
      ...periodToQuery(filters.from, filters.to), page, page_size: PAGE_SIZE, _: reloadKey,
    }),
    [filters, page, reloadKey],
  );
  const alerts = useLoad(loadAlerts);
  const zoneName = (id) => zones.data?.find((z) => z.zone_id === id)?.name ?? id;

  const change = (key) => (event) => {
    setFilters({ ...filters, [key]: event.target.value });
    setPage(1);
  };
  const pages = alerts.data ? Math.max(1, Math.ceil(alerts.data.total / PAGE_SIZE)) : 1;
  const refresh = () => setReloadKey((k) => k + 1);

  return (
    <section>
      <div className="card filters">
        <label>
          Statut
          <select value={filters.status} onChange={change("status")}>
            <option value="">Tous</option>
            {Object.entries(STATUS_LABELS).map(([value, label]) => (
              <option key={value} value={value}>{label}</option>
            ))}
          </select>
        </label>
        <label>
          Zone
          <select value={filters.zone_id} onChange={change("zone_id")}>
            <option value="">Toutes</option>
            {(zones.data ?? []).map((z) => (
              <option key={z.zone_id} value={z.zone_id}>{z.name}</option>
            ))}
          </select>
        </label>
        <label>
          EPI
          <select value={filters.ppe} onChange={change("ppe")}>
            <option value="">Tous</option>
            {Object.entries(PPE_LABELS).map(([value, label]) => (
              <option key={value} value={value}>{label}</option>
            ))}
          </select>
        </label>
        <label>
          Du
          <input type="date" value={filters.from} onChange={change("from")} />
        </label>
        <label>
          Au
          <input type="date" value={filters.to} onChange={change("to")} />
        </label>
      </div>

      <ErrorMessage error={alerts.error} />
      <div className={selected ? "split" : ""}>
        <div className="card">
          {alerts.loading && !alerts.data && <Loading />}
          {alerts.data && (
            <>
              <div className="card-head">
                <div>
                  <h2>Liste des alertes</h2>
                  <p className="card-sub">
                    {alerts.data.total} alerte{alerts.data.total > 1 ? "s" : ""}
                    {filters.status ? ` au statut « ${STATUS_LABELS[filters.status]} »` : " au total"}
                  </p>
                </div>
              </div>
              {alerts.data.items.length > 0 ? (
                <table className="clickable">
                  <thead>
                    <tr>
                      <th>Image</th>
                      <th>Date</th>
                      <th className="col-optional">Zone</th>
                      <th>Personne</th>
                      <th>EPI</th>
                      <th className="col-optional">Confiance</th>
                      <th>Statut</th>
                    </tr>
                  </thead>
                  <tbody>
                    {alerts.data.items.map((a) => (
                      <tr
                        key={a.alert_id}
                        className={selected === a.alert_id ? "selected" : ""}
                        onClick={() => setSelected(a.alert_id)}
                      >
                        <td>
                          <EvidenceThumb key={a.alert_id} alertId={a.alert_id} available={a.evidence_available} />
                        </td>
                        <td>{formatDate(a.timestamp)}</td>
                        <td className="col-optional">{zoneName(a.zone_id)}</td>
                        <td>{a.person_label}</td>
                        <td>
                          {a.corrected_ppe ? `${ppeLabel(a.ppe)} → ${ppeLabel(a.corrected_ppe)}` : ppeLabel(a.ppe)}
                        </td>
                        <td className="col-optional">{Math.round(a.confidence * 100)} %</td>
                        <td>
                          <StatusBadge status={a.status} />
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              ) : (
                <p className="muted">Aucune alerte pour ces filtres.</p>
              )}
              {pages > 1 && (
                <div className="pager">
                  <button className="button-ghost" disabled={page <= 1} onClick={() => setPage(page - 1)}>
                    Précédente
                  </button>
                  <span>Page {page} / {pages}</span>
                  <button className="button-ghost" disabled={page >= pages} onClick={() => setPage(page + 1)}>
                    Suivante
                  </button>
                </div>
              )}
            </>
          )}
        </div>
        {selected && (
          <AlertDetail
            key={selected}
            alertId={selected}
            zoneName={zoneName}
            onClose={() => setSelected(null)}
            onChanged={refresh}
          />
        )}
      </div>
    </section>
  );
}

function AlertDetail({ alertId, zoneName, onClose, onChanged }) {
  const [version, setVersion] = useState(0);
  const loadAlert = useCallback(() => getAlert(alertId, version), [alertId, version]);
  const detail = useLoad(loadAlert);
  const [error, setError] = useState(null);
  const [busy, setBusy] = useState(false);

  const act = async (action) => {
    setBusy(true);
    setError(null);
    try {
      await action();
      setVersion((v) => v + 1);
      onChanged();
    } catch (e) {
      setError(e);
    } finally {
      setBusy(false);
    }
  };

  const a = detail.data;
  return (
    <div className="card detail">
      <div className="detail-head">
        <h2>Détail de l'alerte</h2>
        <button className="button-ghost" onClick={onClose}>Fermer</button>
      </div>
      {!a && detail.loading && <Loading />}
      <ErrorMessage error={detail.error ?? error} />
      {a && (
        <>
          {a.evidence_available ? (
            <EvidenceImage key={`${a.alert_id}-${version}`} src={`${evidenceUrl(a.alert_id)}?v=${version}`} />
          ) : (
            <p className="message">
              Image justificative supprimée{a.evidence_deleted_at ? ` le ${formatDate(a.evidence_deleted_at)}` : ""}.
            </p>
          )}
          <dl className="facts">
            <dt>Statut</dt>
            <dd><StatusBadge status={a.status} /></dd>
            <dt>EPI signalé</dt>
            <dd>{ppeLabel(a.ppe)}{a.corrected_ppe && ` → corrigé en ${ppeLabel(a.corrected_ppe)}`}</dd>
            <dt>Personne</dt>
            <dd>{a.person_label} (identifiant temporaire, aucune identité)</dd>
            <dt>Zone</dt>
            <dd>{zoneName(a.zone_id)} · EPI obligatoires : {a.session.zone_rules.required_ppe.map(ppeLabel).join(", ")}</dd>
            <dt>Date</dt>
            <dd>{formatDate(a.timestamp)}{a.session.source_type !== "image" && ` · à ${a.video_time_s.toFixed(1)} s`}</dd>
            <dt>Confiance</dt>
            <dd>{Math.round(a.confidence * 100)} %</dd>
          </dl>

          <ValidationForm busy={busy} onSubmit={(decision) => act(() => validateAlert(a.alert_id, decision))} />

          {a.validations.length > 0 && (
            <>
              <h3>Historique des décisions</h3>
              <ul className="plain-list history">
                {a.validations.map((v, i) => (
                  <li key={i}>
                    <StatusBadge status={v.decision} /> {formatDate(v.validated_at)} par {v.validated_by ?? "?"}
                    {v.corrected_ppe && ` · EPI réel : ${ppeLabel(v.corrected_ppe)}`}
                    {v.reject_reason && ` · ${REJECT_REASONS[v.reject_reason]?.replace(" (commentaire obligatoire)", "")}`}
                    {v.comment && <div className="muted">« {v.comment} »</div>}
                  </li>
                ))}
              </ul>
            </>
          )}

          <EvidenceTools alert={a} busy={busy} act={act} />
        </>
      )}
    </div>
  );
}

function ValidationForm({ busy, onSubmit }) {
  const [decision, setDecision] = useState("confirmed");
  const [reason, setReason] = useState("ppe_worn_not_detected");
  const [correctedPpe, setCorrectedPpe] = useState("vest");
  const [comment, setComment] = useState("");

  const submit = (event) => {
    event.preventDefault();
    const body = { decision, comment: comment.trim() || null };
    if (decision === "rejected") body.reject_reason = reason;
    if (decision === "corrected") body.corrected_ppe = correctedPpe;
    onSubmit(body);
    setComment("");
  };

  return (
    <form className="validation" onSubmit={submit}>
      <h3>Décision</h3>
      <div className="choice">
        {[
          ["confirmed", "Confirmer", "l'EPI manque vraiment"],
          ["rejected", "Rejeter", "fausse alerte"],
          ["corrected", "Corriger", "non-conformité réelle, autre EPI"],
        ].map(([value, label, hint]) => (
          <label key={value} className={decision === value ? "chip active" : "chip"}>
            <input type="radio" name="decision" value={value} checked={decision === value}
              onChange={() => setDecision(value)} />
            {label} <small>({hint})</small>
          </label>
        ))}
      </div>
      {decision === "rejected" && (
        <label>
          Motif
          <select value={reason} onChange={(e) => setReason(e.target.value)}>
            {Object.entries(REJECT_REASONS).map(([value, label]) => (
              <option key={value} value={value}>{label}</option>
            ))}
          </select>
        </label>
      )}
      {decision === "corrected" && (
        <label>
          EPI réellement manquant
          <select value={correctedPpe} onChange={(e) => setCorrectedPpe(e.target.value)}>
            {Object.entries(PPE_LABELS).map(([value, label]) => (
              <option key={value} value={value}>{label}</option>
            ))}
          </select>
        </label>
      )}
      <label>
        Commentaire {decision === "rejected" && reason === "other" ? "(obligatoire)" : "(facultatif)"}
        <textarea value={comment} onChange={(e) => setComment(e.target.value)} maxLength={1000} rows={2}
          required={decision === "rejected" && reason === "other"} />
      </label>
      <button type="submit" disabled={busy}>{busy ? "Enregistrement…" : "Enregistrer la décision"}</button>
    </form>
  );
}

// Conservation pour incident et suppression manuelle de l'image (ADR 025).
function EvidenceTools({ alert, busy, act }) {
  const [reason, setReason] = useState("");
  const hold = alert.evidence_hold && !alert.evidence_hold.released_at ? alert.evidence_hold : null;

  return (
    <div className="evidence-tools">
      <h3>Image justificative</h3>
      {hold ? (
        <>
          <p className="message">
            Conservée pour incident depuis le {formatDate(hold.held_at)} par {hold.held_by ?? "?"} : « {hold.reason} ».
            Elle ne sera pas supprimée automatiquement.
          </p>
          <button className="button-ghost" disabled={busy} onClick={() => act(() => releaseEvidence(alert.alert_id))}>
            Lever la conservation
          </button>
        </>
      ) : alert.evidence_available ? (
        <>
          <p className="muted">Supprimée automatiquement après la durée de conservation (1 an), sauf conservation pour incident.</p>
          <div className="form-row">
            <input placeholder="Motif (ex. accident du 22/12, enquête en cours)" value={reason}
              onChange={(e) => setReason(e.target.value)} maxLength={500} />
            <button className="button-ghost" disabled={busy || !reason.trim()}
              onClick={() => act(() => holdEvidence(alert.alert_id, reason.trim()))}>
              Conserver pour incident
            </button>
            <button className="button-danger" disabled={busy}
              onClick={() => window.confirm("Supprimer définitivement cette image ?") &&
                act(() => deleteEvidence(alert.alert_id))}>
              Supprimer l'image
            </button>
          </div>
        </>
      ) : null}
    </div>
  );
}

// Image justificative en grand ; message clair si le fichier n'est plus sur le disque.
function EvidenceImage({ src }) {
  const [failed, setFailed] = useState(false);
  if (failed) return <p className="message">Image justificative introuvable sur le serveur.</p>;
  return <img className="evidence" src={src} alt="Image justificative" onError={() => setFailed(true)} />;
}
