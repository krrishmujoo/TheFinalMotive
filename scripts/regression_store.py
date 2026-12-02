"""Regression checks for the store-facing API (Sprint 4, Release-demo).

Extends scripts.regression_suite past the recommender to everything a store
and its owner touch: the snippet, POST /events, the analytics endpoints and
the routes the owner dashboard calls. Every check goes through the FastAPI app
exactly as a browser would, with the store key in the X-Motive-Key header.

Received events go to a temporary folder, and the keys file points at a file
that doesn't exist (development key mode), so a run never changes
data/received/ or depends on keys issued on this machine.
"""

from __future__ import annotations

import os
import tempfile
from contextlib import contextmanager
from pathlib import Path

import pandas as pd
from fastapi.testclient import TestClient

STORE = "mock"
KEY_HEADER = "X-Motive-Key"
NEW_VISITOR = 999_999_999
# A fixed timestamp inside the mock data's range (September 2015).
EVENT_TIME = 1_442_004_589_439

# Routes the owner dashboard calls (dashboard/src/lib/query.js, LoginPage).
DASHBOARD_ROUTES = [
    "/stores/current",
    "/analytics/products/funnel",
    "/analytics/products/trends",
    "/analytics/ratings",
]


@contextmanager
def isolated_app():
    """The API app with received events in a temporary folder and no issued keys."""
    from src.stores import KEYS_FILE_ENV

    with tempfile.TemporaryDirectory() as tmp:
        old_keys = os.environ.get(KEYS_FILE_ENV)
        os.environ[KEYS_FILE_ENV] = str(Path(tmp) / "no_store_keys.json")

        import api.events as events_api
        from api.main import app
        from src.events import EventStore

        old_store = events_api.event_store
        events_api.event_store = EventStore(received_root=Path(tmp) / "received")
        try:
            yield TestClient(app)
        finally:
            events_api.event_store = old_store
            if old_keys is None:
                os.environ.pop(KEYS_FILE_ENV, None)
            else:
                os.environ[KEYS_FILE_ENV] = old_keys


def _mock_tables():
    from src.store_data import STORE_DIRS

    folder = STORE_DIRS[STORE]
    products = pd.read_csv(folder / "products.csv")
    shoppers = pd.read_csv(folder / "shoppers.csv")
    return products, shoppers


def _event(itemid, event="view", visitorid=257_597, timestamp=EVENT_TIME):
    return {"timestamp": timestamp, "visitorid": visitorid, "event": event, "itemid": itemid}


def run_store_checks(add_check, results):
    """Adds every store-facing check to results. add_check is the suite's own."""
    products, shoppers = _mock_tables()
    catalog = set(products["itemid"].astype(int))
    item = int(products["itemid"].iloc[0])
    returning = int(shoppers["visitorid"].iloc[0])

    with isolated_app() as client:
        headers = {KEY_HEADER: STORE}
        check_snippet(client, headers, add_check, results, catalog, item, returning)
        check_events(client, headers, add_check, results, item)
        check_analytics(client, headers, add_check, results, catalog, item)
        check_dashboard_api(client, headers, add_check, results)


# ----------------------------------------------------------------------
# Snippet
# ----------------------------------------------------------------------

