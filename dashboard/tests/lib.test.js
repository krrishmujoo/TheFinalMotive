// S3-03b logic tests. Run with `npm test` in dashboard/ or through
// tests/test_S3_03b.py. Each test names the acceptance criterion it covers.

import assert from "node:assert/strict";
import { test } from "node:test";

import { ApiError, MESSAGES, getJson } from "../src/lib/api.js";
import { formatChange, formatCount, formatRate } from "../src/lib/format.js";
import { DATE_ORDER_ERROR, SORT_FIELDS, dateRange, funnelUrl, trendsUrl } from "../src/lib/query.js";

function params(url) {
  return Object.fromEntries(new URL(url, "http://x").searchParams);
}

// Criterion 2 ------------------------------------------------------------

test("AC2 funnelUrl builds the funnel request", () => {
  const url = funnelUrl({ order: "bottom", n: 25, sortBy: "cart_to_purchase_rate", start: "2026-09-01", end: "2026-09-08" });
  assert.ok(url.startsWith("/analytics/products/funnel?"));
  assert.deepEqual(params(url), {
    order: "bottom",
    n: "25",
    sort_by: "cart_to_purchase_rate",
    start: "2026-09-01",
    end: "2026-09-08",
  });
});

test("AC2 funnelUrl leaves out empty values and uses defaults", () => {
  assert.deepEqual(params(funnelUrl({ start: null, end: "" })), { order: "top", n: "10", sort_by: "views" });
});

test("AC2 funnelUrl accepts every sort field and throws on unknown ones", () => {
  for (const field of SORT_FIELDS) assert.equal(params(funnelUrl({ sortBy: field })).sort_by, field);
  assert.throws(() => funnelUrl({ sortBy: "price" }));
  assert.throws(() => funnelUrl({ order: "middle" }));
});

// Criterion 3 ------------------------------------------------------------

test("AC3 dateRange includes the To day", () => {
  assert.deepEqual(dateRange("2026-09-01", "2026-09-07"), { start: "2026-09-01", end: "2026-09-08" });
  assert.deepEqual(dateRange("2026-09-30", "2026-09-30"), { start: "2026-09-30", end: "2026-10-01" });
  assert.deepEqual(dateRange("", "2026-12-31"), { start: null, end: "2027-01-01" });
});

test("AC3 dateRange allows either side to be empty", () => {
  assert.deepEqual(dateRange("", ""), { start: null, end: null });
  assert.deepEqual(dateRange("2026-09-01", ""), { start: "2026-09-01", end: null });
});

test("AC3 dateRange rejects From after To", () => {
  assert.deepEqual(dateRange("2026-09-08", "2026-09-01"), { error: DATE_ORDER_ERROR });
  assert.equal(DATE_ORDER_ERROR, "The start date must be on or before the end date.");
  assert.throws(() => dateRange("2026-02-30", ""));
});

// Criterion 4 ------------------------------------------------------------

test("AC4 trendsUrl builds the trends request", () => {
  const url = trendsUrl({ direction: "falling", metric: "purchases", n: 10 });
  assert.ok(url.startsWith("/analytics/products/trends?"));
  assert.deepEqual(params(url), { direction: "falling", metric: "purchases", n: "10" });
});

test("AC4 trendsUrl throws on unknown direction or metric", () => {
  assert.throws(() => trendsUrl({ direction: "flat" }));
  assert.throws(() => trendsUrl({ metric: "view_to_cart_rate" }));
});

// Criterion 5 ------------------------------------------------------------

test("AC5 formatCount adds separators", () => {
  assert.equal(formatCount(1234567), "1,234,567");
  assert.equal(formatCount(0), "0");
});

test("AC5 formatRate shows one-decimal percents and a dash for missing", () => {
  assert.equal(formatRate(0.0823), "8.2%");
  assert.equal(formatRate(0), "0.0%");
  assert.equal(formatRate(1.5), "150.0%");
  assert.equal(formatRate(null), "—");
  assert.equal(formatRate(undefined), "—");
});

test("AC5 formatChange signs the change and marks new products", () => {
  assert.equal(formatChange(12, 0.4), "+12 (+40.0%)");
  assert.equal(formatChange(-5, -0.2), "−5 (−20.0%)");
  assert.equal(formatChange(0, 0), "0 (0.0%)");
  assert.equal(formatChange(3, null), "+3 (new)");
  assert.equal(formatChange(1500, 2), "+1,500 (+200.0%)");
});

// Criterion 6 ------------------------------------------------------------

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

test("AC6 getJson returns the body with a GET request", async () => {
  const body = { order: "top", sort_by: "views", products: [{ itemid: 1, views: 3 }] };
  const fetchImpl = fakeFetch(200, body);
  assert.deepEqual(await getJson("/analytics/products/funnel", { fetchImpl }), body);
  assert.equal(fetchImpl.calls[0].url, "/analytics/products/funnel");
  assert.equal(fetchImpl.calls[0].options.method, "GET");
});

async function rejectsWith(fetchImpl, message, status) {
  await assert.rejects(getJson("/analytics/products/funnel", { fetchImpl }), (err) => {
    assert.ok(err instanceof ApiError);
    assert.equal(err.message, message);
    if (status !== undefined) assert.equal(err.status, status);
    return true;
  });
}

test("AC6 503 means no event data", async () => {
  await rejectsWith(fakeFetch(503, { detail: "No event data loaded." }), MESSAGES.noData, 503);
  assert.equal(MESSAGES.noData, "No event data has been loaded for this store yet.");
});

test("AC6 400 and 422 show the server's detail", async () => {
  await rejectsWith(fakeFetch(400, { detail: "start must be before end" }), "start must be before end", 400);
  await rejectsWith(fakeFetch(422, { detail: [{ msg: "Input should be 'top' or 'bottom'" }] }), "Input should be 'top' or 'bottom'", 422);
});

test("AC6 a network failure says Motive can't be reached", async () => {
  const fetchImpl = async () => {
    throw new TypeError("fetch failed");
  };
  await rejectsWith(fetchImpl, MESSAGES.network, 0);
  assert.equal(MESSAGES.network, "Couldn't reach Motive. Check that the backend is running.");
});

test("AC6 a gateway error in front of a stopped backend also says Motive can't be reached", async () => {
  await rejectsWith(fakeFetch(502, undefined), MESSAGES.network, 502);
  await rejectsWith(fakeFetch(504, undefined), MESSAGES.network, 504);
  await rejectsWith(fakeFetch(500, { detail: "boom" }), MESSAGES.failed, 500);
});

test("AC6 a body without products is unexpected", async () => {
  await rejectsWith(fakeFetch(200, { order: "top" }), MESSAGES.unexpected);
  await rejectsWith(fakeFetch(200, undefined), MESSAGES.unexpected);
  assert.equal(MESSAGES.unexpected, "Motive sent an unexpected response.");
});

test("AC6 an aborted request is passed through, not turned into an error message", async () => {
  const fetchImpl = async () => {
    const err = new Error("aborted");
    err.name = "AbortError";
    throw err;
  };
  await assert.rejects(getJson("/analytics/products/funnel", { fetchImpl }), { name: "AbortError" });
});
