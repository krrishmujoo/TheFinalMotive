"""Task tests for S2-03: views, add-to-carts, purchases and conversion rates per product."""

import csv
import math
from collections import Counter
from pathlib import Path

import pandas as pd
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

import api.funnel as funnel_api
from src.funnel import FUNNEL_COLUMNS, product_funnel


FIXTURE = Path(__file__).parent / "fixtures" / "funnel_events.csv"

SEP_02 = "2015-09-02"
SEP_03 = "2015-09-03"
SEP_02_MS = 1441152000000
SEP_03_MS = 1441238400000


@pytest.fixture
def events():
    return pd.read_csv(FIXTURE)


def _raw_counts():
    """Count the fixture rows directly, without pandas."""
    counts = Counter()
    with FIXTURE.open(newline="") as handle:
        for row in csv.DictReader(handle):
            counts[(int(row["itemid"]), row["event"])] += 1
    return counts


def _row(funnel, itemid):
    rows = funnel[funnel["itemid"] == itemid]
    assert len(rows) == 1
    return rows.iloc[0]


@pytest.fixture
def client(events):
    app = FastAPI()
    app.include_router(funnel_api.router)
    app.dependency_overrides[funnel_api.get_events] = lambda: events
    return TestClient(app, headers={"X-Motive-Key": "mock"})


# Criterion 1
def test_S2_03_counts_match_raw_fixture_rows(events):
    funnel = product_funnel(events)
    raw = _raw_counts()

    assert list(funnel.columns) == FUNNEL_COLUMNS
    assert funnel["itemid"].tolist() == sorted({item for item, _ in raw})

    for itemid in funnel["itemid"]:
        row = _row(funnel, itemid)
        assert row["views"] == raw[(itemid, "view")]
        assert row["addtocarts"] == raw[(itemid, "addtocart")]
        assert row["purchases"] == raw[(itemid, "transaction")]


def test_S2_03_known_counts_on_fixture(events):
    funnel = product_funnel(events).set_index("itemid")

    assert funnel.loc[100, ["views", "addtocarts", "purchases"]].tolist() == [4, 2, 1]
    assert funnel.loc[200, ["views", "addtocarts", "purchases"]].tolist() == [2, 0, 0]
    assert funnel.loc[300, ["views", "addtocarts", "purchases"]].tolist() == [0, 1, 1]
    assert funnel.loc[400, ["views", "addtocarts", "purchases"]].tolist() == [3, 1, 0]


# Criterion 2
def test_S2_03_rates_are_ratios_and_nan_without_denominator(events):
    funnel = product_funnel(events).set_index("itemid")

    assert funnel.loc[100, "view_to_cart_rate"] == pytest.approx(0.5)
    assert funnel.loc[100, "cart_to_purchase_rate"] == pytest.approx(0.5)
    assert funnel.loc[400, "view_to_cart_rate"] == pytest.approx(1 / 3)
    assert funnel.loc[400, "cart_to_purchase_rate"] == 0.0

    # Item 200 has views but no carts: view-to-cart is 0, cart-to-purchase is undefined.
    assert funnel.loc[200, "view_to_cart_rate"] == 0.0
    assert math.isnan(funnel.loc[200, "cart_to_purchase_rate"])

    # Item 300 has a cart but no views: view-to-cart is undefined.
    assert math.isnan(funnel.loc[300, "view_to_cart_rate"])
    assert funnel.loc[300, "cart_to_purchase_rate"] == 1.0


# Criterion 3
def test_S2_03_start_inclusive_end_exclusive(events):
    funnel = product_funnel(events, start=SEP_02, end=SEP_03).set_index("itemid")

    # The view at exactly 09-02 00:00 is counted for item 100.
    assert funnel.loc[100, ["views", "addtocarts", "purchases"]].tolist() == [1, 1, 1]
    assert funnel.loc[400, ["views", "addtocarts", "purchases"]].tolist() == [1, 1, 0]

    # Item 200's view at exactly 09-03 00:00 is not counted, so it has no row.
    assert 200 not in funnel.index
    assert 300 not in funnel.index


def test_S2_03_bounds_accept_milliseconds_and_dates_alike(events):
    by_ms = product_funnel(events, start=SEP_02_MS, end=SEP_03_MS)
    by_date = product_funnel(events, start=SEP_02, end=SEP_03)

    pd.testing.assert_frame_equal(by_ms, by_date)


# Criterion 4
@pytest.mark.parametrize("start,end", [(SEP_03, SEP_02), (SEP_02, SEP_02)])
def test_S2_03_start_not_before_end_raises(events, start, end):
    with pytest.raises(ValueError):
        product_funnel(events, start=start, end=end)


def test_S2_03_api_start_not_before_end_returns_400(client):
    response = client.get(
        "/analytics/products/funnel", params={"start": SEP_03, "end": SEP_02}
    )
    assert response.status_code == 400

    response = client.get(
        "/analytics/products/100/funnel", params={"start": SEP_03, "end": SEP_02}
    )
    assert response.status_code == 400


