import { useCallback, useState } from "react";
import { createZone, deleteZone, listZones, updateZone } from "../api/client";
import { Plus } from "lucide-react";
import { ActivePill, ErrorMessage, Loading } from "../components/ui";
import { PPE_LABELS, formatDate, ppeLabel } from "../lib/labels";
import { useLoad } from "../lib/useLoad";

const EMPTY = { zone_id: "", name: "", required_ppe: ["helmet", "vest"], conf_threshold: 0.4, persistence_s: 2,
  cooldown_s: 60, active: true };

// Zones et règles d'EPI (C3), réservé à l'administrateur. Une modification compte dès la session
// d'analyse suivante ; une zone déjà utilisée se désactive au lieu de se supprimer.
export default function ZonesPage() {
  const [reloadKey, setReloadKey] = useState(0);
  const loadZones = useCallback(() => listZones(false, reloadKey), [reloadKey]);
  const zones = useLoad(loadZones);
  const [editing, setEditing] = useState(null); // null, "new" ou zone_id
  const [message, setMessage] = useState(null);
  const [error, setError] = useState(null);

  const reload = () => setReloadKey((k) => k + 1);
  const remove = async (zone) => {
    if (!window.confirm(`Supprimer la zone « ${zone.name} » ?`)) return;
    setError(null);
    try {
      await deleteZone(zone.zone_id);
      setMessage(`Zone « ${zone.name} » supprimée.`);
      reload();
    } catch (e) {
      setError(e.status === 409 ? new Error("Zone déjà utilisée par des analyses : désactivez-la au lieu de la supprimer.") : e);
    }
  };

  return (
    <section>
      {message && <p className="message message-ok">{message}</p>}
      <ErrorMessage error={error ?? zones.error} />

      {editing && (
        <ZoneForm
          key={editing}
          initial={editing === "new" ? EMPTY : zones.data.find((z) => z.zone_id === editing)}
          isNew={editing === "new"}
          onCancel={() => setEditing(null)}
          onSaved={(zone) => {
            setEditing(null);
            setMessage(`Zone « ${zone.name} » enregistrée : prise en compte dès la prochaine analyse.`);
            reload();
          }}
        />
      )}

      <div className="card">
        <div className="card-head">
          <div>
            <h2>Zones configurées</h2>
            {zones.data && <p className="card-sub">{zones.data.length} zone{zones.data.length > 1 ? "s" : ""}, dont {zones.data.filter((z) => z.active).length} active{zones.data.filter((z) => z.active).length > 1 ? "s" : ""}</p>}
          </div>
          <button onClick={() => { setEditing("new"); setMessage(null); }} disabled={editing === "new"}>
            <Plus aria-hidden="true" /> Nouvelle zone
          </button>
        </div>
        {zones.loading && !zones.data && <Loading />}
        {zones.data && (
          <table>
            <thead>
              <tr>
                <th>Zone</th>
                <th>EPI obligatoires</th>
                <th>Seuil</th>
                <th>Persistance</th>
                <th>Délai entre alertes</th>
                <th>État</th>
                <th>Modifiée</th>
                <th />
              </tr>
            </thead>
            <tbody>
              {zones.data.map((z) => (
                <tr key={z.zone_id} className={z.active ? "" : "inactive"}>
                  <td><strong>{z.name}</strong><div className="muted small">{z.zone_id}</div></td>
                  <td>{z.required_ppe.map(ppeLabel).join(", ")}</td>
                  <td className="num">{String(z.conf_threshold).replace(".", ",")}</td>
                  <td className="num">{z.persistence_s} s</td>
                  <td className="num">{z.cooldown_s} s</td>
                  <td><ActivePill active={z.active} /></td>
                  <td className="small">{formatDate(z.updated_at)}{z.updated_by && <div className="muted">par {z.updated_by}</div>}</td>
                  <td>
                    <div className="actions">
                    <button className="button-ghost" onClick={() => { setEditing(z.zone_id); setMessage(null); }}>Modifier</button>
                    <button className="button-danger" onClick={() => remove(z)}>Supprimer</button>
                    </div>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </div>
    </section>
  );
}

function ZoneForm({ initial, isNew, onCancel, onSaved }) {
  const [zone, setZone] = useState(initial);
  const [error, setError] = useState(null);
  const [saving, setSaving] = useState(false);
  const set = (key, value) => setZone({ ...zone, [key]: value });
  const togglePpe = (ppe) =>
    set("required_ppe", zone.required_ppe.includes(ppe) ? zone.required_ppe.filter((p) => p !== ppe) : [...zone.required_ppe, ppe]);

  const submit = async (event) => {
    event.preventDefault();
    setSaving(true);
    setError(null);
    const body = {
      name: zone.name, required_ppe: zone.required_ppe, conf_threshold: Number(zone.conf_threshold),
      persistence_s: Number(zone.persistence_s), cooldown_s: Number(zone.cooldown_s), active: zone.active,
    };
    try {
      onSaved(isNew ? await createZone({ ...body, zone_id: zone.zone_id }) : await updateZone(zone.zone_id, body));
    } catch (e) {
      setError(e);
    } finally {
      setSaving(false);
    }
  };

  return (
    <form className="card form-grid" onSubmit={submit}>
      <h2>{isNew ? "Nouvelle zone" : `Modifier « ${initial.name} »`}</h2>
      <label>
        Identifiant
        <input value={zone.zone_id} onChange={(e) => set("zone_id", e.target.value)} disabled={!isNew} required
          pattern="[a-z0-9-]{2,32}" title="minuscules, chiffres et -, 2 à 32 caractères" />
      </label>
      <label>
        Nom affiché
        <input value={zone.name} onChange={(e) => set("name", e.target.value)} maxLength={80} required />
      </label>
      <fieldset>
        <legend>EPI obligatoires</legend>
        {Object.entries(PPE_LABELS).map(([ppe, label]) => (
          <label key={ppe} className="inline">
            <input type="checkbox" checked={zone.required_ppe.includes(ppe)} onChange={() => togglePpe(ppe)} /> {label}
          </label>
        ))}
      </fieldset>
      <label>
        Seuil de confiance <small className="muted">(conseillé 0,25 à 0,60)</small>
        <input type="number" step="0.01" min="0.01" max="0.99" value={zone.conf_threshold}
          onChange={(e) => set("conf_threshold", e.target.value)} required />
      </label>
      <label>
        Persistance avant alerte (s)
        <input type="number" step="0.5" min="0" value={zone.persistence_s} onChange={(e) => set("persistence_s", e.target.value)} required />
      </label>
      <label>
        Délai entre deux alertes (s)
        <input type="number" step="1" min="0" value={zone.cooldown_s} onChange={(e) => set("cooldown_s", e.target.value)} required />
      </label>
      <label className="inline">
        <input type="checkbox" checked={zone.active} onChange={(e) => set("active", e.target.checked)} /> Zone active
      </label>
      <ErrorMessage error={error} />
      <div className="form-actions">
        <button type="submit" disabled={saving || zone.required_ppe.length === 0}>{saving ? "Enregistrement…" : "Enregistrer"}</button>
        <button type="button" className="button-ghost" onClick={onCancel}>Annuler</button>
      </div>
    </form>
  );
}
