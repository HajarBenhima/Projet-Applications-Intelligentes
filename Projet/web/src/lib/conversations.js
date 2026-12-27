import { useCallback, useEffect, useRef, useState } from "react";

// Conversations de l'assistant, gardées dans ce navigateur (localStorage), par compte.
// Le serveur ne stocke pas les conversations : elles ne suivent pas l'utilisateur sur un autre poste.
const MAX_CONVERSATIONS = 50;
const storageKey = (username) => `safety.assistant.v1.${username}`;

const newId = () => (crypto.randomUUID ? crypto.randomUUID() : `${Date.now()}-${Math.random().toString(16).slice(2)}`);

function load(username) {
  try {
    const raw = JSON.parse(localStorage.getItem(storageKey(username)) ?? "[]");
    return Array.isArray(raw) ? raw : [];
  } catch {
    return [];
  }
}

function save(username, conversations) {
  try {
    localStorage.setItem(storageKey(username), JSON.stringify(conversations.slice(0, MAX_CONVERSATIONS)));
  } catch {
    // Stockage plein ou désactivé : la conversation reste utilisable jusqu'au rechargement.
  }
}

const titleFrom = (text) => (text.length > 60 ? `${text.slice(0, 57).trimEnd()}…` : text);

// Groupes de la barre latérale : Aujourd'hui, Hier, 7 jours, 30 jours, plus ancien.
export function groupByDate(conversations, now = new Date()) {
  const startOfDay = new Date(now.getFullYear(), now.getMonth(), now.getDate()).getTime();
  const day = 86400000;
  const groups = [
    ["Aujourd'hui", (t) => t >= startOfDay],
    ["Hier", (t) => t >= startOfDay - day],
    ["7 derniers jours", (t) => t >= startOfDay - 7 * day],
    ["30 derniers jours", (t) => t >= startOfDay - 30 * day],
    ["Plus ancien", () => true],
  ];
  const out = groups.map(([label]) => ({ label, items: [] }));
  conversations.forEach((c) => {
    const index = groups.findIndex(([, test]) => test(c.updatedAt));
    out[index].items.push(c);
  });
  return out.filter((g) => g.items.length);
}

// État et actions des conversations. `ask(source, question)` appelle le serveur.
export function useConversations(username, askFn) {
  const [conversations, setConversations] = useState(() => load(username));
  const [activeId, setActiveId] = useState(null);
  const [pending, setPending] = useState(null); // { conversationId, source, question, startedAt }
  const busy = useRef(false);

  useEffect(() => save(username, conversations), [username, conversations]);

  const update = useCallback((id, change) => {
    setConversations((list) => {
      const target = list.find((c) => c.id === id);
      if (!target) return list;
      const next = { ...change(target), updatedAt: Date.now() };
      return [next, ...list.filter((c) => c.id !== id)];
    });
  }, []);

  // Envoie une question ; `withUserMessage` vaut faux pour « Régénérer » et « Réessayer ».
  const run = useCallback(async (conversationId, source, question) => {
    busy.current = true;
    setPending({ conversationId, source, question, startedAt: Date.now() });
    const started = performance.now();
    let message;
    try {
      const answer = await askFn(source, question);
      message = { id: newId(), role: "assistant", source, question, answer, seconds: (performance.now() - started) / 1000, at: Date.now() };
    } catch (error) {
      message = { id: newId(), role: "error", source, question, text: error?.message ?? String(error), at: Date.now() };
    }
    update(conversationId, (c) => ({ ...c, messages: [...c.messages, message] }));
    setPending(null);
    busy.current = false;
  }, [askFn, update]);

  const send = useCallback((text, source) => {
    const question = text.trim();
    if (!question || busy.current) return false;
    const userMessage = { id: newId(), role: "user", text: question, source, at: Date.now() };
    let id = activeId;
    if (!id || !conversations.some((c) => c.id === id)) {
      id = newId();
      const conversation = { id, title: titleFrom(question), source, messages: [userMessage], createdAt: Date.now(), updatedAt: Date.now() };
      setConversations((list) => [conversation, ...list]);
      setActiveId(id);
    } else {
      update(id, (c) => ({ ...c, source, messages: [...c.messages, userMessage] }));
    }
    run(id, source, question);
    return true;
  }, [activeId, conversations, run, update]);

  // Retire la dernière réponse (ou erreur) et repose la même question.
  const regenerate = useCallback((conversationId) => {
    if (busy.current) return;
    const conversation = conversations.find((c) => c.id === conversationId);
    const last = conversation?.messages.at(-1);
    if (!last || last.role === "user") return;
    update(conversationId, (c) => ({ ...c, messages: c.messages.slice(0, -1) }));
    run(conversationId, last.source, last.question);
  }, [conversations, run, update]);

  // Modifie la dernière question : la réponse qui suivait est remplacée par une nouvelle.
  const editLast = useCallback((conversationId, text) => {
    const question = text.trim();
    if (!question || busy.current) return;
    const conversation = conversations.find((c) => c.id === conversationId);
    if (!conversation) return;
    const index = conversation.messages.findLastIndex((m) => m.role === "user");
    if (index < 0) return;
    const source = conversation.messages[index].source;
    update(conversationId, (c) => ({
      ...c,
      title: index === 0 ? titleFrom(question) : c.title,
      messages: [...c.messages.slice(0, index), { ...c.messages[index], text: question, at: Date.now() }],
    }));
    run(conversationId, source, question);
  }, [conversations, run, update]);

  const remove = useCallback((id) => {
    const removed = conversations.find((c) => c.id === id) ?? null;
    setConversations((list) => list.filter((c) => c.id !== id));
    setActiveId((current) => (current === id ? null : current));
    return removed;
  }, [conversations]);

  const restore = useCallback((conversation) => {
    setConversations((list) => [...list, conversation].sort((a, b) => b.updatedAt - a.updatedAt));
  }, []);

  const clearAll = useCallback(() => {
    setConversations([]);
    setActiveId(null);
  }, []);

  return { conversations, activeId, setActiveId, pending, send, regenerate, editLast, remove, restore, clearAll };
}