# Criterion 5
def test_S2_03_requested_item_without_events_gets_zero_row(events):
    funnel = product_funnel(events, itemids=[999, 100])

    assert funnel["itemid"].tolist() == [100, 999]
    row = _row(funnel, 999)
    assert [row["views"], row["addtocarts"], row["purchases"]] == [0, 0, 0]
    assert math.isnan(row["view_to_cart_rate"])
    assert math.isnan(row["cart_to_purchase_rate"])


# Criterion 6
def test_S2_03_other_event_types_are_ignored(events):
    noisy = pd.concat(
        [
            events,
            pd.DataFrame(
                {
                    "timestamp": [1441065600000, 1441065600000],
                    "visitorid": [9, 9],
                    "event": ["click", "removefromcart"],
                    "itemid": [100, 500],
                    "transactionid": [None, None],
                }
            ),
        ],
        ignore_index=True,
    )

    pd.testing.assert_frame_equal(product_funnel(noisy), product_funnel(events))


@pytest.mark.parametrize("column", ["timestamp", "event", "itemid"])
def test_S2_03_missing_column_raises(events, column):
    with pytest.raises(ValueError):
        product_funnel(events.drop(columns=[column]))


def test_S2_03_input_not_modified_and_empty_range_is_empty(events):
    before = events.copy()

    empty = product_funnel(events, start="2016-01-01", end="2016-02-01")

    pd.testing.assert_frame_equal(events, before)
    assert empty.empty
    assert list(empty.columns) == FUNNEL_COLUMNS


# Criterion 7
def test_S2_03_api_single_product(client):
    response = client.get("/analytics/products/100/funnel")

    assert response.status_code == 200
    assert response.json() == {
        "itemid": 100,
        "views": 4,
        "addtocarts": 2,
        "purchases": 1,
        "view_to_cart_rate": 0.5,
        "cart_to_purchase_rate": 0.5,
    }


def test_S2_03_api_single_product_null_rate_and_date_range(client):
    body = client.get("/analytics/products/200/funnel").json()
    assert body["view_to_cart_rate"] == 0.0
    assert body["cart_to_purchase_rate"] is None

    ranged = client.get(
        "/analytics/products/100/funnel", params={"start": SEP_02, "end": SEP_03}
    ).json()
    assert [ranged["views"], ranged["addtocarts"], ranged["purchases"]] == [1, 1, 1]


def test_S2_03_api_single_product_without_events_returns_zeros(client):
    # A product in the store's catalog that has no events in the fixture.
    itemid = min(funnel_api.known_items())
    response = client.get(f"/analytics/products/{itemid}/funnel")

    assert response.status_code == 200
    assert response.json() == {
        "itemid": itemid,
        "views": 0,
        "addtocarts": 0,
        "purchases": 0,
        "view_to_cart_rate": None,
        "cart_to_purchase_rate": None,
    }


# Criterion 8
def test_S2_03_api_top_and_bottom_by_views(client):
    top = client.get("/analytics/products/funnel", params={"n": 3}).json()
    assert top["order"] == "top"
    assert top["sort_by"] == "views"
    assert [p["itemid"] for p in top["products"]] == [100, 400, 200]

    bottom = client.get(
        "/analytics/products/funnel", params={"order": "bottom", "n": 2}
    ).json()
    assert [p["itemid"] for p in bottom["products"]] == [300, 200]


def test_S2_03_api_rate_sort_leaves_out_nulls(client):
    body = client.get(
        "/analytics/products/funnel", params={"sort_by": "cart_to_purchase_rate"}
    ).json()

    # Item 200 has no add-to-carts, so its cart-to-purchase rate is null.
    assert [p["itemid"] for p in body["products"]] == [300, 100, 400]
    assert all(p["cart_to_purchase_rate"] is not None for p in body["products"])


def test_S2_03_api_ties_broken_by_itemid():
    tied = pd.DataFrame(
        {
            "timestamp": [1441065600000] * 4,
            "visitorid": [1, 2, 3, 4],
            "event": ["view"] * 4,
            "itemid": [30, 10, 20, 40],
        }
    )
    app = FastAPI()
    app.include_router(funnel_api.router)
    app.dependency_overrides[funnel_api.get_events] = lambda: tied
    tie_client = TestClient(app, headers={"X-Motive-Key": "mock"})

    top = tie_client.get("/analytics/products/funnel").json()
    bottom = tie_client.get(
        "/analytics/products/funnel", params={"order": "bottom"}
    ).json()

    assert [p["itemid"] for p in top["products"]] == [10, 20, 30, 40]
    assert [p["itemid"] for p in bottom["products"]] == [10, 20, 30, 40]


# Criterion 9
@pytest.mark.parametrize(
    "params",
    [
        {"order": "middle"},
        {"sort_by": "price"},
        {"n": 0},
        {"n": 101},
        {"start": "not-a-date"},
    ],
)
def test_S2_03_api_invalid_query_returns_422(client, params):
    response = client.get("/analytics/products/funnel", params=params)
    assert response.status_code == 422


