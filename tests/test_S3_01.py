"""S3-01 Recs-on-my-site: the snippet, its recommendations and reasons."""

import json
import shutil
import subprocess
from pathlib import Path

import pandas as pd
import pytest
from fastapi.testclient import TestClient

import api.events as api_events
import api.main as api_main
from src.events import EventStore
from src.shopper_reasons import POPULAR, shopper_reason
from src.snippet_contract import (
    GUEST_COOKIE,
    GUEST_ID_MIN,
    ITEM_ATTRIBUTE,
    PLACEHOLDER_ID,
    SnippetResponse,
    VISITOR_ATTRIBUTE,
)
from src.snippet_service import snippet_recommendations, store_catalog

ROOT = Path(__file__).resolve().parents[1]
SNIPPET = ROOT / "snippet" / "snippet.js"
HARNESS = ROOT / "tests" / "snippet_harness.mjs"
NODE = shutil.which("node")

SHOPPER = 939872          # mock demo shopper with history
GUEST = 12_345_678_901    # a guest ID: no history
PRODUCT = 461686          # a mock catalog product


@pytest.fixture(scope="module")
def client():
    return TestClient(api_main.app, headers={"X-Motive-Key": "mock"})


@pytest.fixture(scope="module")
def catalog():
    return store_catalog("mock")


def run_snippet(**scenario):
    if NODE is None:
        pytest.skip("node is not installed")
    scenario.setdefault("placeholderItemId", None)
    out = subprocess.run(
        [NODE, str(HARNESS), str(SNIPPET), json.dumps(scenario)],
        capture_output=True, text=True, timeout=30,
    )
    assert out.returncode == 0, out.stderr
    return json.loads(out.stdout)


def cards(placeholder):
    """(href, name, reason) for each rendered card."""
    if not placeholder or not placeholder.get("children"):
        return []
    section = placeholder["children"][0]
    grid = section["children"][1]
    result = []
    for card in grid["children"]:
        body = card["children"][1]["children"]
        result.append(((card.get("attrs") or {}).get("href"), body[0]["text"], body[2]["text"]))
    return result


SAMPLE_RESPONSE = {
    "visitorid": SHOPPER,
    "segment": "established",
    "recommendations": [
        {"itemid": 1, "rank": 1, "explanation": "Often viewed with Pan, which you looked at"},
        {"itemid": 2, "rank": 2, "explanation": "Similar to Kettle, which you looked at"},
    ],
    "products": {
        "1": {"name": "Lid", "category": "Kitchen", "price": 9.5, "image": "images/1.svg", "url": "#/p/1"},
        "2": {"name": "<b>Mug</b>", "category": "Kitchen", "price": 4, "image": "images/2.svg", "url": "#/p/2"},
    },
}


# 1. Shopper and product IDs from the page --------------------------------

def test_1_snippet_uses_the_contract_names():
    text = SNIPPET.read_text()
    assert f'PLACEHOLDER_ID = "{PLACEHOLDER_ID}"' in text
    assert f'ITEM_ATTRIBUTE = "{ITEM_ATTRIBUTE}"' in text
    assert f'VISITOR_ATTRIBUTE = "{VISITOR_ATTRIBUTE}"' in text
    assert f'GUEST_COOKIE = "{GUEST_COOKIE}"' in text
    assert f"GUEST_ID_MIN = {GUEST_ID_MIN}" in text


def test_1_logged_in_shopper_and_product_are_read_from_the_page():
    result = run_snippet(bodyVisitorId=str(SHOPPER), placeholderItemId=str(PRODUCT),
                         response=SAMPLE_RESPONSE)
    request = [f for f in result["fetches"] if "/snippet/recommendations" in f["url"]][0]
    assert request["url"] == (
        f"http://motive.test/snippet/recommendations?visitorid={SHOPPER}&k=4&itemid={PRODUCT}"
    )
    assert request["key"] == "mock"  # the store key goes in X-Motive-Key, not the URL
    assert GUEST_COOKIE not in result["cookie"]  # logged-in shoppers get no guest cookie


def test_1_guest_gets_a_cookie_id_and_keeps_it():
    result = run_snippet(placeholderItemId=str(PRODUCT), response=SAMPLE_RESPONSE)
    guest = int(result["cookie"].split("=")[1])
    assert guest >= GUEST_ID_MIN
    assert all(f"visitorid={guest}" in f["url"] or f["body"]["visitorid"] == guest
               for f in result["fetches"])

    again = run_snippet(cookie=f"{GUEST_COOKIE}={guest}", placeholderItemId=str(PRODUCT),
                        response=SAMPLE_RESPONSE)
    assert again["cookie"] == f"{GUEST_COOKIE}={guest}"


