import { PanelLeftClose, Search, Settings, SquarePen, Trash2, X } from "lucide-react";
import { useMemo, useState } from "react";
import { groupByDate } from "../../lib/conversations";
import { IconButton } from "../ui";

// Liste des conversations : recherche, groupes par date, suppression (annulable), réglages.
export default function Sidebar({ conversations, activeId, onSelect, onNew, onDelete, onSettings, onCollapse, mobile }) {
  const [query, setQuery] = useState("");
  const groups = useMemo(() => {
    const q = query.trim().toLowerCase();
    const list = q
      ? conversations.filter((c) => c.title.toLowerCase().includes(q)
        || c.messages.some((m) => (m.text ?? m.answer?.answer ?? "").toLowerCase().includes(q)))
      : conversations;
    return groupByDate(list);
  }, [conversations, query]);

  return (
    <aside className="conv-sidebar" aria-label="Conversations">
      <div className="conv-top">
        <button type="button" className="conv-new" onClick={onNew}>
          <SquarePen aria-hidden="true" /> Nouvelle conversation
        </button>
        <IconButton label={mobile ? "Fermer" : "Masquer la liste"} icon={mobile ? X : PanelLeftClose} onClick={onCollapse} tipSide="bottom" />
      </div>
      <label className="conv-search">
        <Search aria-hidden="true" />
        <input type="search" value={query} onChange={(e) => setQuery(e.target.value)} placeholder="Rechercher"
          aria-label="Rechercher dans les conversations" />
      </label>

      <nav className="conv-list">
        {conversations.length === 0 && (
          <p className="conv-empty">Vos conversations apparaîtront ici.</p>
        )}
        {conversations.length > 0 && groups.length === 0 && <p className="conv-empty">Aucun résultat pour « {query} ».</p>}
        {groups.map((g) => (
          <section key={g.label} className="conv-group">
            <h3>{g.label}</h3>
            <ul>
              {g.items.map((c) => (
                <li key={c.id} className={c.id === activeId ? "conv-item is-active" : "conv-item"}>
                  <button type="button" className="conv-link" onClick={() => onSelect(c.id)} aria-current={c.id === activeId ? "page" : undefined}>
                    {c.title}
                  </button>
                  <IconButton label="Supprimer" icon={Trash2} className="conv-delete" onClick={() => onDelete(c.id)} />
                </li>
              ))}
            </ul>
          </section>
        ))}
      </nav>

      <div className="conv-foot">
        <button type="button" className="conv-settings" onClick={onSettings}>
          <Settings aria-hidden="true" /> Paramètres
        </button>
      </div>
    </aside>
  );
}
