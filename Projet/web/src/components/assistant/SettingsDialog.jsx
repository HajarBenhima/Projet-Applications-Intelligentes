import { Monitor, Moon, Sun } from "lucide-react";
import { useState } from "react";
import { setThemePreference, useTheme } from "../../lib/theme";
import { Modal } from "../ui";

const THEMES = [
  ["light", "Clair", Sun],
  ["dark", "Sombre", Moon],
  ["system", "Système", Monitor],
];

export default function SettingsDialog({ onClose, count, onClearAll }) {
  const { preference } = useTheme();
  const [confirm, setConfirm] = useState(false);
  return (
    <Modal title="Paramètres" onClose={onClose}>
      <section className="setting">
        <div>
          <h3>Thème</h3>
          <p>« Système » suit le réglage clair ou sombre de votre appareil.</p>
        </div>
        <div className="segmented" role="radiogroup" aria-label="Thème">
          {THEMES.map(([value, label, Icon]) => (
            <button key={value} type="button" role="radio" aria-checked={preference === value} aria-pressed={preference === value}
              onClick={() => setThemePreference(value)}>
              <Icon aria-hidden="true" /> {label}
            </button>
          ))}
        </div>
      </section>
      <section className="setting">
        <div>
          <h3>Historique</h3>
          <p>
            {count} conversation{count > 1 ? "s" : ""}, enregistrée{count > 1 ? "s" : ""} dans ce navigateur uniquement :
            elles ne sont ni envoyées au serveur ni visibles sur un autre poste.
          </p>
        </div>
        {confirm ? (
          <div className="setting-confirm">
            <button type="button" className="button-ghost" onClick={() => setConfirm(false)}>Annuler</button>
            <button type="button" className="button-danger" onClick={() => { onClearAll(); setConfirm(false); }}>Tout effacer</button>
          </div>
        ) : (
          <button type="button" className="button-danger" disabled={count === 0} onClick={() => setConfirm(true)}>
            Effacer l'historique
          </button>
        )}
      </section>
    </Modal>
  );
}
