// Shopper ID (docs/SNIPPET_CONTRACT.md, section 2).
//
// Logged in: the store puts the shopper's Retailrocket visitor ID on <body>
// as data-motive-visitorid. Guest: the ID lives in the motive_vid cookie,
// an integer from 10,000,000 up so it never collides with a trained shopper.
// This mirrors resolve_visitorid() in src/snippet_contract.py.

export const VISITOR_ATTRIBUTE = "data-motive-visitorid";
export const GUEST_COOKIE = "motive_vid";
export const GUEST_ID_MIN = 10_000_000;
const GUEST_ID_MAX = Number.MAX_SAFE_INTEGER;
const ACCOUNT_KEY = "mockstore.account";

function readCookie(name) {
  const match = document.cookie
    .split("; ")
    .find((part) => part.startsWith(`${name}=`));
  return match ? decodeURIComponent(match.split("=")[1]) : null;
}

function validGuestId(value) {
  if (value == null || !/^\d+$/.test(value)) return null;
  const id = Number(value);
  return id >= GUEST_ID_MIN && id <= GUEST_ID_MAX ? id : null;
}

function newGuestId() {
  const random = new Uint32Array(2);
  crypto.getRandomValues(random);
  const span = GUEST_ID_MAX - GUEST_ID_MIN;
  const value = (random[0] * 2 ** 21 + (random[1] >>> 11)) % span;
  return GUEST_ID_MIN + value;
}

// A guest keeps the same cookie ID across visits; a missing or invalid
// cookie gets a new guest ID.
export function ensureGuestCookie() {
  const existing = validGuestId(readCookie(GUEST_COOKIE));
  if (existing !== null) return existing;
  const id = newGuestId();
  document.cookie = `${GUEST_COOKIE}=${id}; path=/; max-age=${60 * 60 * 24 * 365}; SameSite=Lax`;
  return id;
}

export function loadAccount() {
  try {
    return JSON.parse(localStorage.getItem(ACCOUNT_KEY));
  } catch {
    return null;
  }
}

export function saveAccount(account) {
  if (account) localStorage.setItem(ACCOUNT_KEY, JSON.stringify(account));
  else localStorage.removeItem(ACCOUNT_KEY);
}

// Logged-in shoppers' ID goes on <body>; guests have none there.
export function applyShopperId(account) {
  if (account) {
    document.body.setAttribute(VISITOR_ATTRIBUTE, String(account.visitorid));
  } else {
    document.body.removeAttribute(VISITOR_ATTRIBUTE);
  }
  ensureGuestCookie();
}
