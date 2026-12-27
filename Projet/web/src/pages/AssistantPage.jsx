import { ArrowDown, CornerDownRight, PanelLeftOpen, SquarePen } from "lucide-react";
import { useCallback, useEffect, useLayoutEffect, useRef, useState, useSyncExternalStore } from "react";
import { useAuth } from "../auth/context";
import Composer from "../components/assistant/Composer";
import { AssistantMessage, ErrorRow, Thinking, UserMessage } from "../components/assistant/Message";
import SettingsDialog from "../components/assistant/SettingsDialog";
import Sidebar from "../components/assistant/Sidebar";
import { SOURCES } from "../components/assistant/sources";
import { IconButton } from "../components/ui";
import { useConversations } from "../lib/conversations";
import "./assistant.css";

// Assistant (CDC §4) : Data Assistant (ADR 024) et assistant documentaire (RAG, C5), dans une
// interface de conversation. Le serveur répond question par question, sans streaming : l'attente
// est affichée avec le temps écoulé. Les conversations sont gardées dans ce navigateur.
const SIDEBAR_KEY = "safety.assistant.sidebar";
const mobileQuery = window.matchMedia("(max-width: 860px)");
const subscribeMobile = (listener) => {
  mobileQuery.addEventListener("change", listener);
  return () => mobileQuery.removeEventListener("change", listener);
};
const ask = (source, question) => SOURCES[source].ask(question);

function Footnote() {
  return (
    <p className="chat-footnote">
      Chaque question est traitée séparément. Vérifiez les chiffres importants dans le dashboard ou les alertes.
    </p>
  );
}

function Welcome({ source, onPick, composer }) {
  const examples = SOURCES[source].examples;
  return (
    <div className="welcome">
      <h2>Que voulez-vous savoir{"\u202f"}?</h2>
      <p className="welcome-lead">
        Interrogez vos résultats de conformité ou les documents de sécurité. Les chiffres sont calculés comme
        dans le dashboard ; les règles sont citées avec le document et la page.
      </p>
      {composer}
      <ul className="suggestions" aria-label="Exemples de questions">
        {examples.map((ex) => (
          <li key={ex}>
            <button type="button" onClick={() => onPick(ex)}>
              <CornerDownRight aria-hidden="true" /> {ex}
            </button>
          </li>
        ))}
      </ul>
    </div>
  );
}