# Criterion 10
def _app_with_real_events_dependency():
    app = FastAPI()
    app.include_router(funnel_api.router)
    return TestClient(app, headers={"X-Motive-Key": "mock"})


def test_S2_03_api_returns_503_without_events_file(monkeypatch, tmp_path):
    monkeypatch.setenv(funnel_api.EVENTS_PATH_ENV, str(tmp_path / "missing.csv"))
    client = _app_with_real_events_dependency()

    for path in ["/analytics/products/funnel", "/analytics/products/100/funnel"]:
        response = client.get(path)
        assert response.status_code == 503
        assert response.json() == {"detail": "No event data loaded."}


def test_S2_03_api_reads_events_path_from_env(monkeypatch):
    monkeypatch.setenv(funnel_api.EVENTS_PATH_ENV, str(FIXTURE))
    client = _app_with_real_events_dependency()

    response = client.get("/analytics/products/100/funnel")

    assert response.status_code == 200
    assert response.json()["views"] == 4


# Criterion 11
def test_S2_03_main_app_routes_analytics_to_funnel(monkeypatch):
    import api.main as api_main

    monkeypatch.setenv(funnel_api.EVENTS_PATH_ENV, str(FIXTURE))
    client = TestClient(api_main.app, headers={"X-Motive-Key": "mock"})

    response = client.get("/analytics/products/funnel")
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("application/json")
    assert response.json()["products"][0]["itemid"] == 100

    # Unknown analytics paths get a JSON 404, never the frontend page.
    missing = client.get("/analytics/nothing-here")
    assert missing.status_code == 404
    assert missing.headers["content-type"].startswith("application/json")


# Criterion 12
MOCK_EVENTS = Path(__file__).resolve().parents[1] / "data" / "mock" / "events.csv"


def test_S2_03_default_events_are_the_mock_store(monkeypatch):
    monkeypatch.delenv(funnel_api.EVENTS_PATH_ENV, raising=False)

    assert funnel_api.DEFAULT_EVENTS_PATH.resolve() == MOCK_EVENTS
    events = funnel_api.get_events("mock")
    assert len(events) > 0


def test_S2_03_api_counts_match_raw_mock_csv(monkeypatch):
    monkeypatch.delenv(funnel_api.EVENTS_PATH_ENV, raising=False)
    client = _app_with_real_events_dependency()

    raw = Counter()
    with MOCK_EVENTS.open(newline="") as handle:
        for row in csv.DictReader(handle):
            raw[(int(row["itemid"]), row["event"])] += 1

    items = {item for item, _ in raw}
    most_views = max(raw[(i, "view")] for i in items)
    itemid = min(i for i in items if raw[(i, "view")] == most_views)
    body = client.get(f"/analytics/products/{itemid}/funnel").json()

    assert body["views"] == raw[(itemid, "view")]
    assert body["addtocarts"] == raw[(itemid, "addtocart")]
    assert body["purchases"] == raw[(itemid, "transaction")]

    top = client.get("/analytics/products/funnel", params={"n": 1}).json()
    assert top["products"][0]["itemid"] == itemid


def test_S2_03_file_with_exact_duplicate_row_returns_503(monkeypatch, tmp_path):
    lines = FIXTURE.read_text().splitlines()
    duplicated = tmp_path / "events.csv"
    duplicated.write_text("\n".join(lines + [lines[1]]) + "\n")
    monkeypatch.setenv(funnel_api.EVENTS_PATH_ENV, str(duplicated))
    client = _app_with_real_events_dependency()

    response = client.get("/analytics/products/100/funnel")
    assert response.status_code == 503
    assert response.json() == {
        "detail": "Event data is not in the standard event format."
    }


def test_S2_03_non_standard_events_file_returns_503(monkeypatch, tmp_path):
    bad = tmp_path / "events.csv"
    bad.write_text(
        "timestamp,visitorid,event,itemid,transactionid\n"
        "1441065600,1,view,100,\n"
    )
    monkeypatch.setenv(funnel_api.EVENTS_PATH_ENV, str(bad))
    client = _app_with_real_events_dependency()

    for path in ["/analytics/products/funnel", "/analytics/products/100/funnel"]:
        response = client.get(path)
        assert response.status_code == 503
        assert response.json() == {
            "detail": "Event data is not in the standard event format."
        }


def test_S2_03_unknown_product_is_404_not_zeros(monkeypatch):
    from api.main import app as main_app

    monkeypatch.delenv(funnel_api.EVENTS_PATH_ENV, raising=False)
    client = TestClient(main_app, headers={"X-Motive-Key": "mock"})
    assert client.get("/analytics/products/999999999/funnel").status_code == 404

    catalog_item = next(iter(funnel_api.known_items()))
    response = client.get(f"/analytics/products/{catalog_item}/funnel")
    assert response.status_code == 200
    assert response.json()["itemid"] == catalog_item
