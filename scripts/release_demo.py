"""Scripted release demo (Sprint 4, Release-demo).

Walks the end-to-end flow the release demo shows, against a running Motive API:

  1. Owner: the store's data is loaded; the owner sees its top products.
  2. Shopper: a shopper opens a product page and gets explained recommendations,
     then views, adds to cart and buys one of them (the events the snippet sends).
  3. Owner: the dashboard numbers for that product now include the shopper's visit.

    python -m scripts.release_demo                       # in-process, no server needed
    python -m scripts.release_demo --api http://localhost:8000 --key mock
    python -m scripts.release_demo --api https://motive-api-9awe.onrender.com --key mk_...

In-process runs write received events to a temporary folder. Against a server,
the demo's events are stored like any shopper's.
"""

from __future__ import annotations

import argparse
import time
from contextlib import contextmanager

import httpx
import pandas as pd

from src.store_data import STORE_DIRS

KEY_HEADER = "X-Motive-Key"


@contextmanager
def open_client(api, key):
    if api:
        with httpx.Client(base_url=api.rstrip("/"), headers={KEY_HEADER: key}, timeout=120) as c:
            yield c
    else:
        from scripts.regression_store import isolated_app

        with isolated_app() as c:
            c.headers[KEY_HEADER] = key
            yield c


def ok(response):
    if response.status_code >= 400:
        raise SystemExit(f"FAILED {response.request.method} {response.request.url.path}: "
                         f"{response.status_code} {response.text[:300]}")
    return response.json()


def step(n, title):
    print(f"\n{'=' * 70}\n{n}. {title}\n{'=' * 70}")


def funnel_line(f):
    return (f"views {f['views']}, carts {f['addtocarts']}, purchases {f['purchases']}, "
            f"view-to-cart {f['view_to_cart_rate']:.1%}")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--api", help="Motive API base URL; omit to run in-process")
    parser.add_argument("--key", default="mock", help="store key (the store name in development)")
    parser.add_argument("--pause", type=float, default=0, help="seconds to pause between steps")
    args = parser.parse_args(argv)

    shoppers = pd.read_csv(STORE_DIRS["mock"] / "shoppers.csv")
    shopper = shoppers.iloc[0]
    visitor = int(shopper["visitorid"])

    with open_client(args.api, args.key) as client:
        if args.api:
            print("Health:", ok(client.get("/health")))

        step(1, "Owner: store data is loaded")
        store = ok(client.get("/stores/current"))["store"]
        print(f"Signed in as store '{store}'.")
        top = ok(client.get("/analytics/products/funnel?n=5&order=top&sort_by=views"))["products"]
        print("Top products by views:")
        for p in top:
            print(f"  {p['itemid']}: {funnel_line(p)}")
        page_item = int(top[0]["itemid"])
        time.sleep(args.pause)

        step(2, f"Shopper: {shopper['display_name']} ({visitor}) opens product {page_item}")
        recs = ok(client.get(f"/snippet/recommendations?visitorid={visitor}&itemid={page_item}"))
        print(f"Segment: {recs['segment']}")
        for r in recs["recommendations"]:
            name = recs.get("products", {}).get(str(r["itemid"]), {}).get("name", r["itemid"])
            print(f"  #{r['rank']} {name} — {r['explanation']}")
        if not recs["recommendations"]:
            raise SystemExit("FAILED: no recommendations")
        picked = int(recs["recommendations"][0]["itemid"])
        before = ok(client.get(f"/analytics/products/{picked}/funnel"))

        now = int(time.time() * 1000)
        events = [{"timestamp": now + i, "visitorid": visitor, "event": e, "itemid": picked}
                  for i, e in enumerate(["view", "addtocart", "transaction"])]
        sent = ok(client.post("/events", json=events))
        print(f"Shopper views, adds to cart and buys item {picked}: {sent['accepted']} events accepted.")
        time.sleep(args.pause)

        step(3, f"Owner: dashboard shows the engagement on item {picked}")
        after = ok(client.get(f"/analytics/products/{picked}/funnel"))
        print(f"  before: {funnel_line(before)}")
        print(f"  after:  {funnel_line(after)}")
        grew = (after["views"] - before["views"], after["addtocarts"] - before["addtocarts"],
                after["purchases"] - before["purchases"])
        if grew != (1, 1, 1):
            raise SystemExit(f"FAILED: expected +1 view, cart and purchase, got {grew}")
        for s in ok(client.get(f"/analytics/products/{picked}/suggestions"))["suggestions"]:
            print(f"  Suggestion: {s['message']}")

    print("\nDemo complete: owner data -> explained recommendations -> engagement on the dashboard.")


if __name__ == "__main__":
    main()
