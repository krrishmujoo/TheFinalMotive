"""Task tests for S3-02: suggest what to fix for a weak product, with its evidence."""

from pathlib import Path

import pandas as pd
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

import api.funnel as funnel_api
import api.suggestions as suggestions_api
from src.suggestions import product_suggestions, store_suggestions


DAY = 24 * 60 * 60 * 1000
AS_OF = 1443657600000  # 2015-10-01 00:00 UTC
EARLIER = 1438387200000  # 2015-08-01, before the 30-day recent window
RECENT = 1441843200000  # 2015-09-10, inside the recent window

# itemid: (views, add-to-carts, purchases)
FUNNEL_PLAN = {
    1: (100, 2, 0),  # view-to-cart 2%   -> low_view_to_cart
    2: (100, 20, 2),  # cart-to-purchase 10% -> low_cart_to_purchase
    3: (100, 10, 8),  # healthy
    4: (40, 0, 0),  # too few views to judge
    5: (300, 30, 15),  # healthy
    6: (50, 1, 0),  # exactly 50 views, 2% -> low_view_to_cart
}

# itemid: (earlier stars, recent stars)
RATING_PLAN = {
    1: ([2, 3, 2, 3], []),  # average 2.5 -> low_rating
    3: ([5, 5, 5], [3, 3, 3]),  # 5.0 -> 3.0 -> falling_rating
    5: ([3, 3, 3], []),  # exactly 3.0 -> low_rating
    6: ([1, 1], []),  # too few ratings
    7: ([5, 5], [1, 1, 1]),  # low_rating, but too few earlier ratings to be falling
    9: ([4, 4, 4, 4], [3, 4, 3, 4]),  # drop of exactly 0.5 -> falling_rating
    10: ([4, 4, 4, 4], [4, 4, 4, 3]),  # drop of 0.25 -> not falling
}


def _events():
    rows, t = [], RECENT
    for itemid, (views, carts, purchases) in FUNNEL_PLAN.items():
        for event, count in (("view", views), ("addtocart", carts), ("transaction", purchases)):
            for k in range(count):
                t += 1000
                rows.append((t, k, event, itemid))
    return pd.DataFrame(rows, columns=["timestamp", "visitorid", "event", "itemid"])


def _ratings():
    rows, visitor = [], 0
    for itemid, (earlier, recent) in RATING_PLAN.items():
        for when, stars_list in ((EARLIER, earlier), (RECENT, recent)):
            for stars in stars_list:
                visitor += 1
                rows.append((when + visitor, visitor, itemid, stars))
    # Item 8: 3 earlier fives, 2 recent fours, and a one-star rating exactly at AS_OF.
    for stars, when in ((5, EARLIER), (5, EARLIER), (5, EARLIER), (4, RECENT), (4, RECENT), (1, AS_OF)):
        visitor += 1
        rows.append((when + (visitor if when != AS_OF else 0), visitor, 8, stars))
    return pd.DataFrame(rows, columns=["timestamp", "visitorid", "itemid", "stars"])


def _rules(suggestions, itemid):
    return [s["rule"] for s in suggestions if s["itemid"] == itemid]


def _by(suggestions, itemid, rule):
    found = [s for s in suggestions if s["itemid"] == itemid and s["rule"] == rule]
    assert len(found) == 1
    return found[0]


@pytest.fixture
def suggestions():
    return store_suggestions(_events(), _ratings(), as_of=AS_OF)


# Criterion 1
def test_S3_02_low_view_to_cart(suggestions):
    store_rate = 63 / 690

    one = _by(suggestions, 1, "low_view_to_cart")
    assert one["evidence"] == {
        "views": 100,
        "addtocarts": 2,
        "view_to_cart_rate": pytest.approx(0.02),
        "store_view_to_cart_rate": pytest.approx(store_rate),
    }
    assert one["message"] == (
        "Viewed 100 times but added to cart 2.0% of the time; the store average is 9.1%. "
        "Review the product page to see what stops shoppers adding it to the cart."
    )

    assert "low_view_to_cart" in _rules(suggestions, 6)  # exactly MIN_VIEWS
    assert "low_view_to_cart" not in _rules(suggestions, 4)  # 40 views
    for healthy in (2, 3, 5):
        assert "low_view_to_cart" not in _rules(suggestions, healthy)


# Criterion 2
def test_S3_02_low_cart_to_purchase(suggestions):
    two = _by(suggestions, 2, "low_cart_to_purchase")
    assert two["evidence"] == {
        "addtocarts": 20,
        "purchases": 2,
        "cart_to_purchase_rate": pytest.approx(0.1),
        "store_cart_to_purchase_rate": pytest.approx(25 / 63),
    }
    assert two["message"] == (
        "Added to cart 20 times but bought 10.0% of the time; the store average is 39.7%. "
        "Look at what happens between the cart and checkout for this product."
    )

    assert "low_cart_to_purchase" not in _rules(suggestions, 1)  # 0% but only 2 carts
    for healthy in (3, 5):
        assert "low_cart_to_purchase" not in _rules(suggestions, healthy)


