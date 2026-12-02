// S4-01 product page logic tests. Run with `npm test` in dashboard/ or
// through tests/test_S4_01.py. Each test names the criterion it covers.

import assert from "node:assert/strict";
import { test } from "node:test";

import { ApiError, KEY_HEADER, MESSAGES, getJson, onKeyRejected } from "../src/lib/api.js";
import {
  EMPTY,
  formatAverage,
  funnelSteps,
  funnelUrl,
  isFunnel,
  isRatings,
  isTrend,
  notFoundMessage,
  ratingTrendUrl,
  ratingsUrl,
  trendIsEmpty,
  trendRange,
  trendRows,
} from "../src/lib/productApi.js";
import { OVERVIEW_HREF, parseRoute, productHref } from "../src/lib/route.js";
import { onKeyRejected as sessionOnKeyRejected } from "../src/lib/session.js";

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

// Criterion 1 ------------------------------------------------------------

test("AC1 parseRoute finds product pages only for #/products/<positive whole number>", () => {
  assert.deepEqual(parseRoute("#/products/461686"), { page: "product", itemid: 461686 });
  assert.deepEqual(parseRoute("#/products/7/"), { page: "product", itemid: 7 });
  for (const hash of ["", "#", "#/", "#/products", "#/products/", "#/products/0", "#/products/-3",
    "#/products/12abc", "#/products/1.5", "#/products/01", "#/product/5", "#/products/5/extra",
    "#/products/99999999999999999999", null, undefined]) {
    assert.deepEqual(parseRoute(hash), { page: "overview" }, String(hash));
  }
});

test("AC1 productHref builds the product link and the overview is #/", () => {
  assert.equal(productHref(461686), "#/products/461686");
  assert.deepEqual(parseRoute(productHref(461686)), { page: "product", itemid: 461686 });
  assert.equal(OVERVIEW_HREF, "#/");
});

// Criterion 2 ------------------------------------------------------------

test("AC2 funnel and ratings requests", () => {
  assert.equal(funnelUrl(461686), "/analytics/products/461686/funnel");
  assert.equal(ratingsUrl(461686), "/analytics/products/461686/ratings");
});

test("AC2 the trend covers the 12 weeks up to and including today in 7-day periods", () => {
  const today = new Date("2026-12-02T15:30:00Z");
  assert.deepEqual(trendRange(today), { start: "2026-09-10", end: "2026-12-03" });
  const url = new URL(ratingTrendUrl(461686, today), "http://x");
  assert.equal(url.pathname, "/analytics/products/461686/rating-trend");
  assert.deepEqual(Object.fromEntries(url.searchParams), {
    start: "2026-09-10",
    end: "2026-12-03",
    period_days: "7",
  });
  const days = (Date.parse("2026-12-03") - Date.parse("2026-09-10")) / 86_400_000;
  assert.equal(days, 84);
});

test("AC2 the trend range crosses month and year ends", () => {
  assert.deepEqual(trendRange(new Date("2026-12-31T23:59:00Z")), { start: "2026-10-09", end: "2027-01-01" });
});

// Criterion 3 ------------------------------------------------------------

test("AC3 body checks accept the right shapes", () => {
  assert.equal(isFunnel({ itemid: 1, views: 3, addtocarts: 1, purchases: 0, view_to_cart_rate: 0.33, cart_to_purchase_rate: 0 }), true);
  assert.equal(isRatings({ itemid: 1, average_rating: null, rating_count: 0, review_count: 0 }), true);
  assert.equal(isTrend({ periods: [] }), true);
});

test("AC3 bodies that fail their check are unexpected", async () => {
  for (const [check, body] of [
    [isFunnel, { views: "3", addtocarts: 1, purchases: 0 }],
    [isFunnel, { products: [] }],
    [isRatings, { average_rating: 4.2 }],
    [isTrend, { periods: null }],
  ]) {
    await assert.rejects(getJson("/x", { fetchImpl: fakeFetch(200, body), check }), (err) => {
      assert.ok(err instanceof ApiError);
      assert.equal(err.message, MESSAGES.unexpected);
      return true;
    });
  }
});

