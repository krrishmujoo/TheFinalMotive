// Requests and display helpers for one product's page (S4-01). Every
// endpoint is a GET route already on main; the store key is added by getJson.

const DAY_MS = 24 * 60 * 60 * 1000;
export const TREND_WEEKS = 12;

function productPath(itemid, suffix) {
  return `/analytics/products/${encodeURIComponent(itemid)}/${suffix}`;
}

export function funnelUrl(itemid) {
  return productPath(itemid, "funnel");
}

export function ratingsUrl(itemid) {
  return productPath(itemid, "ratings");
}

function isoDay(date) {
  return date.toISOString().slice(0, 10);
}

// The last 12 weeks, today included: end is the day after today (the API's
// end is exclusive) and start is 12 weeks before end.
export function trendRange(today = new Date()) {
  const todayUtc = Date.UTC(today.getUTCFullYear(), today.getUTCMonth(), today.getUTCDate());
  const end = new Date(todayUtc + DAY_MS);
  const start = new Date(end.getTime() - TREND_WEEKS * 7 * DAY_MS);
  return { start: isoDay(start), end: isoDay(end) };
}

export function ratingTrendUrl(itemid, today = new Date()) {
  const { start, end } = trendRange(today);
  const query = new URLSearchParams({ start, end, period_days: "7" });
  return `${productPath(itemid, "rating-trend")}?${query}`;
}

const isCount = (v) => typeof v === "number" && Number.isFinite(v);

export function isFunnel(body) {
  return isCount(body?.views) && isCount(body?.addtocarts) && isCount(body?.purchases);
}

export function isRatings(body) {
  return isCount(body?.rating_count);
}

export function isTrend(body) {
  return Array.isArray(body?.periods);
}

export function notFoundMessage(itemid) {
  return `We couldn't find product ${itemid} in your store.`;
}

export const EMPTY = {
  funnel: "No shopper activity for this product yet.",
  ratings: "No ratings yet.",
  trend: `No ratings in the last ${TREND_WEEKS} weeks.`,
};

// Funnel steps with bar widths as shares of views (0 when there are none).
export function funnelSteps(funnel) {
  const views = funnel.views;
  const share = (n) => (views > 0 ? Math.min(n / views, 1) : 0);
  return [
    { key: "views", label: "Views", count: funnel.views, share: share(funnel.views) },
    { key: "addtocarts", label: "Add-to-carts", count: funnel.addtocarts, share: share(funnel.addtocarts) },
    { key: "purchases", label: "Purchases", count: funnel.purchases, share: share(funnel.purchases) },
  ];
}

export function formatAverage(value) {
  return value === null || value === undefined || Number.isNaN(value) ? "—" : value.toFixed(1);
}

// One row per week, oldest first.
export function trendRows(periods) {
  return [...periods]
    .sort((a, b) => String(a.period_start).localeCompare(String(b.period_start)))
    .map((p) => ({
      week: String(p.period_start).slice(0, 10),
      count: p.rating_count,
      average: p.rating_count > 0 ? formatAverage(p.average_rating) : "—",
    }));
}

export function trendIsEmpty(periods) {
  return periods.every((p) => !p.rating_count);
}
