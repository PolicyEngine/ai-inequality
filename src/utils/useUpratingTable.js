import { useEffect, useState } from "react";

import { withBasePath } from "./basePath";
import {
  UPRATING_TABLE_PATH,
  UPRATING_TABLE_QUERY,
  parseUpratingTable,
} from "./upratingTable";

const LOADING = { rows: [], loading: true, error: null };

// Loads public/data/uprating_analysis.csv each time `enabled` turns on, so
// once per mount for a caller that never changes it. A component whose parent
// already holds the table passes enabled: false, and the hook skips the fetch.
export function useUpratingTable({ enabled = true } = {}) {
  const [state, setState] = useState({
    rows: [],
    loading: enabled,
    error: null,
  });
  // When `enabled` turns on, the effect below fetches the table after this
  // render. From this render on, the hook reports loading, so a caller never
  // takes the rows it held before for the table the fetch loads.
  const [wasEnabled, setWasEnabled] = useState(enabled);
  if (enabled !== wasEnabled) {
    setWasEnabled(enabled);
    if (enabled) setState(LOADING);
  }

  useEffect(() => {
    if (!enabled) return undefined;
    let cancelled = false;
    fetch(withBasePath(UPRATING_TABLE_PATH) + UPRATING_TABLE_QUERY)
      .then((response) => {
        if (!response.ok) {
          throw new Error(`HTTP ${response.status}`);
        }
        return response.text();
      })
      .then((text) => {
        if (!cancelled) {
          setState({
            rows: parseUpratingTable(text),
            loading: false,
            error: null,
          });
        }
      })
      .catch((error) => {
        if (!cancelled) {
          setState({ rows: [], loading: false, error: error.message });
        }
      });
    return () => {
      cancelled = true;
    };
  }, [enabled]);

  return enabled && !wasEnabled ? LOADING : state;
}
