// The dashboard's only way to reach Motive's analytics (S3-03b). Once the
// owner has signed in (S3-03), every request carries the store key.

export const MESSAGES = {
  noData: "No event data has been loaded for this store yet.",
  network: "Couldn't reach Motive. Check that the backend is running.",
  unexpected: "Motive sent an unexpected response.",
  failed: "Motive couldn't load these numbers.",
  keyRejected: "Your store key is no longer accepted. Sign in again.",
};

// Listeners told when a request made with a store key gets 401 (S4-01), so
// the app can sign the owner out instead of showing an error that "Try
// again" can never fix.
const keyRejectedListeners = new Set();

export function onKeyRejected(listener) {
  keyRejectedListeners.add(listener);
  return () => keyRejectedListeners.delete(listener);
}

function hasProducts(body) {
  return Array.isArray(body?.products);
}

export class ApiError extends Error {
  constructor(message, status = 0) {
    super(message);
    this.name = "ApiError";
    this.status = status;
  }
}

export const KEY_HEADER = "X-Motive-Key";

export function apiBase() {
  try {
    return import.meta.env?.VITE_MOTIVE_API ?? "";
  } catch {
    return "";
  }
}

function detailText(detail) {
  if (typeof detail === "string" && detail.trim()) return detail;
  if (Array.isArray(detail) && detail.length && typeof detail[0]?.msg === "string") {
    return detail.map((d) => d.msg).join("; ");
  }
  return MESSAGES.failed;
}

// check: whether a successful body has the expected shape (default: a
// products list, as the S3-03b tables need).
export async function getJson(path, { signal, key = null, check = hasProducts, fetchImpl = globalThis.fetch } = {}) {
  const headers = { Accept: "application/json" };
  if (key) headers[KEY_HEADER] = key;
  let response;
  try {
    response = await fetchImpl(`${apiBase()}${path}`, {
      method: "GET",
      headers,
      signal,
    });
  } catch (err) {
    if (err?.name === "AbortError") throw err;
    throw new ApiError(MESSAGES.network, 0);
  }

  let body = null;
  try {
    body = await response.json();
  } catch {
    body = null;
  }

  if (!response.ok) {
    if (response.status === 401 && key) {
      for (const listener of keyRejectedListeners) listener();
      throw new ApiError(MESSAGES.keyRejected, 401);
    }
    if (response.status === 503) throw new ApiError(MESSAGES.noData, 503);
    // A proxy or gateway in front of Motive answers 502/504 when the
    // backend itself is down.
    if (response.status === 502 || response.status === 504) {
      throw new ApiError(MESSAGES.network, response.status);
    }
    if (response.status === 400 || response.status === 422) {
      throw new ApiError(detailText(body?.detail), response.status);
    }
    throw new ApiError(MESSAGES.failed, response.status);
  }

  if (!body || !check(body)) {
    throw new ApiError(MESSAGES.unexpected, response.status);
  }
  return body;
}
