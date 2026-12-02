// Builds the analytics requests the dashboard sends (S3-03b).
// Matches the GET routes in api/funnel.py.

export const FUNNEL_PATH = "/analytics/products/funnel";
export const TRENDS_PATH = "/analytics/products/trends";

export const ORDERS = ["top", "bottom"];
export const SORT_FIELDS = [
  "views",
  "addtocarts",
  "purchases",
  "view_to_cart_rate",
  "cart_to_purchase_rate",
];
export const DIRECTIONS = ["rising", "falling"];
export const METRICS = ["views", "addtocarts", "purchases"];
export const SIZES = [10, 25, 50, 100];

export const DATE_ORDER_ERROR = "The start date must be on or before the end date.";

const DAY = /^\d{4}-\d{2}-\d{2}$/;

function parseDay(value) {
  if (!DAY.test(value)) throw new Error(`Not a date: ${value}`);
  const date = new Date(`${value}T00:00:00Z`);
  if (Number.isNaN(date.getTime()) || date.toISOString().slice(0, 10) !== value) {
    throw new Error(`Not a date: ${value}`);
  }
  return date;
}

function nextDay(value) {
  const date = parseDay(value);
  date.setUTCDate(date.getUTCDate() + 1);
  return date.toISOString().slice(0, 10);
}

// The owner picks From and To days, both included. The API's end is
// exclusive, so the request ends on the day after To.
export function dateRange(from, to) {
  const start = from || null;
  const end = to || null;
  if (start) parseDay(start);
  if (end) parseDay(end);
  if (start && end && start > end) return { error: DATE_ORDER_ERROR };
  return { start, end: end ? nextDay(end) : null };
}

function build(path, params) {
  const query = new URLSearchParams();
  for (const [key, value] of Object.entries(params)) {
    if (value !== null && value !== undefined && value !== "") query.set(key, String(value));
  }
  const text = query.toString();
  return text ? `${path}?${text}` : path;
}

function check(value, allowed, name) {
  if (!allowed.includes(value)) throw new Error(`Unknown ${name}: ${value}`);
}

export function funnelUrl({ order = "top", n = 10, sortBy = "views", start = null, end = null } = {}) {
  check(order, ORDERS, "order");
  check(sortBy, SORT_FIELDS, "sort field");
  return build(FUNNEL_PATH, { order, n, sort_by: sortBy, start, end });
}

export function trendsUrl({ direction = "rising", metric = "views", n = 10 } = {}) {
  check(direction, DIRECTIONS, "direction");
  check(metric, METRICS, "metric");
  return build(TRENDS_PATH, { direction, metric, n });
}
