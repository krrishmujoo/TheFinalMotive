// S3-03 sign-in logic tests. Run with `npm test` in dashboard/ or through
// tests/test_S3_03.py. Each test names the acceptance criterion it covers.

import assert from "node:assert/strict";
import { test } from "node:test";

import { ApiError, KEY_HEADER, MESSAGES, getJson } from "../src/lib/api.js";
import {
  LOGIN_MESSAGES,
  SESSION_STORAGE_KEY,
  STORES_PATH,
  checkKey,
  clearSession,
  loadSession,
  saveSession,
} from "../src/lib/session.js";

function fakeFetch(status, body) {
  const calls = [];
  const impl = async (url, options) => {
    calls.push({ url, options });
    return {
      ok: status >= 200 && status < 300,
      status,
      json: async () => {
        if (body === undefined) throw new SyntaxError("no body");
        return body;
      },
    };
  };
  impl.calls = calls;
  return impl;
}

function memoryStorage(initial = {}) {
  const data = new Map(Object.entries(initial));
  return {
    getItem: (k) => (data.has(k) ? data.get(k) : null),
    setItem: (k, v) => data.set(k, String(v)),
    removeItem: (k) => data.delete(k),
    data,
  };
}

async function rejectsWith(promise, message, status) {
  await assert.rejects(promise, (err) => {
    assert.ok(err instanceof ApiError);
    assert.equal(err.message, message);
    if (status !== undefined) assert.equal(err.status, status);
    return true;
  });
}

// Criterion 3 ------------------------------------------------------------

test("AC3 checkKey sends GET /stores/current with the key header and returns the store", async () => {
  const fetchImpl = fakeFetch(200, { store: "mock" });
  assert.equal(await checkKey("mock", { fetchImpl }), "mock");
  assert.equal(fetchImpl.calls.length, 1);
  assert.equal(fetchImpl.calls[0].url, STORES_PATH);
  assert.equal(STORES_PATH, "/stores/current");
  assert.equal(fetchImpl.calls[0].options.method, "GET");
  assert.equal(fetchImpl.calls[0].options.headers[KEY_HEADER], "mock");
  assert.equal(KEY_HEADER, "X-Motive-Key");
});

test("AC3 checkKey trims surrounding spaces from a pasted key", async () => {
  const fetchImpl = fakeFetch(200, { store: "mock" });
  await checkKey("  mock \n", { fetchImpl });
  assert.equal(fetchImpl.calls[0].options.headers[KEY_HEADER], "mock");
});

test("AC3 a rejected key says it isn't recognised", async () => {
  await rejectsWith(checkKey("nope", { fetchImpl: fakeFetch(401, { detail: "Unknown store key." }) }), LOGIN_MESSAGES.rejected, 401);
  assert.equal(LOGIN_MESSAGES.rejected, "That store key isn't recognised.");
});

test("AC3 an empty key asks for one and sends nothing", async () => {
  for (const key of ["", "   ", null, undefined]) {
    const fetchImpl = fakeFetch(200, { store: "mock" });
    await rejectsWith(checkKey(key, { fetchImpl }), LOGIN_MESSAGES.empty);
    assert.equal(fetchImpl.calls.length, 0);
  }
  assert.equal(LOGIN_MESSAGES.empty, "Enter your store key.");
});

test("AC3 network and gateway failures say Motive can't be reached", async () => {
  const down = async () => {
    throw new TypeError("fetch failed");
  };
  await rejectsWith(checkKey("mock", { fetchImpl: down }), MESSAGES.network, 0);
  await rejectsWith(checkKey("mock", { fetchImpl: fakeFetch(502, undefined) }), MESSAGES.network, 502);
  await rejectsWith(checkKey("mock", { fetchImpl: fakeFetch(504, undefined) }), MESSAGES.network, 504);
});

test("AC3 any other failure or a body without a store is reported plainly", async () => {
  await rejectsWith(checkKey("mock", { fetchImpl: fakeFetch(500, { detail: "boom" }) }), LOGIN_MESSAGES.failed, 500);
  await rejectsWith(checkKey("mock", { fetchImpl: fakeFetch(200, {}) }), LOGIN_MESSAGES.failed, 200);
});

// Criterion 4 ------------------------------------------------------------

test("AC4 a saved session can be loaded back", () => {
  const storage = memoryStorage();
  saveSession("mock", "mock", storage);
  assert.deepEqual(loadSession(storage), { key: "mock", store: "mock" });
  assert.deepEqual(JSON.parse(storage.data.get(SESSION_STORAGE_KEY)), { key: "mock", store: "mock" });
  assert.equal(SESSION_STORAGE_KEY, "motive-dashboard-session");
});

test("AC4 clearSession signs out", () => {
  const storage = memoryStorage();
  saveSession("mock", "mock", storage);
  clearSession(storage);
  assert.equal(loadSession(storage), null);
  assert.equal(storage.data.size, 0);
});

test("AC4 nothing or something unreadable saved means no session", () => {
  assert.equal(loadSession(memoryStorage()), null);
  for (const bad of ["not json", "null", "{}", '{"key":"mock"}', '{"key":"","store":"mock"}', '{"key":1,"store":"mock"}']) {
    assert.equal(loadSession(memoryStorage({ [SESSION_STORAGE_KEY]: bad })), null, bad);
  }
});

// Criterion 5 ------------------------------------------------------------

test("AC5 analytics requests carry the key once signed in", async () => {
  const fetchImpl = fakeFetch(200, { products: [] });
  await getJson("/analytics/products/funnel", { fetchImpl, key: "mock" });
  assert.equal(fetchImpl.calls[0].options.headers[KEY_HEADER], "mock");
});

test("AC5 without a key, no key header is sent", async () => {
  const fetchImpl = fakeFetch(200, { products: [] });
  await getJson("/analytics/products/funnel", { fetchImpl });
  assert.equal(KEY_HEADER in fetchImpl.calls[0].options.headers, false);
});
