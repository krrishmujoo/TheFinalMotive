"""S2-03 Product-funnel: per-product numbers, date range, trends and API."""

import math

import pandas as pd
import pytest
from fastapi.testclient import TestClient

import api.main as api_main
from api.analytics import store_data
from src.analytics.funnel import (
    FUNNEL_COLUMNS,
    counts,
    funnel_records,
    product_funnel,
    rank_products,
    to_ms,
)
from src.snippet_contract import EVENT_COLUMNS
from src.store_data import PRODUCT_COLUMNS, load_store, load_tables

DAY = 86_400_000
MON = to_ms("2026-11-02")  # a Monday


def ev(day, visitor, kind, item, tid=None, minute=0):
    return (MON + day * DAY + minute * 60_000, visitor, kind, item, tid)


# Week 1 = Nov 2-8, week 2 = Nov 9-15.
# Item 1: 4 views, 2 carts, 1 purchase.  Item 2: 2 views, 1 cart, 0 purchases.
# Item 3: in the catalog, never seen.    Item 4: 12 views in week 2, 2 in week 1 (rising).
# Item 5: 10 views in week 1, 1 in week 2 (falling).
ROWS = (
    [ev(0, 7, "view", 1), ev(0, 7, "addtocart", 1, minute=1), ev(0, 7, "transaction", 1, 50, minute=2),
     ev(1, 8, "view", 1), ev(8, 8, "view", 1), ev(9, 9, "view", 1), ev(9, 9, "addtocart", 1, minute=1),
     ev(2, 7, "view", 2), ev(10, 8, "view", 2), ev(10, 8, "addtocart", 2, minute=1)]
    + [ev(3, v, "view", 4) for v in (20, 21)]
    + [ev(11, v, "view", 4) for v in range(30, 42)]
    + [ev(4, v, "view", 5) for v in range(50, 60)]
    + [ev(12, 60, "view", 5)]
)


@pytest.fixture(scope="module")
def data():
    catalog = pd.DataFrame(
        [(i, f"Item {i}", "Kitchen", 9.99, 3, f"images/{i}.svg") for i in (1, 2, 3, 4, 5)],
        columns=PRODUCT_COLUMNS,
    )
    events = pd.DataFrame(ROWS, columns=EVENT_COLUMNS)
    empty_ratings = pd.DataFrame(columns=["timestamp", "visitorid", "itemid", "stars"])
    empty_reviews = pd.DataFrame(columns=["review_id", "timestamp", "visitorid", "itemid", "stars", "text"])
    loaded = load_tables(catalog, events, empty_ratings, empty_reviews)
    assert not loaded.rejected
    return loaded


@pytest.fixture(scope="module")
def funnel(data):
    return product_funnel(data.events, itemids=data.products["itemid"]).set_index("itemid")


@pytest.fixture
def client(data):
    api_main.app.dependency_overrides[store_data] = lambda store: data
    yield TestClient(api_main.app)
    api_main.app.dependency_overrides.clear()


# 1. Per-product counts and rates ----------------------------------------

def test_1_counts_and_rates(funnel):
    one = funnel.loc[1]
    assert (one["views"], one["addtocarts"], one["purchases"]) == (4, 2, 1)
    assert one["view_to_cart"] == pytest.approx(0.5)
    assert one["cart_to_purchase"] == pytest.approx(0.5)

    two = funnel.loc[2]
    assert (two["views"], two["addtocarts"], two["purchases"]) == (2, 1, 0)
    assert two["cart_to_purchase"] == 0


def test_1_catalog_products_without_events_show_zero_and_no_rate(funnel):
    three = funnel.loc[3]
    assert (three["views"], three["addtocarts"], three["purchases"]) == (0, 0, 0)
    assert math.isnan(three["view_to_cart"]) and math.isnan(three["cart_to_purchase"])


def test_1_columns(funnel):
    assert ("itemid",) + tuple(funnel.columns) == FUNNEL_COLUMNS


# 2. Optional date range, start inclusive and end exclusive ---------------

def test_2_start_inclusive_end_exclusive(data):
    # Exactly the first event's timestamp is in; exactly the end is out.
    start = pd.Timestamp(MON, unit="ms")
    end = pd.Timestamp(MON + 2 * 60_000, unit="ms")  # the purchase's timestamp
    row = product_funnel(data.events, start=start, end=end).set_index("itemid").loc[1]
    assert (row["views"], row["addtocarts"], row["purchases"]) == (1, 1, 0)


def test_2_week_two_only(data):
    funnel = product_funnel(data.events, start="2026-11-09", end="2026-11-16",
                            itemids=data.products["itemid"]).set_index("itemid")
    assert funnel.loc[1, "views"] == 2
    assert funnel.loc[4, "views"] == 12
    assert funnel.loc[5, "views"] == 1


