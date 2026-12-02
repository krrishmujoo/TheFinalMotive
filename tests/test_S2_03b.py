"""Task tests for S2-03b: flag products that are rising or falling week over week."""

import math

import pandas as pd
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

import api.funnel as funnel_api
from src.funnel import TREND_COLUMNS, default_as_of, weekly_change


DAY = 24 * 60 * 60 * 1000
AS_OF = 1442275200000  # 2015-09-15 00:00 UTC
CURRENT = AS_OF - 7 * DAY  # 2015-09-08, start of the current week
PREVIOUS = AS_OF - 14 * DAY  # 2015-09-01, start of the previous week

# itemid: (views in the previous week, views in the current week)
VIEW_PLAN = {
    1: (10, 15),  # +50%  rising
    2: (10, 5),  # -50%  falling
    3: (10, 11),  # +10%  steady
    4: (0, 6),  # new
    5: (0, 2),  # too few to be new -> steady
    6: (2, 4),  # +100% but too few events -> steady
    7: (8, 0),  # -100% falling
    9: (10, 12),  # exactly +20% -> rising
}


def _events():
    rows = []
    for itemid, (before, now) in VIEW_PLAN.items():
        for k in range(before):
            rows.append((PREVIOUS + DAY + k * 1000, k, "view", itemid))
        for k in range(now):
            rows.append((CURRENT + DAY + k * 1000, k, "view", itemid))
    # Item 8 only has events before the previous week.
    rows.append((PREVIOUS - DAY, 1, "view", 8))
    # Item 1: 2 purchases last week, 6 this week; 3 carts this week only.
    for k in range(2):
        rows.append((PREVIOUS + 2 * DAY + k, 50 + k, "transaction", 1))
    for k in range(6):
        rows.append((CURRENT + 2 * DAY + k, 60 + k, "transaction", 1))
    for k in range(3):
        rows.append((CURRENT + 3 * DAY + k, 70 + k, "addtocart", 1))
    return pd.DataFrame(rows, columns=["timestamp", "visitorid", "event", "itemid"])


def _by_item(trends):
    return trends.set_index("itemid")


@pytest.fixture
def client():
    events = _events()
    app = FastAPI()
    app.include_router(funnel_api.router)
    app.dependency_overrides[funnel_api.get_events] = lambda: events
    return TestClient(app, headers={"X-Motive-Key": "mock"})


# Criterion 1
def test_S2_03b_counts_each_week():
    trends = _by_item(weekly_change(_events(), as_of=AS_OF))

    assert list(weekly_change(_events(), as_of=AS_OF).columns) == TREND_COLUMNS
    for itemid, (before, now) in VIEW_PLAN.items():
        assert trends.loc[itemid, "previous"] == before
        assert trends.loc[itemid, "current"] == now
        assert trends.loc[itemid, "change"] == now - before
    assert 8 not in trends.index


def test_S2_03b_week_boundaries():
    events = pd.DataFrame(
        {
            "timestamp": [CURRENT, AS_OF, PREVIOUS, CURRENT - 1],
            "visitorid": [1, 2, 3, 4],
            "event": ["view"] * 4,
            "itemid": [10, 10, 10, 10],
        }
    )

    row = _by_item(weekly_change(events, as_of=AS_OF)).loc[10]

    # CURRENT is in the current week, AS_OF is in neither,
    # PREVIOUS and CURRENT - 1 are in the previous week.
    assert row["current"] == 1
    assert row["previous"] == 2


# Criterion 2
def test_S2_03b_rising_falling_steady():
    trends = _by_item(weekly_change(_events(), as_of=AS_OF))

    assert trends.loc[1, "trend"] == "rising"
    assert trends.loc[1, "pct_change"] == pytest.approx(0.5)
    assert trends.loc[9, "trend"] == "rising"  # exactly at the threshold
    assert trends.loc[2, "trend"] == "falling"
    assert trends.loc[7, "trend"] == "falling"
    assert trends.loc[7, "pct_change"] == pytest.approx(-1.0)
    assert trends.loc[3, "trend"] == "steady"


# Criterion 3
def test_S2_03b_new_products():
    trends = _by_item(weekly_change(_events(), as_of=AS_OF))

    assert trends.loc[4, "trend"] == "new"
    assert math.isnan(trends.loc[4, "pct_change"])
    assert trends.loc[5, "trend"] == "steady"
    assert math.isnan(trends.loc[5, "pct_change"])


# Criterion 4
def test_S2_03b_too_few_events_is_steady():
    trends = _by_item(weekly_change(_events(), as_of=AS_OF))

    assert trends.loc[6, "pct_change"] == pytest.approx(1.0)
    assert trends.loc[6, "trend"] == "steady"

    lenient = _by_item(weekly_change(_events(), as_of=AS_OF, min_events=1))
    assert lenient.loc[6, "trend"] == "rising"