test("AC3 a 404 keeps its status so the page can say the product isn't in the store", async () => {
  await assert.rejects(
    getJson(funnelUrl(5), { fetchImpl: fakeFetch(404, { detail: "Unknown product: 5" }), check: isFunnel }),
    (err) => err.status === 404,
  );
  assert.equal(notFoundMessage(5), "We couldn't find product 5 in your store.");
});

// Criterion 4 ------------------------------------------------------------

test("AC4 funnel bars are shares of views", () => {
  const steps = funnelSteps({ views: 200, addtocarts: 20, purchases: 5 });
  assert.deepEqual(steps.map((s) => [s.label, s.count, s.share]), [
    ["Views", 200, 1],
    ["Add-to-carts", 20, 0.1],
    ["Purchases", 5, 0.025],
  ]);
});

test("AC4 with no views every bar is empty, and shares never exceed the views bar", () => {
  assert.deepEqual(funnelSteps({ views: 0, addtocarts: 0, purchases: 0 }).map((s) => s.share), [0, 0, 0]);
  assert.deepEqual(funnelSteps({ views: 2, addtocarts: 5, purchases: 1 }).map((s) => s.share), [1, 1, 0.5]);
});

// Criterion 5 ------------------------------------------------------------

test("AC5 averages show one decimal, or a dash without ratings", () => {
  assert.equal(formatAverage(4.0822), "4.1");
  assert.equal(formatAverage(3), "3.0");
  assert.equal(formatAverage(null), "—");
  assert.equal(formatAverage(undefined), "—");
});

test("AC5 trend rows are one per week, oldest first, with dashes for empty weeks", () => {
  const rows = trendRows([
    { period_start: "2026-11-26T00:00:00+00:00", rating_count: 0, average_rating: null },
    { period_start: "2026-11-12T00:00:00+00:00", rating_count: 2, average_rating: 4.5 },
    { period_start: "2026-11-19T00:00:00+00:00", rating_count: 1, average_rating: 2 },
  ]);
  assert.deepEqual(rows, [
    { week: "2026-11-12", count: 2, average: "4.5" },
    { week: "2026-11-19", count: 1, average: "2.0" },
    { week: "2026-11-26", count: 0, average: "—" },
  ]);
});

// Criterion 6 ------------------------------------------------------------

test("AC6 empty-state messages", () => {
  assert.equal(EMPTY.funnel, "No shopper activity for this product yet.");
  assert.equal(EMPTY.ratings, "No ratings yet.");
  assert.equal(EMPTY.trend, "No ratings in the last 12 weeks.");
  assert.equal(trendIsEmpty([{ rating_count: 0 }, { rating_count: 0 }]), true);
  assert.equal(trendIsEmpty([]), true);
  assert.equal(trendIsEmpty([{ rating_count: 0 }, { rating_count: 1 }]), false);
});

// Criterion 7 ------------------------------------------------------------

test("AC7 a 401 on a request with a key tells the app and says to sign in again", async () => {
  let told = 0;
  const stop = onKeyRejected(() => {
    told += 1;
  });
  try {
    const fetchImpl = fakeFetch(401, { detail: "Unknown store key." });
    await assert.rejects(getJson(funnelUrl(5), { fetchImpl, key: "mk_old", check: isFunnel }), (err) => {
      assert.equal(err.status, 401);
      assert.equal(err.message, "Your store key is no longer accepted. Sign in again.");
      return true;
    });
    assert.equal(fetchImpl.calls[0].options.headers[KEY_HEADER], "mk_old");
    assert.equal(told, 1);
  } finally {
    stop();
  }
});

test("AC7 a 401 without a key doesn't sign anyone out", async () => {
  let told = 0;
  const stop = onKeyRejected(() => {
    told += 1;
  });
  try {
    await assert.rejects(getJson("/x", { fetchImpl: fakeFetch(401, {}) }));
    assert.equal(told, 0);
  } finally {
    stop();
  }
});

test("AC7 session.js exposes the same onKeyRejected", () => {
  assert.equal(sessionOnKeyRejected, onKeyRejected);
});
