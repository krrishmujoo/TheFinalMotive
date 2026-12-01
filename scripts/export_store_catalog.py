"""Export the mock catalog for the mock store's site (S2-02).

    python -m scripts.export_store_catalog

Writes store/src/data/catalog.json (products, categories and demo shopper
accounts from data/mock/) and one placeholder image per product in
store/public/images/<itemid>.svg, the path each product's `image` column
names. The store bundles these as its own files, so it never asks Motive's
backend for its catalog.
"""

from __future__ import annotations

import json
from html import escape
from pathlib import Path

import pandas as pd

from src.store_data import STORE_DIRS, load_store

PROJECT_ROOT = Path(__file__).resolve().parents[1]
STORE_DIR = PROJECT_ROOT / "store"
CATALOG_PATH = STORE_DIR / "src" / "data" / "catalog.json"
PUBLIC_DIR = STORE_DIR / "public"

# One soft colour per category, in category order.
COLOURS = [
    "#E8D5C4", "#D4E2D4", "#C9D6EA", "#F1D3B3", "#E4D1E8", "#D6E5E3",
    "#F3E0C7", "#D8E3C3", "#E9CFCF", "#CFD8E8", "#E6E0CF", "#D9D2E9",
]


def slug(text: str) -> str:
    return "-".join(text.lower().split())


def product_svg(name: str, category: str, colour: str) -> str:
    initials = "".join(word[0] for word in name.split()[:2]).upper()
    return (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 400 400" role="img" '
        f'aria-label="{escape(name)}">'
        f'<rect width="400" height="400" fill="{colour}"/>'
        '<circle cx="200" cy="175" r="88" fill="#ffffff" fill-opacity="0.55"/>'
        '<text x="200" y="198" text-anchor="middle" font-family="Helvetica, Arial, sans-serif" '
        f'font-size="64" font-weight="600" fill="#3b3b3b">{escape(initials)}</text>'
        '<text x="200" y="330" text-anchor="middle" font-family="Helvetica, Arial, sans-serif" '
        f'font-size="22" fill="#555555">{escape(category)}</text>'
        "</svg>\n"
    )


def build_catalog(store: str = "mock") -> tuple[dict, dict]:
    data = load_store(store)
    if data.rejected:
        raise SystemExit(f"store data has rejected rows: {data.rejected[:5]}")
    shoppers = pd.read_csv(STORE_DIRS[store] / "shoppers.csv")

    categories = sorted(data.products["category"].unique())
    colours = {c: COLOURS[i % len(COLOURS)] for i, c in enumerate(categories)}

    products = [
        {
            "itemid": int(row.itemid),
            "name": row.name,
            "category": row.category,
            "categorySlug": slug(row.category),
            "price": round(float(row.price), 2),
            "stock": int(row.stock),
            "image": row.image,
        }
        for row in data.products.itertuples(index=False)
    ]
    catalog = {
        "store": store,
        "categories": [{"name": c, "slug": slug(c)} for c in categories],
        "products": products,
        "shoppers": [
            {"visitorid": int(s.visitorid), "displayName": s.display_name}
            for s in shoppers.itertuples(index=False)
        ],
    }
    images = {
        p["image"]: product_svg(p["name"], p["category"], colours[p["category"]])
        for p in products
    }
    return catalog, images


def export(store: str = "mock") -> None:
    catalog, images = build_catalog(store)
    CATALOG_PATH.parent.mkdir(parents=True, exist_ok=True)
    CATALOG_PATH.write_text(json.dumps(catalog, indent=1) + "\n")
    for relative, svg in images.items():
        path = PUBLIC_DIR / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(svg)
    print(f"{len(catalog['products'])} products, {len(images)} images -> {STORE_DIR}")


if __name__ == "__main__":
    export()
