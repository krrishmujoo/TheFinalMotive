"""Recommendations for the snippet on a store's own pages (S3-01).

Each store gets its own recommender, loaded from that store's artifacts
(src/config.py), so a store's shoppers are only ever shown that store's
products. The response follows the snippet contract
(src/snippet_contract.build_snippet_response): visitor ID, segment, and ranked
items with a one-line reason built from recorded evidence
(src/shopper_reasons.py). Items with no recorded reason are left out.

Alongside it, `products` carries what the snippet needs to draw a card for
each recommended item: name, category, price, image and link. These come only
from the store's own catalog (S1-06); nothing is taken from Retailrocket or
invented.
"""

from __future__ import annotations

from functools import lru_cache
from typing import Optional

from src.config import CONFIGS, get_config
from src.recommender import Recommender
from src.shopper_reasons import shopper_reason
from src.snippet_contract import build_snippet_response
from src.store_data import STORE_DIRS, load_store

DEFAULT_K = 4
MAX_K = 12

# How each store links to a product page. Set when a store is set up; the
# mock store uses hash routes.
PRODUCT_URLS = {
    "mock": "#/p/{itemid}",
}

# The sites each store's pages are served from. The snippet runs there and
# calls Motive from the browser, so these origins are allowed by CORS
# (api/main.py). More can be added when hosting with MOTIVE_ALLOWED_ORIGINS.
STORE_ORIGINS = {
    "mock": ("http://localhost:5174", "http://127.0.0.1:5174"),
}


def known_store(store: str) -> bool:
    return store in STORE_DIRS and store in CONFIGS


@lru_cache(maxsize=None)
def store_recommender(store: str) -> Recommender:
    return Recommender(get_config(store))


@lru_cache(maxsize=None)
def store_catalog(store: str) -> dict:
    """{itemid: product row} from the store's validated catalog."""
    products = load_store(store).products
    return {int(row["itemid"]): row for row in products.to_dict(orient="records")}


def _card(store: str, product: dict) -> dict:
    template = PRODUCT_URLS.get(store)
    return {
        "name": product["name"],
        "category": product["category"],
        "price": float(product["price"]),
        "image": product["image"],
        "url": template.format(itemid=product["itemid"]) if template else None,
    }


def snippet_recommendations(store: str, visitorid: int, itemid: Optional[int] = None,
                            k: int = DEFAULT_K, recommender=None, catalog=None) -> dict:
    """What the snippet receives for one shopper, optionally on one product page.

    The product being viewed and products out of stock are left out, so the
    recommender is asked for a few more than k.
    """
    if not known_store(store):
        raise KeyError(f"unknown store: {store}")
    k = max(1, min(int(k), MAX_K))
    recommender = recommender or store_recommender(store)
    catalog = catalog if catalog is not None else store_catalog(store)
    names = {i: p["name"] for i, p in catalog.items()}

    result = recommender.recommend_with_evidence(user_id=int(visitorid), k=k + 6)
    evidence = {int(e["itemid"]): e for e in result["evidence"]}

    records, reasons = [], []
    for item in result["recommendations"]["itemid"].astype(int):
        product = catalog.get(item)
        if item == itemid or product is None or product["stock"] <= 0:
            continue
        reason = shopper_reason(evidence.get(item, {}), names)
        if not reason:
            continue
        records.append({"itemid": item})
        reasons.append({"itemid": item, "explanation": reason})
        if len(records) == k:
            break

    response = build_snippet_response({
        "user_id": int(visitorid),
        "segment": result["segment"],
        "recommendations": records,
        "explanations": reasons,
    })
    body = response.model_dump()
    body["products"] = {
        str(r["itemid"]): _card(store, catalog[r["itemid"]])
        for r in body["recommendations"]
    }
    return body