def check_snippet(client, headers, add_check, results, catalog, item, returning):
    scenario = "Snippet"

    script = client.get("/snippet.js")
    add_check(
        results, scenario, "snippet.js is served as JavaScript",
        script.status_code == 200 and "javascript" in script.headers.get("content-type", ""),
        f"{script.status_code} {script.headers.get('content-type')}",
    )

    path = f"/snippet/recommendations?visitorid={returning}&itemid={item}"
    add_check(
        results, scenario, "Recommendations need a store key",
        client.get(path).status_code == 401
        and client.get(path, headers={KEY_HEADER: "not-a-store"}).status_code == 401,
    )

    for label, visitor in (("new shopper", NEW_VISITOR), ("returning shopper", returning)):
        response = client.get(
            f"/snippet/recommendations?visitorid={visitor}&itemid={item}", headers=headers
        )
        add_check(results, scenario, f"{label}: request succeeds",
                  response.status_code == 200, str(response.status_code))
        if response.status_code != 200:
            continue
        body = response.json()
        recs = body.get("recommendations", [])
        ids = [r.get("itemid") for r in recs]

        add_check(results, scenario, f"{label}: gets recommendations", len(recs) > 0, str(ids))
        add_check(results, scenario, f"{label}: every item has a one-line reason",
                  all(isinstance(r.get("explanation"), str) and r["explanation"].strip()
                      and "\n" not in r["explanation"] for r in recs))
        add_check(results, scenario, f"{label}: no duplicate items",
                  len(ids) == len(set(ids)), str(ids))
        add_check(results, scenario, f"{label}: page's own product not recommended",
                  item not in ids, str(ids))
        add_check(results, scenario, f"{label}: every item is in the store's catalog",
                  set(ids) <= catalog, str(set(ids) - catalog))
        add_check(results, scenario, f"{label}: every item has product details for its card",
                  all(str(i) in body.get("products", {}) for i in ids))
        add_check(results, scenario, f"{label}: ranks are 1..n in order",
                  [r.get("rank") for r in recs] == list(range(1, len(recs) + 1)))

        again = client.get(
            f"/snippet/recommendations?visitorid={visitor}&itemid={item}", headers=headers
        ).json()
        add_check(results, scenario, f"{label}: same request gives same list",
                  [r.get("itemid") for r in again.get("recommendations", [])] == ids)

    new = client.get(f"/snippet/recommendations?visitorid={NEW_VISITOR}", headers=headers).json()
    add_check(results, scenario, "New shopper falls back to popular items",
              new.get("segment") == "new_user" and len(new.get("recommendations", [])) > 0,
              str(new.get("segment")))


# ----------------------------------------------------------------------
# Events
# ----------------------------------------------------------------------

def check_events(client, headers, add_check, results, item):
    scenario = "Events"

    add_check(results, scenario, "Events need a store key",
              client.post("/events", json=_event(item)).status_code == 401)

    first = client.post("/events", json=_event(item, timestamp=EVENT_TIME + 1), headers=headers)
    add_check(results, scenario, "Standard view event is accepted",
              first.status_code == 200 and first.json().get("accepted") == 1, first.text[:200])

    repeat = client.post("/events", json=_event(item, timestamp=EVENT_TIME + 1), headers=headers)
    add_check(results, scenario, "Repeated event is counted as a duplicate",
              repeat.status_code == 200 and repeat.json().get("duplicates") == 1, repeat.text[:200])

    batch = [_event(item, "addtocart", timestamp=EVENT_TIME + 2),
             _event(item, "transaction", timestamp=EVENT_TIME + 3)]
    response = client.post("/events", json=batch, headers=headers)
    add_check(results, scenario, "Add-to-cart and purchase batch is accepted",
              response.status_code == 200 and response.json().get("accepted") == 2, response.text[:200])

    bad = [
        ("unknown event type", _event(item, "click")),
        ("missing timestamp", {k: v for k, v in _event(item).items() if k != "timestamp"}),
        ("missing shopper ID", {k: v for k, v in _event(item).items() if k != "visitorid"}),
        ("text product ID", _event("abc")),
    ]
    for label, event in bad:
        r = client.post("/events", json=event, headers=headers)
        add_check(results, scenario, f"Rejects event with {label}", r.status_code in (400, 422),
                  str(r.status_code))

    mixed = client.post("/events", json=[_event(item, timestamp=EVENT_TIME + 9), _event(item, "click")],
                        headers=headers)
    retry = client.post("/events", json=_event(item, timestamp=EVENT_TIME + 9), headers=headers)
    add_check(results, scenario, "A batch with one bad event stores nothing",
              mixed.status_code == 400 and retry.json().get("accepted") == 1, retry.text[:200])

    add_check(results, scenario, "Empty batch is rejected",
              client.post("/events", json=[], headers=headers).status_code == 400)


# ----------------------------------------------------------------------
# Analytics
# ----------------------------------------------------------------------

def _funnel(client, headers, item):
    return client.get(f"/analytics/products/{item}/funnel", headers=headers).json()