# Criterion 3
def test_S3_02_low_rating(suggestions):
    stars = _ratings()["stars"]
    store_average = stars.mean()

    one = _by(suggestions, 1, "low_rating")
    assert one["evidence"] == {
        "average_rating": pytest.approx(2.5),
        "rating_count": 4,
        "store_average_rating": pytest.approx(store_average),
    }
    assert one["message"] == (
        f"Rated 2.5 stars on average from 4 ratings; the store average is {store_average:.1f}. "
        "Read its low-star reviews to find the common complaint."
    )

    assert "low_rating" in _rules(suggestions, 5)  # exactly 3.0
    assert "low_rating" in _rules(suggestions, 7)
    assert "low_rating" not in _rules(suggestions, 6)  # only 2 ratings
    assert "low_rating" not in _rules(suggestions, 3)  # average 4.0


# Criterion 4
def test_S3_02_falling_rating(suggestions):
    three = _by(suggestions, 3, "falling_rating")
    assert three["evidence"] == {
        "earlier_average": pytest.approx(5.0),
        "earlier_count": 3,
        "recent_average": pytest.approx(3.0),
        "recent_count": 3,
        "recent_days": 30,
    }
    assert three["message"] == (
        "Average rating fell from 5.0 (3 ratings) to 3.0 (3 ratings) in the last 30 days. "
        "Check what changed recently for this product."
    )

    assert "falling_rating" in _rules(suggestions, 9)  # drop of exactly 0.5
    assert "falling_rating" not in _rules(suggestions, 10)  # drop of 0.25
    assert "falling_rating" not in _rules(suggestions, 7)  # only 2 earlier ratings
    # Item 8's one-star rating is exactly at AS_OF, so it is ignored: 2 recent ratings only.
    assert "falling_rating" not in _rules(suggestions, 8)


# Criterion 5
FORMATS = {
    "low_view_to_cart": lambda e: [
        f"{e['views']:,}", f"{e['view_to_cart_rate']:.1%}", f"{e['store_view_to_cart_rate']:.1%}"
    ],
    "low_cart_to_purchase": lambda e: [
        f"{e['addtocarts']:,}", f"{e['cart_to_purchase_rate']:.1%}", f"{e['store_cart_to_purchase_rate']:.1%}"
    ],
    "low_rating": lambda e: [
        f"{e['average_rating']:.1f}", f"{e['rating_count']:,}", f"{e['store_average_rating']:.1f}"
    ],
    "falling_rating": lambda e: [
        f"{e['earlier_average']:.1f}", f"{e['earlier_count']:,}",
        f"{e['recent_average']:.1f}", f"{e['recent_count']:,}", f"{e['recent_days']}"
    ],
}


def test_S3_02_every_message_number_matches_its_evidence(suggestions):
    assert suggestions
    for suggestion in suggestions:
        message = suggestion["message"]
        for text in FORMATS[suggestion["rule"]](suggestion["evidence"]):
            assert text in message, (suggestion["rule"], text, message)


def test_S3_02_store_averages_are_pooled(suggestions):
    store_rates = [
        s["evidence"]["store_view_to_cart_rate"]
        for s in suggestions
        if s["rule"] == "low_view_to_cart"
    ]
    # Pooled over all products: 63 add-to-carts / 690 views, not a mean of per-product rates.
    assert len(store_rates) == 2
    assert store_rates == [pytest.approx(63 / 690)] * 2


def test_S3_02_order_is_by_item_then_rule(suggestions):
    keys = [(s["itemid"], s["rule"]) for s in suggestions]
    assert keys[:2] == [(1, "low_view_to_cart"), (1, "low_rating")]
    assert [k[0] for k in keys] == sorted(k[0] for k in keys)


# Criterion 6
def test_S3_02_default_as_of_is_midnight_after_latest_rating():
    events, ratings = _events(), _ratings()

    default = store_suggestions(events, ratings)

    assert default == store_suggestions(events, ratings, as_of=AS_OF + DAY)
    # With the window ending at 10-02, item 8's one-star rating counts:
    # 5.0 earlier -> 3.0 recent.
    assert "falling_rating" in _rules(default, 8)


# Criterion 7
def test_S3_02_nothing_to_flag_and_empty_inputs():
    events, ratings = _events(), _ratings()

    assert product_suggestions(events, ratings, 3, as_of=AS_OF) == [
        s for s in store_suggestions(events, ratings, as_of=AS_OF) if s["itemid"] == 3
    ]
    assert product_suggestions(events, ratings, 999, as_of=AS_OF) == []
    assert store_suggestions(events.iloc[0:0], ratings.iloc[0:0]) == []


