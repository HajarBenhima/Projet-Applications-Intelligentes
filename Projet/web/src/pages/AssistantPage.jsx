import { BookOpen, Bot, Send } from "lucide-react";
import { useEffect, useState } from "react";
import { askData, askKnowledge } from "../api/client";
import { ErrorMessage } from "../components/ui";
import { PPE_LABELS, STATUS_LABELS } from "../lib/labels";

const TABS = {
  data: {
    label: "Résultats d'analyse",
    icon: Bot,
    intro: "Questions sur les résultats enregistrés : les chiffres viennent des mêmes requêtes que le dashboard.",
    ask: askData,
    examples: [
      "Quel est le taux de conformité cette semaine ?",
      "Quel EPI manque le plus ?",
      "Combien de personnes ne portent pas de casque au chantier ?",
      "Combien d'alertes sont en attente ?",
      "Quelle zone est la moins conforme ?",
    ],
  },
  knowledge: {
    label: "Documents de sécurité",
    icon: BookOpen,
    intro: "Questions sur les règles de sécurité : réponses tirées des documents indexés, avec le document et la page.",
    ask: askKnowledge,
    examples: [
      "Quand le port du casque est-il obligatoire ?",
      "L'employeur peut-il faire payer les EPI ?",
      "Quelles sont les obligations de l'employeur pour les EPI ?",
    ],
  },
};

// Assistant (CDC §4) : Data Assistant (ADR 024) et assistant documentaire (RAG, C5).
// Une réponse du modèle local prend ~30–40 s sur CPU : un indicateur de chargement est affiché.
export default function AssistantPage() {
  const [tab, setTab] = useState("data");
  const [history, setHistory] = useState({ data: [], knowledge: [] });
  const [question, setQuestion] = useState("");
  const [pending, setPending] = useState(null); // {tab, question, startedAt}
  const [error, setError] = useState(null);

  const ask = async (text) => {
    const q = text.trim();
    if (!q || pending) return;
    const current = tab;
    setPending({ tab: current, question: q, startedAt: Date.now() });
    setError(null);
    setQuestion("");
    const startedAt = performance.now();
    try {
      const answer = await TABS[current].ask(q);
      const seconds = (performance.now() - startedAt) / 1000;
      setHistory((h) => ({ ...h, [current]: [{ question: q, answer, seconds }, ...h[current]] }));
    } catch (e) {
      setError(e);
      setQuestion(q);
    } finally {
      setPending(null);
    }
  };

  const config = TABS[tab];
  return (
    <section>
      <h1>Assistant</h1>
      <div className="tabs">
        {Object.entries(TABS).map(([key, t]) => (
          <button key={key} className={tab === key ? "tab active" : "tab"} onClick={() => setTab(key)}>
            <t.icon aria-hidden="true" /> {t.label}
          </button>
        ))}
      </div>

      <div className="card">
        <p className="muted">{config.intro}</p>
        <form className="ask" onSubmit={(e) => { e.preventDefault(); ask(question); }}>
          <input value={question} onChange={(e) => setQuestion(e.target.value)} maxLength={500}
            placeholder="Posez votre question…" disabled={Boolean(pending)} />
          <button type="submit" disabled={!question.trim() || Boolean(pending)}><Send aria-hidden="true" /> Envoyer</button>
        </form>
        <div className="examples">
          {config.examples.map((ex) => (
            <button key={ex} className="chip" onClick={() => ask(ex)} disabled={Boolean(pending)}>{ex}</button>
          ))}
        </div>
        <ErrorMessage error={error} />
      </div>

      {pending?.tab === tab && <Waiting pending={pending} />}
      {history[tab].map((item, i) => (
        <div key={history[tab].length - i} className="card qa">
          <p className="question">{item.question}</p>
          {tab === "data" ? <DataAnswer a={item.answer} /> : <KnowledgeAnswer a={item.answer} />}
          <ResponseTime seconds={item.seconds} by={responseSource(tab, item.answer)} />
        </div>
      ))}
    </section>
  );
}

function Waiting({ pending }) {
  const [now, setNow] = useState(() => Date.now());
  useEffect(() => {
    const timer = setInterval(() => setNow(Date.now()), 1000);
    return () => clearInterval(timer);
  }, []);
  const seconds = Math.max(0, Math.round((now - pending.startedAt) / 1000));
  return (
    <div className="card qa">
      <p className="question">{pending.question}</p>
      <p className="loading">
        <span className="spinner" aria-hidden="true" /> Réponse en cours… {seconds} s
        <span className="muted"> (le modèle local peut prendre 30 à 40 secondes)</span>
      </p>
    </div>
  );
}

