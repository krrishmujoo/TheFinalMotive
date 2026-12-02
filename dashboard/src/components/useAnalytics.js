import { useCallback, useEffect, useState } from "react";

import { getJson } from "../lib/api.js";

// Loads one analytics URL with the signed-in store's key. A null URL sends
// nothing (for example while the date range is invalid). retry() sends the
// same request again. check (optional) tests the shape of a successful body.
export default function useAnalytics(url, storeKey = null, check = undefined) {
  const [state, setState] = useState({ status: "idle", data: null, error: null });
  const [attempt, setAttempt] = useState(0);

  useEffect(() => {
    if (!url) {
      setState({ status: "idle", data: null, error: null });
      return undefined;
    }
    const controller = new AbortController();
    setState((prev) => ({ status: "loading", data: prev.data, error: null }));
    getJson(url, { signal: controller.signal, key: storeKey, ...(check ? { check } : {}) })
      .then((data) => setState({ status: "ready", data, error: null }))
      .catch((error) => {
        if (error?.name === "AbortError") return;
        setState({ status: "error", data: null, error });
      });
    return () => controller.abort();
  }, [url, storeKey, attempt]);

  const retry = useCallback(() => setAttempt((n) => n + 1), []);
  return { ...state, retry };
}
