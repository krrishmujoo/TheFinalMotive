// Owner sign-in (S3-03): check a store key with Motive and keep the session
// for this browser tab only (sessionStorage), never in local storage, a
// cookie or a URL.

import { ApiError, KEY_HEADER, MESSAGES, apiBase } from "./api.js";

// A rejected key on any later request signs the owner out (S4-01).
export { onKeyRejected } from "./api.js";

export const STORES_PATH = "/stores/current";
export const SESSION_STORAGE_KEY = "motive-dashboard-session";

export const LOGIN_MESSAGES = {
  empty: "Enter your store key.",
  rejected: "That store key isn't recognised.",
  failed: "Motive couldn't check that key. Try again.",
};

// Returns the store name for a valid key; throws ApiError otherwise.
export async function checkKey(key, { signal, fetchImpl = globalThis.fetch } = {}) {
  const trimmed = typeof key === "string" ? key.trim() : "";
  if (!trimmed) throw new ApiError(LOGIN_MESSAGES.empty, 0);

  let response;
  try {
    response = await fetchImpl(`${apiBase()}${STORES_PATH}`, {
      method: "GET",
      headers: { Accept: "application/json", [KEY_HEADER]: trimmed },
      signal,
    });
  } catch (err) {
    if (err?.name === "AbortError") throw err;
    throw new ApiError(MESSAGES.network, 0);
  }

  if (response.status === 401) throw new ApiError(LOGIN_MESSAGES.rejected, 401);
  if (response.status === 502 || response.status === 504) {
    throw new ApiError(MESSAGES.network, response.status);
  }

  let body = null;
  try {
    body = await response.json();
  } catch {
    body = null;
  }
  if (!response.ok || typeof body?.store !== "string" || !body.store) {
    throw new ApiError(LOGIN_MESSAGES.failed, response.status);
  }
  return body.store;
}

function defaultStorage() {
  return globalThis.sessionStorage;
}

export function loadSession(storage = defaultStorage()) {
  try {
    const saved = JSON.parse(storage.getItem(SESSION_STORAGE_KEY));
    if (typeof saved?.key === "string" && saved.key && typeof saved?.store === "string" && saved.store) {
      return { key: saved.key, store: saved.store };
    }
  } catch {
    // unreadable: treat as signed out
  }
  return null;
}

export function saveSession(key, store, storage = defaultStorage()) {
  storage.setItem(SESSION_STORAGE_KEY, JSON.stringify({ key, store }));
}

export function clearSession(storage = defaultStorage()) {
  storage.removeItem(SESSION_STORAGE_KEY);
}