// Temps de réponse mesuré dans le navigateur (de l'envoi à la réponse), et qui a rédigé la réponse.
function responseSource(tab, a) {
  if (tab === "data") {
    if (!a.understood || !a.data) return null;
    return a.phrased_by === "llm" ? "rédigée par le modèle de langage" : "calculée sans le modèle de langage";
  }
  return a.answer.startsWith("Le modèle de langage n'est pas disponible") ? "extraits des documents (mode de secours)" : null;
}

function ResponseTime({ seconds, by }) {
  const value = seconds < 10 ? seconds.toFixed(1) : Math.round(seconds);
  return (
    <p className="response-time">
      Réponse en {String(value).replace(".", ",")} s{by && ` · ${by}`}
    </p>
  );
}

const COLUMN_LABELS = {
  ppe: "EPI", validated: "Validées", pending: "En attente", rejected: "Rejetées", total: "Total",
  persons_with_alert: "Personnes sans l'EPI", persons_analysed: "Personnes analysées",
  non_compliance_rate: "Taux sans l'EPI", day: "Jour", name: "Zone", zone_id: "Zone", persons: "Personnes",
  compliant: "Conformes", non_compliant: "Non conformes", uncertain: "Incertaines", compliance_rate: "Taux de conformité",
  alerts_total: "Alertes", alerts_validated: "Validées", alerts_pending: "En attente", reject_reason: "Motif",
  count: "Nombre", sessions: "Sessions", confirmed: "Confirmées", corrected: "Corrigées",
  persons_validated: "Personnes (validées)", checked: "Vérifiées", false_alert_rate: "Taux de fausses alertes",
};

function cell(key, value) {
  if (value === null || value === undefined) return "—";
  if (key === "ppe") return PPE_LABELS[value] ?? value;
  if (key in STATUS_LABELS && typeof value === "string") return STATUS_LABELS[value];
  if (key.endsWith("rate") && typeof value === "number") return `${Math.round(value * 100)} %`;
  return String(value);
}

function DataTable({ rows }) {
  const columns = Object.keys(rows[0]).filter((c) => c !== "zone_id" || !("name" in rows[0]));
  return (
    <table className="small">
      <thead>
        <tr>{columns.map((c) => <th key={c}>{COLUMN_LABELS[c] ?? c}</th>)}</tr>
      </thead>
      <tbody>
        {rows.map((row, i) => (
          <tr key={i}>{columns.map((c) => <td key={c}>{cell(c, row[c])}</td>)}</tr>
        ))}
      </tbody>
    </table>
  );
}

// Données brutes de la requête, pour que le responsable HSE vérifie d'où vient le chiffre.
function DataView({ data }) {
  const tables = [];
  const values = [];
  const walk = (obj) => {
    Object.entries(obj).forEach(([key, value]) => {
      if (Array.isArray(value)) {
        if (value.length && typeof value[0] === "object") tables.push([key, value]);
      } else if (value && typeof value === "object") walk(value);
      else if (key !== "timezone") values.push([key, value]);
    });
  };
  walk(data);
  return (
    <details className="data-view">
      <summary>Voir les données</summary>
      {values.length > 0 && (
        <dl className="facts">
          {values.map(([k, v], i) => (
            <div key={`${k}-${i}`} className="fact"><dt>{COLUMN_LABELS[k] ?? k}</dt><dd>{cell(k, v)}</dd></div>
          ))}
        </dl>
      )}
      {tables.map(([key, rows]) => <DataTable key={key} rows={rows} />)}
    </details>
  );
}

function DataAnswer({ a }) {
  const f = a.filters;
  return (
    <>
      <p className="answer">{a.answer}</p>
      {a.understood && f && (
        <p className="muted small">
          Requête : {a.intent_label} · Période : {f.period_label}
          {f.zone_name && ` · Zone : ${f.zone_name}`}
          {f.ppe && ` · EPI : ${PPE_LABELS[f.ppe]}`}
          {a.understood_by === "llm" && " · question interprétée par le modèle"}
        </p>
      )}
      {a.fallback_reason && (
        <p className="muted small">Réponse calculée sans le modèle de langage ({a.fallback_reason}).</p>
      )}
      {a.data && <DataView data={a.data} />}
    </>
  );
}

function KnowledgeAnswer({ a }) {
  return (
    <>
      <p className="answer">{a.answer}</p>
      {a.sources.length > 0 && (
        <ol className="sources">
          {a.sources.map((s, i) => (
            <li key={i}>
              <strong>{s.document}</strong>, page {s.page}
              <div className="muted small">« {s.excerpt} »</div>
            </li>
          ))}
        </ol>
      )}
      {!a.found && <p className="muted small">Information absente des documents indexés : aucune réponse inventée.</p>}
    </>
  );
}
