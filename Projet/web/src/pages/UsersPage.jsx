import { useCallback, useState } from "react";
import { createUser, listUsers, updateUser } from "../api/client";
import { useAuth } from "../auth/context";
import { ErrorMessage, Loading } from "../components/ui";
import { ROLE_LABELS, formatDate } from "../lib/labels";
import { useLoad } from "../lib/useLoad";

// Comptes (CDC §2), réservé à l'administrateur. Un compte se désactive, il n'est jamais supprimé
// (l'historique des validations garde son auteur).
export default function UsersPage() {
  const { user: me } = useAuth();
  const [reloadKey, setReloadKey] = useState(0);
  const loadUsers = useCallback(() => listUsers(reloadKey), [reloadKey]);
  const users = useLoad(loadUsers);
  const [form, setForm] = useState({ username: "", password: "", role: "hse" });
  const [error, setError] = useState(null);
  const [message, setMessage] = useState(null);
  const [busy, setBusy] = useState(false);

  const run = async (action, success) => {
    setBusy(true);
    setError(null);
    setMessage(null);
    try {
      await action();
      setMessage(success);
      setReloadKey((k) => k + 1);
      return true;
    } catch (e) {
      setError(e);
      return false;
    } finally {
      setBusy(false);
    }
  };

  const create = async (event) => {
    event.preventDefault();
    const ok = await run(() => createUser({ ...form, username: form.username.trim() }), `Compte « ${form.username.trim()} » créé.`);
    if (ok) setForm({ username: "", password: "", role: "hse" });
  };

  const resetPassword = (u) => {
    const password = window.prompt(`Nouveau mot de passe pour ${u.username} (10 caractères minimum) :`);
    if (password) run(() => updateUser(u.id, { password }), `Mot de passe de ${u.username} modifié.`);
  };

  return (
    <section>
      <h1>Utilisateurs</h1>
      <form className="card form-row" onSubmit={create}>
        <label>
          Identifiant
          <input value={form.username} onChange={(e) => setForm({ ...form, username: e.target.value })} required />
        </label>
        <label>
          Mot de passe <small className="muted">(10 caractères minimum)</small>
          <input type="password" value={form.password} onChange={(e) => setForm({ ...form, password: e.target.value })}
            minLength={10} autoComplete="new-password" required />
        </label>
        <label>
          Rôle
          <select value={form.role} onChange={(e) => setForm({ ...form, role: e.target.value })}>
            {Object.entries(ROLE_LABELS).map(([value, label]) => <option key={value} value={value}>{label}</option>)}
          </select>
        </label>
        <button type="submit" disabled={busy}>Créer le compte</button>
      </form>
      {message && <p className="message message-ok">{message}</p>}
      <ErrorMessage error={error ?? users.error} />

      <div className="card">
        {users.loading && !users.data && <Loading />}
        {users.data && (
          <table>
            <thead>
              <tr><th>Identifiant</th><th>Rôle</th><th>État</th><th>Créé le</th><th /></tr>
            </thead>
            <tbody>
              {users.data.map((u) => (
                <tr key={u.id} className={u.active ? "" : "inactive"}>
                  <td>{u.username}{u.id === me.id && <span className="muted"> (vous)</span>}</td>
                  <td>{ROLE_LABELS[u.role] ?? u.role}</td>
                  <td>{u.active ? "Actif" : "Désactivé"}</td>
                  <td>{formatDate(u.created_at)}</td>
                  <td>
                    <div className="actions">
                    <button className="button-ghost" disabled={busy} onClick={() => resetPassword(u)}>Mot de passe</button>
                    {u.id !== me.id && (
                      <button className={u.active ? "button-danger" : "button-ghost"} disabled={busy}
                        onClick={() => run(() => updateUser(u.id, { active: !u.active }),
                          `Compte ${u.username} ${u.active ? "désactivé" : "réactivé"}.`)}>
                        {u.active ? "Désactiver" : "Réactiver"}
                      </button>
                    )}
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