# Criterion 5
def test_S2_03b_other_metrics_count_only_their_events():
    purchases = _by_item(weekly_change(_events(), as_of=AS_OF, metric="purchases"))
    carts = _by_item(weekly_change(_events(), as_of=AS_OF, metric="addtocarts"))

    assert purchases.loc[1, ["previous", "current"]].tolist() == [2, 6]
    assert purchases.loc[1, "trend"] == "rising"
    assert purchases.loc[2, ["previous", "current"]].tolist() == [0, 0]

    assert carts.loc[1, ["previous", "current"]].tolist() == [0, 3]
    assert carts.loc[1, "trend"] == "steady"  # 3 carts < min_events of 5


# Criterion 6
def test_S2_03b_default_week_end_is_midnight_after_latest_event():
    events = _events()
    latest = int(events["timestamp"].max())

    assert default_as_of(events) == (latest // DAY + 1) * DAY
    assert default_as_of(events.iloc[0:0]) is None

    pd.testing.assert_frame_equal(
        weekly_change(events),
        weekly_change(events, as_of=default_as_of(events)),
    )


# Criterion 7
@pytest.mark.parametrize(
    "kwargs",
    [{"metric": "conversion"}, {"min_events": 0}, {"threshold": 0}, {"threshold": -0.1}],
)
def test_S2_03b_invalid_arguments_raise(kwargs):
    with pytest.raises(ValueError):
        weekly_change(_events(), as_of=AS_OF, **kwargs)


def test_S2_03b_empty_events_and_input_unchanged():
    events = _events()
    before = events.copy()

    weekly_change(events, as_of=AS_OF)
    empty = weekly_change(events.iloc[0:0])

    pd.testing.assert_frame_equal(events, before)
    assert empty.empty
    assert list(empty.columns) == TREND_COLUMNS


# Criterion 8
def test_S2_03b_api_rising(client):
    body = client.get(
        "/analytics/products/trends", params={"as_of": "2015-09-15"}
    ).json()

    assert body["as_of"] == "2015-09-15T00:00:00Z"
    assert body["metric"] == "views"
    assert body["direction"] == "rising"
    # Changes: item 4 +6 (new), item 1 +5, item 9 +2.
    assert [p["itemid"] for p in body["products"]] == [4, 1, 9]
    assert body["products"][0]["pct_change"] is None
    assert body["products"][1] == {
        "itemid": 1,
        "current": 15,
        "previous": 10,
        "change": 5,
        "pct_change": 0.5,
        "trend": "rising",
    }


def test_S2_03b_api_falling_and_limit(client):
    body = client.get(
        "/analytics/products/trends",
        params={"as_of": "2015-09-15", "direction": "falling"},
    ).json()
    # Changes: item 7 -8, item 2 -5.
    assert [p["itemid"] for p in body["products"]] == [7, 2]

    limited = client.get(
        "/analytics/products/trends",
        params={"as_of": "2015-09-15", "direction": "falling", "n": 1},
    ).json()
    assert [p["itemid"] for p in limited["products"]] == [7]


def test_S2_03b_api_default_as_of_and_ties():
    tied = pd.DataFrame(
        {
            "timestamp": [CURRENT + DAY] * 12,
            "visitorid": list(range(12)),
            "event": ["view"] * 12,
            "itemid": [30] * 6 + [20] * 6,
        }
    )
    app = FastAPI()
    app.include_router(funnel_api.router)
    app.dependency_overrides[funnel_api.get_events] = lambda: tied
    body = TestClient(app, headers={"X-Motive-Key": "mock"}).get("/analytics/products/trends").json()

    assert body["as_of"] == "2015-09-10T00:00:00Z"
    assert [p["itemid"] for p in body["products"]] == [20, 30]


def test_S2_03b_api_no_events():
    app = FastAPI()
    app.include_router(funnel_api.router)
    app.dependency_overrides[funnel_api.get_events] = lambda: _events().iloc[0:0]
    body = TestClient(app, headers={"X-Motive-Key": "mock"}).get("/analytics/products/trends").json()

    assert body["as_of"] is None
    assert body["products"] == []


# Criterion 9
@pytest.mark.parametrize(
    "params",
    [
        {"direction": "sideways"},
        {"metric": "conversion"},
        {"n": 0},
        {"n": 101},
        {"min_events": 0},
        {"threshold": 0},
        {"as_of": "not-a-date"},
    ],
)
def test_S2_03b_api_invalid_query_returns_422(client, params):
    response = client.get("/analytics/products/trends", params=params)
    assert response.status_code == 422


# Criterion 10
def test_S2_03b_funnel_endpoints_unchanged(client):
    single = client.get("/analytics/products/1/funnel")
    top = client.get("/analytics/products/funnel", params={"n": 1})

    assert single.status_code == 200
    assert single.json()["views"] == 25
    assert single.json()["purchases"] == 8
    assert top.json()["products"][0]["itemid"] == 1