def test_1_cookie_below_the_guest_range_is_replaced():
    result = run_snippet(cookie=f"{GUEST_COOKIE}=123", placeholderItemId=str(PRODUCT),
                         response=SAMPLE_RESPONSE)
    assert int(result["cookie"].split("=")[1]) >= GUEST_ID_MIN


# 2. Backend call and filled placeholder -----------------------------------

def test_2_placeholder_is_filled_with_cards_and_reasons():
    result = run_snippet(bodyVisitorId=str(SHOPPER), placeholderItemId=str(PRODUCT),
                         response=SAMPLE_RESPONSE)
    section = result["placeholder"]["children"][0]
    assert section["children"][0]["text"] == "Recommended for you"
    assert cards(result["placeholder"]) == [
        ("#/p/1", "Lid", "Often viewed with Pan, which you looked at"),
        # Names are set as text, never as HTML.
        ("#/p/2", "<b>Mug</b>", "Similar to Kettle, which you looked at"),
    ]


def test_2_new_shoppers_see_a_popular_heading():
    response = {**SAMPLE_RESPONSE, "segment": "new_user"}
    result = run_snippet(placeholderItemId=str(PRODUCT), response=response)
    assert result["placeholder"]["children"][0]["children"][0]["text"] == "Popular at this store"


def test_2_endpoint_follows_the_snippet_contract(client):
    body = client.get("/snippet/recommendations",
                      params={"store": "mock", "visitorid": SHOPPER, "k": 4}).json()
    products = body.pop("products")
    SnippetResponse.model_validate(body)  # exactly the contract's fields
    assert body["visitorid"] == SHOPPER and body["segment"] == "established"
    assert [r["rank"] for r in body["recommendations"]] == [1, 2, 3, 4]
    assert set(products) == {str(r["itemid"]) for r in body["recommendations"]}


def test_2_cards_come_only_from_the_stores_catalog(catalog):
    body = snippet_recommendations("mock", SHOPPER, k=6)
    for itemid, card in body["products"].items():
        product = catalog[int(itemid)]
        assert card == {
            "name": product["name"], "category": product["category"],
            "price": float(product["price"]), "image": product["image"],
            "url": f"#/p/{itemid}",
        }


def test_2_current_product_and_out_of_stock_products_are_left_out(catalog):
    first = snippet_recommendations("mock", GUEST, k=4)["recommendations"][0]["itemid"]
    on_page = snippet_recommendations("mock", GUEST, itemid=first, k=4)
    assert first not in [r["itemid"] for r in on_page["recommendations"]]
    for visitor in (SHOPPER, GUEST):
        for r in snippet_recommendations("mock", visitor, k=12)["recommendations"]:
            assert catalog[r["itemid"]]["stock"] > 0


def test_2_endpoint_errors(client):
    assert client.get("/snippet/recommendations", params={"visitorid": 1},
                      headers={"X-Motive-Key": "nope"}).status_code == 401
    assert client.get("/snippet/recommendations").status_code == 422
    assert client.get("/snippet/recommendations", params={"visitorid": 1, "k": 99}).status_code == 422


def test_2_snippet_is_served(client):
    response = client.get("/snippet.js")
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("application/javascript")
    assert response.text == SNIPPET.read_text()


# 3. One-line shopper-facing reasons ---------------------------------------

NAMES = {10: "Classic Duffel", 11: "Soft Pillow", 12: "A" * 60}


def test_3_covisitation_reason_names_the_strongest_history_item():
    evidence = {"covisitation_sources": [
        {"history_itemid": 11, "weighted_contribution": 5.0},
        {"history_itemid": 10, "weighted_contribution": 40.0},
    ]}
    assert shopper_reason(evidence, NAMES) == "Often viewed with Classic Duffel and 1 more item you looked at"


def test_3_content_reason():
    evidence = {"content_sources": [{"history_itemid": 10, "weighted_contribution": 1.0}]}
    assert shopper_reason(evidence, NAMES) == "Similar to Classic Duffel, which you looked at"


def test_3_popularity_reason_and_no_reason():
    assert shopper_reason({"reasons": [{"type": "cold_start_popularity"}]}, NAMES) == POPULAR
    assert shopper_reason({"reasons": [{"type": "popularity"}]}, NAMES) == POPULAR
    assert shopper_reason({}, NAMES) == ""