@pytest.mark.parametrize("column", ["timestamp", "itemid", "stars"])
def test_S3_02_missing_rating_column_raises(column):
    with pytest.raises(ValueError):
        store_suggestions(_events(), _ratings().drop(columns=[column]))


def test_S3_02_missing_event_column_raises():
    with pytest.raises(ValueError):
        store_suggestions(_events().drop(columns=["event"]), _ratings())


def test_S3_02_inputs_not_modified():
    events, ratings = _events(), _ratings()
    events_before, ratings_before = events.copy(), ratings.copy()

    store_suggestions(events, ratings, as_of=AS_OF)

    pd.testing.assert_frame_equal(events, events_before)
    pd.testing.assert_frame_equal(ratings, ratings_before)


# Criterion 8
@pytest.fixture
def client():
    events, ratings = _events(), _ratings()
    app = FastAPI()
    app.include_router(suggestions_api.router)
    app.dependency_overrides[funnel_api.get_events] = lambda: events
    app.dependency_overrides[suggestions_api.get_ratings] = lambda: ratings
    return TestClient(app, headers={"X-Motive-Key": "mock"})


def test_S3_02_api_returns_product_suggestions(client):
    response = client.get("/analytics/products/2/suggestions")

    assert response.status_code == 200
    body = response.json()
    assert body["itemid"] == 2
    assert [s["rule"] for s in body["suggestions"]] == ["low_cart_to_purchase"]
    assert body["suggestions"][0]["evidence"]["addtocarts"] == 20


def test_S3_02_api_empty_list_when_nothing_to_flag(client):
    for itemid in (4, 999):
        response = client.get(f"/analytics/products/{itemid}/suggestions")
        assert response.status_code == 200
        assert response.json() == {"itemid": itemid, "suggestions": []}


# Criterion 9
def _client_with_real_ratings():
    events = _events()
    app = FastAPI()
    app.include_router(suggestions_api.router)
    app.dependency_overrides[funnel_api.get_events] = lambda: events
    return TestClient(app, headers={"X-Motive-Key": "mock"})


def test_S3_02_api_reads_ratings_path_from_env(monkeypatch, tmp_path):
    path = tmp_path / "ratings.csv"
    _ratings().to_csv(path, index=False)
    monkeypatch.setenv(suggestions_api.RATINGS_PATH_ENV, str(path))

    body = _client_with_real_ratings().get("/analytics/products/1/suggestions").json()

    assert [s["rule"] for s in body["suggestions"]] == ["low_view_to_cart", "low_rating"]


def test_S3_02_default_ratings_are_the_mock_store(monkeypatch):
    monkeypatch.delenv(suggestions_api.RATINGS_PATH_ENV, raising=False)
    mock = Path(__file__).resolve().parents[1] / "data" / "mock" / "ratings.csv"

    assert suggestions_api.DEFAULT_RATINGS_PATH.resolve() == mock
    assert len(suggestions_api.get_ratings("mock")) > 0


def test_S3_02_api_503_without_ratings_file(monkeypatch, tmp_path):
    monkeypatch.setenv(suggestions_api.RATINGS_PATH_ENV, str(tmp_path / "missing.csv"))

    response = _client_with_real_ratings().get("/analytics/products/1/suggestions")

    assert response.status_code == 503
    assert response.json() == {"detail": "No rating data loaded."}


@pytest.mark.parametrize(
    "content",
    [
        "timestamp,visitorid,itemid,stars\n1441843200000,1,100,7\n",  # stars out of range
        "timestamp,visitorid,itemid\n1441843200000,1,100\n",  # missing column
    ],
)
def test_S3_02_api_503_for_bad_ratings_file(monkeypatch, tmp_path, content):
    path = tmp_path / "ratings.csv"
    path.write_text(content)
    monkeypatch.setenv(suggestions_api.RATINGS_PATH_ENV, str(path))

    response = _client_with_real_ratings().get("/analytics/products/1/suggestions")

    assert response.status_code == 503
    assert response.json() == {"detail": "Rating data is not in the store ratings format."}


# Criterion 10
def test_S3_02_main_app_routes_suggestions(monkeypatch):
    import api.main as api_main

    monkeypatch.delenv(funnel_api.EVENTS_PATH_ENV, raising=False)
    monkeypatch.delenv(suggestions_api.RATINGS_PATH_ENV, raising=False)
    client = TestClient(api_main.app, headers={"X-Motive-Key": "mock"})

    response = client.get("/analytics/products/1/suggestions")

    assert response.status_code == 200
    assert response.headers["content-type"].startswith("application/json")
    assert response.json()["itemid"] == 1
