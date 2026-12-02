/*
 * Motive snippet (S3-01). Served at {MOTIVE_HOST}/snippet.js.
 *
 * A store adds, per docs/SNIPPET_CONTRACT.md:
 *   <script src="{MOTIVE_HOST}/snippet.js" data-motive-store="{STORE_KEY}" async></script>
 *   <div id="motive-recommendations" data-motive-itemid="{ITEMID}"></div>   (product pages)
 *
 * The snippet:
 *   - reads the shopper ID (data-motive-visitorid on <body>, else the
 *     motive_vid cookie, else a new guest ID it stores in that cookie);
 *   - sends a view for each product page it sees;
 *   - fills the placeholder with recommended products and a one-line reason
 *     each, and leaves the page unchanged if anything goes wrong;
 *   - provides window.Motive.track(event, itemid) for add-to-cart and
 *     purchase, and sends any calls the store queued before it loaded.
 */
(function () {
  "use strict";

  var PLACEHOLDER_ID = "motive-recommendations";
  var ITEM_ATTRIBUTE = "data-motive-itemid";
  var VISITOR_ATTRIBUTE = "data-motive-visitorid";
  var STORE_ATTRIBUTE = "data-motive-store";
  var GUEST_COOKIE = "motive_vid";
  var GUEST_ID_MIN = 10000000;
  var GUEST_ID_MAX = 9007199254740991; // 2**53 - 1
  var TRACKED_EVENTS = { addtocart: true, transaction: true };
  var RECOMMENDATIONS = 4;

  // ---------------------------------------------------------------
  // Where Motive is and which store this is
  // ---------------------------------------------------------------

  var script =
    document.currentScript ||
    document.querySelector("script[" + STORE_ATTRIBUTE + "][src*='snippet.js']");
  if (!script) return;

  var host = new URL(script.src, window.location.href).origin;
  var store = script.getAttribute(STORE_ATTRIBUTE);
  if (!store) return;

  // ---------------------------------------------------------------
  // Shopper ID (resolve_visitorid in src/snippet_contract.py)
  // ---------------------------------------------------------------

  function asId(value) {
    if (value == null) return null;
    var text = String(value).trim();
    if (!/^\d+$/.test(text)) return null;
    var number = Number(text);
    return number <= GUEST_ID_MAX ? number : null;
  }

  function readCookie(name) {
    var parts = document.cookie ? document.cookie.split("; ") : [];
    for (var i = 0; i < parts.length; i++) {
      var eq = parts[i].indexOf("=");
      if (parts[i].slice(0, eq) === name) return decodeURIComponent(parts[i].slice(eq + 1));
    }
    return null;
  }

  function newGuestId() {
    var random = new Uint32Array(2);
    window.crypto.getRandomValues(random);
    var value = (random[0] * 2097152 + (random[1] >>> 11)) % (GUEST_ID_MAX - GUEST_ID_MIN);
    return GUEST_ID_MIN + value;
  }

  function visitorId() {
    var loggedIn = asId(document.body && document.body.getAttribute(VISITOR_ATTRIBUTE));
    if (loggedIn !== null) return loggedIn;

    var guest = asId(readCookie(GUEST_COOKIE));
    if (guest !== null && guest >= GUEST_ID_MIN) return guest;

    var id = newGuestId();
    document.cookie =
      GUEST_COOKIE + "=" + id + "; path=/; max-age=31536000; SameSite=Lax";
    return id;
  }

  // ---------------------------------------------------------------
  // Events (standard event format, POST /events)
  // ---------------------------------------------------------------

  function send(event, itemid) {
    var id = asId(itemid);
    if (id === null) return;
    var body = {
      timestamp: Date.now(),
      visitorid: visitorId(),
      event: event,
      itemid: id,
    };
    try {
      fetch(host + "/events?store=" + encodeURIComponent(store), {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(body),
        keepalive: true,
      }).catch(function () {});
    } catch (e) {
      /* never break the store's page */
    }
  }

  function track(event, itemid) {
    if (TRACKED_EVENTS[event]) send(event, itemid);
  }

  // Take over the store's stub and send what it queued.
  var queued = (window.Motive && window.Motive.queue) || [];
  window.Motive = { track: track, version: "1" };
  for (var q = 0; q < queued.length; q++) track(queued[q][0], queued[q][1]);

  // ---------------------------------------------------------------
  // Recommendations
  // ---------------------------------------------------------------

  var STYLE =
    "#motive-recommendations .motive-recs{margin:2.5rem 0 0;font:inherit;color:inherit}" +
    "#motive-recommendations .motive-recs h2{font-size:1.25rem;margin:0 0 1rem}" +
    "#motive-recommendations .motive-grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(180px,1fr));gap:1rem}" +
    "#motive-recommendations .motive-card{display:flex;flex-direction:column;border:1px solid rgba(0,0,0,.1);border-radius:12px;overflow:hidden;background:#fff;color:inherit;text-decoration:none}" +
    "#motive-recommendations .motive-card:hover{box-shadow:0 4px 16px rgba(0,0,0,.06)}" +
    "#motive-recommendations .motive-card img{width:100%;aspect-ratio:1;object-fit:cover;display:block}" +
    "#motive-recommendations .motive-body{padding:.7rem .85rem .85rem;display:flex;flex-direction:column;gap:.25rem}" +
    "#motive-recommendations .motive-name{font-weight:500}" +
    "#motive-recommendations .motive-price{opacity:.7}" +
    "#motive-recommendations .motive-reason{font-size:.85rem;opacity:.75;line-height:1.35}";

  function addStyle() {
    if (document.getElementById("motive-style")) return;
    var style = document.createElement("style");
    style.id = "motive-style";
    style.textContent = STYLE;
    document.head.appendChild(style);
  }

  function element(tag, className, text) {
    var node = document.createElement(tag);
    if (className) node.className = className;
    if (text != null) node.textContent = text;
    return node;
  }

  function price(value) {
    try {
      return new Intl.NumberFormat(undefined, { style: "currency", currency: "USD" }).format(value);
    } catch (e) {
      return "$" + Number(value).toFixed(2);
    }
  }

  function render(placeholder, data) {
    var cards = [];
    for (var i = 0; i < data.recommendations.length; i++) {
      var rec = data.recommendations[i];
      var product = data.products && data.products[String(rec.itemid)];
      if (!product || !rec.explanation) continue;

      var card = element(product.url ? "a" : "div", "motive-card");
      if (product.url) card.href = product.url;
      card.setAttribute("data-motive-rec-itemid", String(rec.itemid));

      var image = element("img");
      image.src = product.image;
      image.alt = product.name;
      image.loading = "lazy";
      card.appendChild(image);

      var body = element("div", "motive-body");
      body.appendChild(element("span", "motive-name", product.name));
      body.appendChild(element("span", "motive-price", price(product.price)));
      body.appendChild(element("span", "motive-reason", rec.explanation));
      card.appendChild(body);
      cards.push(card);
    }
    if (!cards.length) return; // nothing to show: leave the page as it was

    var section = element("section", "motive-recs");
    section.appendChild(
      element("h2", null, data.segment === "new_user" ? "Popular at this store" : "Recommended for you")
    );
    var grid = element("div", "motive-grid");
    for (var c = 0; c < cards.length; c++) grid.appendChild(cards[c]);
    section.appendChild(grid);

    addStyle();
    placeholder.appendChild(section);
  }

  function fill(placeholder) {
    var itemid = asId(placeholder.getAttribute(ITEM_ATTRIBUTE));
    if (itemid !== null) send("view", itemid);

    var url =
      host + "/snippet/recommendations?store=" + encodeURIComponent(store) +
      "&visitorid=" + visitorId() + "&k=" + RECOMMENDATIONS +
      (itemid !== null ? "&itemid=" + itemid : "");

    fetch(url)
      .then(function (response) {
        if (!response.ok) throw new Error("HTTP " + response.status);
        return response.json();
      })
      .then(function (data) {
        // The shopper may have moved on, or the store may have filled it.
        if (!placeholder.isConnected || placeholder.childNodes.length) return;
        render(placeholder, data);
      })
      .catch(function () {
        /* backend unavailable: the page stays as the store built it */
      });
  }

  // Single-page stores swap placeholders without reloading, so watch for new ones.
  var seen = typeof WeakSet === "function" ? new WeakSet() : null;

  function scan() {
    var placeholder = document.getElementById(PLACEHOLDER_ID);
    if (!placeholder || (seen && seen.has(placeholder))) return;
    if (seen) seen.add(placeholder);
    fill(placeholder);
  }

  function start() {
    scan();
    if (window.MutationObserver && document.body) {
      new MutationObserver(scan).observe(document.body, { childList: true, subtree: true });
    }
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", start);
  } else {
    start();
  }
})();