def test_3_unknown_and_long_names():
    unknown = {"content_sources": [{"history_itemid": 99, "weighted_contribution": 1.0}]}
    assert shopper_reason(unknown, NAMES) == "Similar to an item you looked at"
    long = {"content_sources": [{"history_itemid": 12, "weighted_contribution": 1.0}]}
    assert len(shopper_reason(long, NAMES)) < 80


def test_3_every_reason_on_the_mock_store_matches_its_evidence(catalog):
    from src.snippet_service import store_recommender

    recommender = store_recommender("mock")
    names = {i: p["name"] for i, p in catalog.items()}
    for visitor in [SHOPPER, 1242372, GUEST]:
        body = snippet_recommendations("mock", visitor, k=8)
        evidence = {
            int(e["itemid"]): e
            for e in recommender.recommend_with_evidence(visitor, k=14)["evidence"]
        }
        for rec in body["recommendations"]:
            text = rec["explanation"]
            record = evidence[rec["itemid"]]
            sources = record["covisitation_sources"] or record["content_sources"]
            if sources:
                assert any(names[s["history_itemid"]] in text for s in sources)
            else:
                assert text == POPULAR
            for word in ["brand", "price", "$", "cheap", "best for"]:
                assert word not in text.lower()


# 4. Fallbacks -------------------------------------------------------------

def test_4_no_history_shows_popular_items():
    body = snippet_recommendations("mock", GUEST, k=4)
    assert body["segment"] == "new_user"
    assert {r["explanation"] for r in body["recommendations"]} == {POPULAR}


def test_4_backend_error_leaves_the_page_unchanged():
    result = run_snippet(bodyVisitorId=str(SHOPPER), placeholderItemId=str(PRODUCT), responseOk=False)
    assert result["placeholder"].get("children") is None


def test_4_empty_response_leaves_the_page_unchanged():
    response = {**SAMPLE_RESPONSE, "recommendations": [], "products": {}}
    result = run_snippet(bodyVisitorId=str(SHOPPER), placeholderItemId=str(PRODUCT), response=response)
    assert result["placeholder"].get("children") is None


def test_4_recommender_failure_is_a_server_error(client, monkeypatch):
    import api.snippet as api_snippet

    def broken(*args, **kwargs):
        raise RuntimeError("artifacts missing")

    monkeypatch.setattr(api_snippet, "snippet_recommendations", broken)
    assert client.get("/snippet/recommendations",
                      params={"store": "mock", "visitorid": 1}).status_code == 500


# 5. View events and the track function -----------------------------------

def event_posts(result):
    return [f["body"] for f in result["fetches"] if f["method"] == "POST"]


def test_5_product_page_sends_a_view():
    result = run_snippet(bodyVisitorId=str(SHOPPER), placeholderItemId=str(PRODUCT),
                         response=SAMPLE_RESPONSE)
    [view] = event_posts(result)
    assert set(view) == {"timestamp", "visitorid", "event", "itemid"}
    assert (view["visitorid"], view["event"], view["itemid"]) == (SHOPPER, "view", PRODUCT)
    assert view["timestamp"] > 1_700_000_000_000  # milliseconds


def test_5_no_view_without_a_product():
    result = run_snippet(bodyVisitorId=str(SHOPPER), placeholderItemId=None)
    assert event_posts(result) == []


def test_5_queued_and_later_calls_are_sent():
    result = run_snippet(bodyVisitorId=str(SHOPPER), queue=[["addtocart", PRODUCT]],
                         after=[["transaction", str(PRODUCT)], ["view", 5], ["click", 5]])
    assert result["motiveKeys"] == ["track", "version"]
    assert [(e["event"], e["itemid"]) for e in event_posts(result)] == [
        ("addtocart", PRODUCT), ("transaction", PRODUCT),  # view and click are not tracked calls
    ]


def test_5_events_the_snippet_sends_are_accepted(tmp_path, monkeypatch):
    monkeypatch.setattr(api_events, "event_store", EventStore(received_root=tmp_path))
    client = TestClient(api_main.app, headers={"X-Motive-Key": "mock"})
    result = run_snippet(bodyVisitorId=str(SHOPPER), placeholderItemId=str(PRODUCT),
                         queue=[["addtocart", PRODUCT]], after=[["transaction", PRODUCT]],
                         response=SAMPLE_RESPONSE)
    for body in event_posts(result):
        response = client.post("/events", params={"store": "mock"}, json=body)
        assert response.status_code == 200, response.json()
        assert response.json()["accepted"] == 1
    stored = pd.read_csv(next(tmp_path.rglob("*.csv")))
    assert sorted(stored["event"]) == ["addtocart", "transaction", "view"]
