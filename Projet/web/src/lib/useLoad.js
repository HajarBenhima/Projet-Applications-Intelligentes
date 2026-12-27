import { useEffect, useState } from "react";

// Charge des données à chaque changement de `load` (fonction mémorisée avec useCallback).
// `loading` est vrai tant que la réponse de la dernière version de `load` n'est pas arrivée ;
// une réponse arrivée trop tard (ancienne version) est ignorée.
export function useLoad(load) {
  const [state, setState] = useState({ source: null, data: null, error: null });

  useEffect(() => {
    let cancelled = false;
    load().then(
      (data) => !cancelled && setState({ source: load, data, error: null }),
      (error) => !cancelled && setState({ source: load, data: null, error }),
    );
    return () => {
      cancelled = true;
    };
  }, [load]);

  const loading = state.source !== load;
  // Pendant un rechargement, les données précédentes restent affichées.
  return { data: state.data, error: loading ? null : state.error, loading };
}
