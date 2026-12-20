import { useEffect, useState } from "react";
import { API_URL, getHealth } from "./api/client";
import "./App.css";

const LABELS = { ready: "prêt", not_loaded: "non chargé", error: "erreur" };
const COMPONENTS = { vision: "Vision (détection, suivi)", rag: "Assistant documentaire (RAG)" };

export default function App() {
  const [health, setHealth] = useState(null);
  const [error, setError] = useState(null);
  const [loading, setLoading] = useState(true);
  const [reloadKey, setReloadKey] = useState(0); // change à chaque clic sur « Actualiser »

  useEffect(() => {
    let cancelled = false; // évite qu'une ancienne réponse écrase la plus récente

    getHealth()
      .then((data) => {
        if (!cancelled) {
          setHealth(data);
          setError(null);
        }
      })
      .catch((e) => {
        if (!cancelled) {
          setHealth(null);
          setError(e.message);
        }
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });

    return () => {
      cancelled = true;
    };
  }, [reloadKey]);

  const refresh = () => {
    setLoading(true);
    setReloadKey((key) => key + 1);
  };

  return (
    <main className="page">
      <h1>Safety — surveillance des EPI</h1>

      <section className="card">
        <h2>État du serveur</h2>

        {error && (
          <p className="status status-error">
            API injoignable ({error}). Vérifiez que le serveur tourne : <code>uvicorn src.api.main:app</code> sur{" "}
            <code>{API_URL}</code>.
          </p>
        )}

        {health && (
          <>
            <p className={`status status-${health.status}`}>
              {health.status === "ok" ? "Tous les composants sont prêts" : "Fonctionnement dégradé"}
            </p>
            <ul>
              {Object.entries(health.components).map(([name, state]) => (
                <li key={name}>
                  {COMPONENTS[name] ?? name} : <strong className={`state-${state}`}>{LABELS[state] ?? state}</strong>
                </li>
              ))}
            </ul>
          </>
        )}

        <button onClick={refresh} disabled={loading}>
          {loading ? "Vérification…" : "Actualiser"}
        </button>
      </section>
    </main>
  );
}