def check_analytics(client, headers, add_check, results, catalog, item):
    scenario = "Analytics"

    before = _funnel(client, headers, item)
    client.post("/events", json=[_event(item, timestamp=EVENT_TIME + 100),
                                 _event(item, "addtocart", timestamp=EVENT_TIME + 101)],
                headers=headers)
    after = _funnel(client, headers, item)
    add_check(results, scenario, "Received view shows up in the product funnel",
              after.get("views") == before.get("views", 0) + 1, f"{before.get('views')} -> {after.get('views')}")
    add_check(results, scenario, "Received add-to-cart shows up in the product funnel",
              after.get("addtocarts") == before.get("addtocarts", 0) + 1)

    views, carts, buys = after.get("views", 0), after.get("addtocarts", 0), after.get("purchases", 0)
    add_check(results, scenario, "View-to-cart rate is carts / views",
              views > 0 and abs(after.get("view_to_cart_rate", -1) - carts / views) < 1e-9)
    add_check(results, scenario, "Cart-to-purchase rate is purchases / carts",
              carts > 0 and abs(after.get("cart_to_purchase_rate", -1) - buys / carts) < 1e-9)

    unknown = max(catalog) + 1
    add_check(results, scenario, "Unknown product returns 404",
              client.get(f"/analytics/products/{unknown}/funnel", headers=headers).status_code == 404)

    for order in ("top", "bottom"):
        body = client.get(f"/analytics/products/funnel?n=10&order={order}&sort_by=views",
                          headers=headers).json()
        views_list = [p["views"] for p in body.get("products", [])]
        add_check(results, scenario, f"Product table ({order}) has 10 rows sorted by views",
                  len(views_list) == 10 and views_list == sorted(views_list, reverse=order == "top"),
                  str(views_list))

    for direction in ("rising", "falling"):
        body = client.get(f"/analytics/products/trends?direction={direction}", headers=headers).json()
        rows = body.get("products", [])
        add_check(results, scenario, f"Trends ({direction}) only lists {direction} products",
                  all(p.get("trend") == direction for p in rows)
                  and all((p["change"] > 0) == (direction == "rising") for p in rows),
                  str(len(rows)))

    ratings = client.get("/analytics/ratings", headers=headers).json().get("products", [])
    add_check(results, scenario, "Rating averages are between 1 and 5",
              len(ratings) > 0 and all(1 <= r["average_rating"] <= 5 for r in ratings))
    add_check(results, scenario, "Review count never exceeds rating count",
              all(r["review_count"] <= r["rating_count"] for r in ratings))

    suggestions = client.get(f"/analytics/products/{item}/suggestions", headers=headers)
    rows = suggestions.json().get("suggestions", []) if suggestions.status_code == 200 else []
    add_check(results, scenario, "Suggestions endpoint answers",
              suggestions.status_code == 200, str(suggestions.status_code))
    add_check(results, scenario, "Every suggestion names its evidence",
              all(s.get("evidence") and s.get("message") for s in rows), str(len(rows)))

    complaints = client.get(f"/analytics/products/{item}/complaints", headers=headers)
    add_check(results, scenario, "Complaints endpoint answers",
              complaints.status_code == 200, str(complaints.status_code))


# ----------------------------------------------------------------------
# Dashboard API
# ----------------------------------------------------------------------

def check_dashboard_api(client, headers, add_check, results):
    scenario = "Dashboard API"

    current = client.get("/stores/current", headers=headers)
    add_check(results, scenario, "Sign-in key resolves to its store",
              current.status_code == 200 and current.json().get("store") == STORE, current.text[:100])

    for route in DASHBOARD_ROUTES:
        add_check(results, scenario, f"{route} needs a store key",
                  client.get(route).status_code == 401
                  and client.get(route, headers={KEY_HEADER: "not-a-store"}).status_code == 401)
        r = client.get(route, headers=headers)
        add_check(results, scenario, f"{route} answers with JSON",
                  r.status_code == 200 and r.headers.get("content-type", "").startswith("application/json"),
                  str(r.status_code))

    preflight = client.options(
        "/analytics/products/funnel",
        headers={"Origin": "http://localhost:5173",
                 "Access-Control-Request-Method": "GET",
                 "Access-Control-Request-Headers": KEY_HEADER},
    )
    add_check(results, scenario, "Browser preflight from the dashboard is answered",
              preflight.status_code in (200, 204), str(preflight.status_code))