def test_2_start_after_end_is_an_error(data):
    with pytest.raises(ValueError):
        product_funnel(data.events, start="2026-11-10", end="2026-11-09")


# 3. Week-over-week change ------------------------------------------------

def test_3_rising_and_falling(funnel):
    # Default as_of: midnight after the last event (Nov 15), so the weeks are
    # Nov 9-15 against Nov 2-8.
    assert funnel.loc[4, ["views_this_week", "views_last_week"]].tolist() == [12, 2]
    assert funnel.loc[4, "views_change"] == pytest.approx(5.0)
    assert funnel.loc[4, "trend"] == "rising"
    assert funnel.loc[5, "views_change"] == pytest.approx(-0.9)
    assert funnel.loc[5, "trend"] == "falling"


def test_3_small_numbers_are_steady(funnel):
    # Item 1 went from 2 views to 2 views; item 2 from 1 to 1: too few to call.
    assert funnel.loc[1, "trend"] == "steady"
    assert funnel.loc[2, "trend"] == "steady"
    assert funnel.loc[3, "trend"] == "steady"


def test_3_trend_week_follows_the_range_end(data):
    funnel = product_funnel(data.events, end="2026-11-09").set_index("itemid")
    # Weeks are now Oct 26 - Nov 1 against Nov 2-8: item 5's 10 views are new.
    assert funnel.loc[5, ["views_this_week", "views_last_week"]].tolist() == [10, 0]
    assert funnel.loc[5, "trend"] == "rising"


# 4. Top and bottom N, and the API ---------------------------------------

def test_4_rank_products(funnel):
    table = funnel.reset_index()
    assert list(rank_products(table, by="views", n=2)["itemid"]) == [4, 5]
    assert list(rank_products(table, by="views", order="bottom", n=2)["itemid"]) == [3, 2]
    # A missing rate sorts last either way.
    assert list(rank_products(table, by="view_to_cart", order="bottom", n=5)["itemid"])[-1] == 3
    with pytest.raises(ValueError):
        rank_products(table, by="price")


def test_4_api_one_product(client):
    body = client.get("/analytics/mock/products/1/funnel").json()
    assert (body["views"], body["addtocarts"], body["purchases"]) == (4, 2, 1)
    assert body["view_to_cart"] == 0.5 and body["trend"] == "steady"

    body = client.get("/analytics/mock/products/3/funnel").json()
    assert body["view_to_cart"] is None


def test_4_api_top_and_bottom(client):
    body = client.get("/analytics/mock/products/funnel", params={"by": "views", "n": 2}).json()
    assert [p["itemid"] for p in body["products"]] == [4, 5]
    body = client.get("/analytics/mock/products/funnel",
                      params={"by": "purchases", "order": "bottom", "n": 1}).json()
    assert [p["itemid"] for p in body["products"]] == [2]


def test_4_api_date_range(client):
    body = client.get("/analytics/mock/products/1/funnel",
                      params={"start": "2026-11-09", "end": "2026-11-16"}).json()
    assert (body["views"], body["addtocarts"], body["purchases"]) == (2, 1, 0)


def test_4_api_errors(client):
    assert client.get("/analytics/mock/products/999/funnel").status_code == 404
    assert client.get("/analytics/mock/products/funnel", params={"by": "price"}).status_code == 422
    assert client.get("/analytics/mock/products/funnel",
                      params={"start": "2026-11-10", "end": "2026-11-09"}).status_code == 400


def test_4_api_unknown_store():
    client = TestClient(api_main.app)
    assert client.get("/analytics/nope/products/funnel").status_code == 404


# 5. Counts match the raw events -----------------------------------------

def test_5_counts_match_raw_events_on_fixture(data):
    table = counts(data.events)
    for (itemid, kind), expected in pd.DataFrame(ROWS, columns=EVENT_COLUMNS).groupby(
            ["itemid", "event"]).size().items():
        column = {"view": "views", "addtocart": "addtocarts", "transaction": "purchases"}[kind]
        assert table.loc[itemid, column] == expected


def test_5_counts_match_raw_events_on_mock_store():
    mock = load_store("mock")
    funnel = product_funnel(mock.events, itemids=mock.products["itemid"])
    totals = mock.events["event"].value_counts()
    assert funnel["views"].sum() == totals["view"]
    assert funnel["addtocarts"].sum() == totals["addtocart"]
    assert funnel["purchases"].sum() == totals["transaction"]
    assert len(funnel) == len(mock.products)


def test_5_records_are_json_ready(funnel):
    record = funnel_records(funnel.reset_index())[2]
    assert record["itemid"] == 3 and record["view_to_cart"] is None
    assert all(type(v) in (int, float, str, type(None)) for v in record.values())
