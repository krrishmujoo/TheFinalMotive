// Runs snippet/snippet.js against a fake page for tests/test_S4_02.py.
//
//   node tests/snippet_recs_harness.mjs <snippet.js> '<scenario JSON>'
//
// Like tests/snippet_harness.mjs, plus navigator.sendBeacon and clickable
// recommendation cards. Scenario: { bodyVisitorId, placeholderItemId
// (null = no placeholder, undefined = placeholder without item), response,
// responseOk, noBeacon, clicks: [itemid, ...] }.
// Prints JSON: { fetches, beacons, placeholder }.

import { readFileSync } from "node:fs";
import vm from "node:vm";

const [snippetPath, scenarioJson] = process.argv.slice(2);
const scenario = JSON.parse(scenarioJson);

class El {
  constructor(tag) {
    this.tagName = tag.toUpperCase();
    this.attrs = {};
    this.children = [];
    this.listeners = {};
    this.className = "";
    this.textContent = null;
    this.parentNode = null;
  }
  setAttribute(name, value) { this.attrs[name] = String(value); }
  getAttribute(name) { return name in this.attrs ? this.attrs[name] : null; }
  appendChild(child) { child.parentNode = this; this.children.push(child); return child; }
  addEventListener(type, fn) { (this.listeners[type] ||= []).push(fn); }
  dispatch(type) { for (const fn of this.listeners[type] || []) fn({ type, target: this }); }
  get childNodes() { return this.children; }
  get isConnected() { return true; }
  set href(v) { this.attrs.href = v; }
  set src(v) { this.attrs.src = v; }
  set alt(v) { this.attrs.alt = v; }
  set loading(v) { this.attrs.loading = v; }
  set id(v) { this.attrs.id = v; }
  get id() { return this.attrs.id; }
  toJSON() {
    return {
      tag: this.tagName.toLowerCase(),
      className: this.className || undefined,
      text: this.textContent ?? undefined,
      attrs: Object.keys(this.attrs).length ? this.attrs : undefined,
      children: this.children.length ? this.children : undefined,
    };
  }
}

function findAll(node, predicate, found = []) {
  if (predicate(node)) found.push(node);
  for (const child of node.children || []) findAll(child, predicate, found);
  return found;
}

const cookies = new Map();
const body = new El("body");
if (scenario.bodyVisitorId != null) body.setAttribute("data-motive-visitorid", scenario.bodyVisitorId);
const head = new El("head");

let placeholder = null;
if (scenario.placeholderItemId !== null) {
  placeholder = new El("div");
  placeholder.setAttribute("id", "motive-recommendations");
  if (scenario.placeholderItemId !== undefined) {
    placeholder.setAttribute("data-motive-itemid", scenario.placeholderItemId);
  }
}

const script = {
  src: "http://motive.test/snippet.js",
  getAttribute: (name) => (name === "data-motive-store" ? "mock" : null),
};

const document = {
  readyState: "complete",
  body,
  head,
  currentScript: script,
  get cookie() { return [...cookies].map(([k, v]) => `${k}=${v}`).join("; "); },
  set cookie(text) {
    const [pair] = text.split(";");
    const eq = pair.indexOf("=");
    cookies.set(pair.slice(0, eq).trim(), pair.slice(eq + 1).trim());
  },
  createElement: (tag) => new El(tag),
  getElementById: (id) => {
    if (id === "motive-recommendations") return placeholder;
    if (id === "motive-style") return head.children.find((c) => c.id === "motive-style") || null;
    return null;
  },
  querySelector: () => null,
  addEventListener: () => {},
};

const fetches = [];
function fakeFetch(url, options = {}) {
  fetches.push({
    url,
    method: options.method || "GET",
    key: (options.headers || {})["X-Motive-Key"],
    body: options.body ? JSON.parse(options.body) : undefined,
  });
  if (url.includes("/snippet/recommendations")) {
    if (scenario.responseOk === false) {
      return Promise.resolve({ ok: false, status: 500, json: () => Promise.resolve({}) });
    }
    return Promise.resolve({ ok: true, status: 200, json: () => Promise.resolve(scenario.response) });
  }
  return Promise.resolve({ ok: true, status: 200, json: () => Promise.resolve({}) });
}

const beacons = [];
const navigator = scenario.noBeacon
  ? {}
  : {
      sendBeacon(url, data) {
        beacons.push({ url, type: typeof data, body: JSON.parse(data) });
        return true;
      },
    };

const window = { location: { href: "http://shop.test/#/p/1" }, crypto: globalThis.crypto, navigator };

const context = vm.createContext({
  window, document, fetch: fakeFetch, URL, Intl, Uint32Array, WeakSet, JSON, Number, String,
  encodeURIComponent, console,
});
context.window = Object.assign(window, { document });

vm.runInContext(readFileSync(snippetPath, "utf8"), context);

await new Promise((resolve) => setTimeout(resolve, 20));

for (const itemid of scenario.clicks || []) {
  const cards = placeholder
    ? findAll(placeholder, (n) => n.getAttribute && n.getAttribute("data-motive-rec-itemid") === String(itemid))
    : [];
  for (const card of cards) card.dispatch("click");
}

console.log(JSON.stringify({ fetches, beacons, placeholder }));