export default function AssistantPage() {
  const { user } = useAuth();
  const chat = useConversations(user.username, ask);
  const { conversations, activeId, pending } = chat;
  const active = conversations.find((c) => c.id === activeId) ?? null;
  const mobile = useSyncExternalStore(subscribeMobile, () => mobileQuery.matches);

  const [source, setSource] = useState("data");
  const [sidebarOpen, setSidebarOpen] = useState(() => localStorage.getItem(SIDEBAR_KEY) !== "closed");
  const [drawerOpen, setDrawerOpen] = useState(false);
  const [settingsOpen, setSettingsOpen] = useState(false);
  const [toast, setToast] = useState(null); // { text, undo }
  const [atBottom, setAtBottom] = useState(true);
  const [scrolled, setScrolled] = useState(false);
  const scrollRef = useRef(null);
  const composerRef = useRef(null);
  const [mountedAt] = useState(() => Date.now());

  useEffect(() => localStorage.setItem(SIDEBAR_KEY, sidebarOpen ? "open" : "closed"), [sidebarOpen]);
  useEffect(() => {
    if (!toast) return undefined;
    const timer = setTimeout(() => setToast(null), 6000);
    return () => clearTimeout(timer);
  }, [toast]);
  useEffect(() => {
    if (!drawerOpen) return undefined;
    const onKey = (event) => event.key === "Escape" && setDrawerOpen(false);
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [drawerOpen]);

  const scrollToBottom = useCallback((behavior = "smooth") => {
    const el = scrollRef.current;
    if (el) el.scrollTo({ top: el.scrollHeight, behavior });
  }, []);

  // Suit le bas du fil quand un message arrive, sauf si l'utilisateur est remonté pour relire.
  const messageCount = active?.messages.length ?? 0;
  const showThinking = pending && pending.conversationId === activeId;
  useLayoutEffect(() => {
    if (atBottom) scrollToBottom(messageCount <= 1 ? "auto" : "smooth");
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [messageCount, showThinking]);
  useLayoutEffect(() => scrollToBottom("auto"), [activeId, scrollToBottom]);

  const onScroll = () => {
    const el = scrollRef.current;
    if (!el) return;
    setAtBottom(el.scrollHeight - el.scrollTop - el.clientHeight < 80);
    setScrolled(el.scrollTop > 2);
  };

  const select = (id) => {
    chat.setActiveId(id);
    const conversation = conversations.find((c) => c.id === id);
    if (conversation) setSource(conversation.source);
    setAtBottom(true);
    setDrawerOpen(false);
  };
  const newConversation = () => {
    chat.setActiveId(null);
    setAtBottom(true);
    setDrawerOpen(false);
    requestAnimationFrame(() => composerRef.current?.focus());
  };
  const remove = (id) => {
    const removed = chat.remove(id);
    if (removed) setToast({ text: "Conversation supprimée", undo: () => chat.restore(removed) });
  };
  const send = (text) => {
    const sent = chat.send(text, source);
    if (sent) setAtBottom(true);
    return sent;
  };

  const busy = Boolean(pending);
  const showSidebar = mobile ? drawerOpen : sidebarOpen;
  const composer = (
    <Composer ref={composerRef} source={source} onSourceChange={setSource} onSend={send} busy={busy} autoFocus={!mobile} />
  );
  const lastIndex = (active?.messages.length ?? 0) - 1;
  const lastUserIndex = active ? active.messages.findLastIndex((m) => m.role === "user") : -1;

  return (
    <div className={`chat-app${showSidebar ? " has-sidebar" : ""}${mobile ? " is-mobile" : ""}`}>
      {showSidebar && (
        <>
          {mobile && <div className="chat-scrim" onClick={() => setDrawerOpen(false)} aria-hidden="true" />}
          <Sidebar
            conversations={conversations}
            activeId={activeId}
            onSelect={select}
            onNew={newConversation}
            onDelete={remove}
            onSettings={() => setSettingsOpen(true)}
            onCollapse={() => (mobile ? setDrawerOpen(false) : setSidebarOpen(false))}
            mobile={mobile}
          />
        </>
      )}

      <section className="chat" aria-label="Conversation">
        <header className={scrolled && active ? "chat-head is-scrolled" : "chat-head"}>
          {!showSidebar && (
            <div className="chat-head-tools">
              <IconButton label="Afficher les conversations" icon={PanelLeftOpen} tipSide="bottom"
                onClick={() => (mobile ? setDrawerOpen(true) : setSidebarOpen(true))} />
              <IconButton label="Nouvelle conversation" icon={SquarePen} onClick={newConversation} tipSide="bottom" />
            </div>
          )}
          <h1 className={active ? "chat-title" : "chat-title is-hidden"}>{active?.title ?? "Nouvelle conversation"}</h1>
        </header>

        <div className="chat-scroll" ref={scrollRef} onScroll={onScroll}>
          {active ? (
            <div className="thread">
              {active.messages.map((m, i) => {
                const animate = m.at > mountedAt;
                if (m.role === "user") {
                  return (
                    <UserMessage key={m.id} message={m} animate={animate} canEdit={i === lastUserIndex && !busy}
                      onEdit={(text) => chat.editLast(active.id, text)} />
                  );
                }
                if (m.role === "error") {
                  return <ErrorRow key={m.id} message={m} isLast={i === lastIndex} busy={busy} onRetry={() => chat.regenerate(active.id)} />;
                }
                return (
                  <AssistantMessage key={m.id} message={m} animate={animate} isLast={i === lastIndex} busy={busy}
                    onRegenerate={() => chat.regenerate(active.id)} />
                );
              })}
              {showThinking && <Thinking pending={pending} />}
            </div>
          ) : (
            <Welcome source={source} composer={composer} onPick={(ex) => composerRef.current?.fill(ex)} />
          )}
        </div>

        {active && (
          <div className="chat-dock">
            {!atBottom && (
              <button type="button" className="to-bottom" onClick={() => { scrollToBottom(); setAtBottom(true); }}
                aria-label="Aller au dernier message">
                <ArrowDown aria-hidden="true" />
              </button>
            )}
            {composer}
            <Footnote />
          </div>
        )}
        {!active && <div className="chat-dock is-welcome"><Footnote /></div>}
      </section>

      {settingsOpen && (
        <SettingsDialog onClose={() => setSettingsOpen(false)} count={conversations.length} onClearAll={chat.clearAll} />
      )}
      {toast && (
        <div className="toast" role="status">
          {toast.text}
          {toast.undo && (
            <button type="button" onClick={() => { toast.undo(); setToast(null); }}>Annuler</button>
          )}
        </div>
      )}
    </div>
  );
}
