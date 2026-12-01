import { useCallback, useEffect, useState } from "react";

// Last response for each page, so switching tabs or refreshing shows it right away while
// fresh data loads in the background. sessionStorage keeps it across refreshes in this tab only.
const PREFIX = "api-cache:";
const memory = new Map<string, unknown>();

function readCache<T>(key: string): T | null {
  if (memory.has(key)) return memory.get(key) as T;
  try {
    const saved = sessionStorage.getItem(PREFIX + key);
    if (saved !== null) {
      const value = JSON.parse(saved) as T;
      memory.set(key, value);
      return value;
    }
  } catch {
    /* storage blocked or bad JSON: just load fresh */
  }
  return null;
}

function writeCache(key: string, value: unknown) {
  memory.set(key, value);
  try {
    sessionStorage.setItem(PREFIX + key, JSON.stringify(value));
  } catch {
    /* storage full or blocked: memory cache still works */
  }
}

/** Forget every cached response. Call after saving something so no page shows old numbers. */
export function clearApiCache() {
  memory.clear();
  try {
    Object.keys(sessionStorage)
      .filter((k) => k.startsWith(PREFIX))
      .forEach((k) => sessionStorage.removeItem(k));
  } catch {
    /* storage blocked */
  }
}

/**
 * Load data from the API on mount (and when key/deps change). Shows the cached copy for `key`
 * immediately, then replaces it with the fresh response. Gives back data, error and reload.
 */
export function useApi<T>(key: string, load: () => Promise<T>, deps: unknown[] = []) {
  const [data, setData] = useState<T | null>(() => readCache<T>(key));
  const [error, setError] = useState<string | null>(null);
  const [nonce, setNonce] = useState(0);

  // eslint-disable-next-line react-hooks/exhaustive-deps
  const fetchIt = useCallback(load, deps);

  useEffect(() => {
    let live = true; // ignore responses for a key we've moved away from
    setError(null);
    setData(readCache<T>(key));
    fetchIt()
      .then((value) => {
        writeCache(key, value);
        if (live) setData(value);
      })
      .catch((e: Error) => {
        if (live) setError(e.message);
      });
    return () => {
      live = false;
    };
  }, [key, fetchIt, nonce]);

  const reload = useCallback(() => setNonce((n) => n + 1), []);
  return { data, error, reload };
}
