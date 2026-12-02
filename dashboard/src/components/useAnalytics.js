import { useCallback, useEffect, useState } from "react";

import { getJson } from "../lib/api.js";

// Loads one analytics URL. A null URL sends nothing (for example while the
// date range is invalid). retry() sends the same request again.
export default function useAnalytics(url) {
  const [state, setState] = useState({ status: "idle", data: null, error: null });
  const [attempt, setAttempt] = useState(0);

  useEffect(() => {
    if (!url) {
      setState({ status: "idle", data: null, error: null });
      return undefined;
    }
    const controller = new AbortController();
    setState((prev) => ({ status: "loading", data: prev.data, error: null }));
    getJson(url, { signal: controller.signal })
      .then((data) => setState({ status: "ready", data, error: null }))
      .catch((error) => {
        if (error?.name === "AbortError") return;
        setState({ status: "error", data: null, error });
      });
    return () => controller.abort();
  }, [url, attempt]);

  const retry = useCallback(() => setAttempt((n) => n + 1), []);
  return { ...state, retry };
}
