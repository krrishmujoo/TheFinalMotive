"""S2-02 Mock-store: the store's site follows the snippet contract.

CI runs pytest only, so these tests check the store's source and exported
catalog statically. The pages were also checked in a browser (see the task
doc).
"""

import json
import re
from pathlib import Path

import pytest

from scripts.export_store_catalog import CATALOG_PATH, PUBLIC_DIR, build_catalog
from src.snippet_contract import (
    GUEST_COOKIE,
    GUEST_ID_MIN,
    ITEM_ATTRIBUTE,
    PLACEHOLDER_ID,
    SCRIPT_TAG,
    VISITOR_ATTRIBUTE,
)
from src.store_data import load_store

STORE = Path(__file__).resolve().parents[1] / "store"
SRC = STORE / "src"


def source_files():
    return sorted(p for p in SRC.rglob("*") if p.suffix in {".js", ".jsx"})


def read(relative):
    return (STORE / relative).read_text()


# 1. Store UI from the mock catalog --------------------------------------

def test_1_catalog_export_matches_the_mock_data():
    catalog, images = build_catalog("mock")
    assert json.loads(CATALOG_PATH.read_text()) == catalog
    for relative, svg in images.items():
        assert (PUBLIC_DIR / relative).read_text() == svg


def test_1_catalog_has_every_product_with_its_fields():
    catalog = json.loads(CATALOG_PATH.read_text())
    mock = load_store("mock")
    assert [p["itemid"] for p in catalog["products"]] == mock.products["itemid"].tolist()
    assert {c["name"] for c in catalog["categories"]} == set(mock.products["category"])
    for product in catalog["products"]:
        assert set(product) == {"itemid", "name", "category", "categorySlug", "price", "stock", "image"}
        assert (PUBLIC_DIR / product["image"]).is_file()


def test_1_store_has_home_category_product_cart_and_checkout_pages():
    app = read("src/App.jsx")
    for page in ["HomePage", "CategoryPage", "ProductPage", "CartPage", "CheckoutPage"]:
        assert (SRC / "pages" / f"{page}.jsx").is_file()
        assert f"<{page}" in app
    for route in ['"c"', '"p"', '"cart"', '"checkout"']:
        assert route in app


# 2. Product ID and empty placeholder on every product page ---------------

def test_2_product_page_has_an_empty_placeholder_with_the_item_id():
    motive = read("src/motive.js")
    assert f'PLACEHOLDER_ID = "{PLACEHOLDER_ID}"' in motive
    assert f'ITEM_ATTRIBUTE = "{ITEM_ATTRIBUTE}"' in motive

    page = read("src/pages/ProductPage.jsx")
    assert "{ id: PLACEHOLDER_ID, [ITEM_ATTRIBUTE]: product.itemid }" in page
    # Rendered with no children, so the snippet owns its contents.
    assert re.search(r"<div key=\{product\.itemid\} \{\.\.\.placeholder\}></div>", page)
    assert "Product ID: {product.itemid}" in page


# 3. Shopper ID -----------------------------------------------------------

def test_3_shopper_id_follows_the_contract():
    shopper = read("src/shopper.js")
    assert f'VISITOR_ATTRIBUTE = "{VISITOR_ATTRIBUTE}"' in shopper
    assert f'GUEST_COOKIE = "{GUEST_COOKIE}"' in shopper
    assert f"GUEST_ID_MIN = {GUEST_ID_MIN:_}" in shopper
    assert "document.body.setAttribute(VISITOR_ATTRIBUTE" in shopper
    assert "document.body.removeAttribute(VISITOR_ATTRIBUTE)" in shopper


def test_3_demo_accounts_are_trained_on_shoppers():
    from src.artifacts import load_artifacts

    trained = load_artifacts()["user_history_count"]
    catalog = json.loads(CATALOG_PATH.read_text())
    assert catalog["shoppers"]
    assert all(s["visitorid"] in trained for s in catalog["shoppers"])
    assert all(s["visitorid"] < GUEST_ID_MIN for s in catalog["shoppers"])


# 4. Snippet as the only link ---------------------------------------------

def test_4_page_loads_the_snippet_with_the_contract_script_tag():
    html = read("index.html")
    tag = SCRIPT_TAG.format(MOTIVE_HOST="%MOTIVE_HOST%", STORE_KEY="%MOTIVE_STORE_KEY%")
    assert tag in html
    assert html.count("<script") == 3  # queue stub, snippet, app entry


@pytest.mark.parametrize("path", source_files(), ids=lambda p: p.name)
def test_4_store_code_never_calls_a_backend(path):
    text = path.read_text()
    for call in ["fetch(", "XMLHttpRequest", "sendBeacon", "WebSocket", "EventSource",
                 "axios", "/events", "/recommend", "127.0.0.1", "localhost"]:
        assert call not in text, f"{path.name} contains {call}"


def test_4_add_to_cart_and_purchase_call_the_snippet():
    motive = read("src/motive.js")
    assert "window.Motive.track(event, itemid)" in motive
    assert 'track("addtocart", itemid)' in motive
    assert 'track("transaction", itemid)' in motive

    cart = read("src/cart.js")
    assert "trackAddToCart(itemid)" in cart
    assert "trackPurchase(line.itemid)" in cart

    # Only motive.js touches window.Motive.
    for path in source_files():
        if path.name != "motive.js":
            assert "window.Motive" not in path.read_text(), path.name
