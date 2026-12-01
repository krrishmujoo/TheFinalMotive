"""S2-04 Track-what-shoppers-do: POST /events."""

import json
import shutil

import pandas as pd
import pytest
from fastapi.testclient import TestClient

import api.analytics as analytics
import api.events as events_api
import api.main as api_main
from src.analytics.funnel import product_funnel
from src.event_store import EventStore, received_events_path, with_received
from src.snippet_contract import EVENT_COLUMNS
from src.store_data import STORE_DIRS, load_store, read_events

MOCK_DIR = STORE_DIRS["mock"]
T0 = 1_788_307_200_000  # 2026-09-02
ITEM = int(pd.read_csv(MOCK_DIR / "products.csv")["itemid"].iloc[0])
VISITOR = 939872


def view(itemid=ITEM, visitorid=VISITOR, timestamp=T0, **extra):
    return {"timestamp": timestamp, "visitorid": visitorid, "event": "view",
            "itemid": itemid, **extra}


@pytest.fixture
def empty_store(tmp_path, monkeypatch):
    """A store with the mock catalog and no events, ratings or reviews yet."""
    directory = tmp_path / "shop"
    directory.mkdir()
    shutil.copy(MOCK_DIR / "products.csv", directory / "products.csv")
    pd.DataFrame(columns=list(EVENT_COLUMNS)).to_csv(directory / "events.csv", index=False)
    pd.DataFrame(columns=["timestamp", "visitorid", "itemid", "stars"]).to_csv(
        directory / "ratings.csv", index=False)
    pd.DataFrame(columns=["review_id", "timestamp", "visitorid", "itemid", "stars", "text"]).to_csv(
        directory / "reviews.csv", index=False)

    monkeypatch.setitem(STORE_DIRS, "shop", directory)
    monkeypatch.setenv("MOTIVE_EVENTS_DIR", str(tmp_path / "received"))
    analytics.base_store_data.cache_clear()
    events_api.reset_event_stores()
    yield "shop"
    analytics.base_store_data.cache_clear()
    events_api.reset_event_stores()


@pytest.fixture
def client(empty_store):
    return TestClient(api_main.app)


def post(client, body, store="shop"):
    return client.post("/events", params={"store": store}, json=body)


# 1. POST /events stores events per store --------------------------------

def test_1_accepts_and_stores_one_event(client, empty_store):
    response = post(client, view())
    assert response.status_code == 200
    assert response.json() == {"store": "shop", "received": 1, "accepted": 1,
                               "duplicates": 0, "rejected": []}
    stored = read_events(received_events_path(empty_store))
    assert len(stored) == 1
    row = stored.iloc[0]
    assert (row["timestamp"], row["visitorid"], row["event"], row["itemid"]) == (
        T0, VISITOR, "view", ITEM)
    assert pd.isna(row["transactionid"])


def test_1_accepts_a_batch_of_every_event_type(client, empty_store):
    batch = [
        view(),
        {**view(timestamp=T0 + 1), "event": "addtocart"},
        {**view(timestamp=T0 + 2), "event": "transaction", "transactionid": 77},
    ]
    assert post(client, batch).json()["accepted"] == 3
    stored = read_events(received_events_path(empty_store))
    assert list(stored["event"]) == ["view", "addtocart", "transaction"]
    assert stored["transactionid"].tolist() == [pd.NA, pd.NA, 77]


def test_1_events_are_kept_per_store(client, empty_store, tmp_path):
    post(client, view())
    assert received_events_path("shop").exists()
    assert not received_events_path("mock").exists()


def test_1_unknown_store_and_oversized_batch(client):
    assert post(client, view(), store="nope").status_code == 404
    too_many = [view(timestamp=T0 + i) for i in range(events_api.MAX_BATCH + 1)]
    assert post(client, too_many).status_code == 413


def test_1_received_events_show_in_analytics(client):
    post(client, [view(), view(visitorid=VISITOR + 1)])
    body = client.get(f"/analytics/shop/products/{ITEM}/funnel").json()
    assert body["views"] == 2


# 2. Duplicates dropped; unknown products rejected -----------------------

def test_2_duplicates_are_dropped(client, empty_store):
    first = post(client, [view(), view()]).json()
    assert (first["accepted"], first["duplicates"]) == (1, 1)
    again = post(client, view()).json()
    assert (again["accepted"], again["duplicates"]) == (0, 1)
    assert len(read_events(received_events_path(empty_store))) == 1


def test_2_duplicates_are_dropped_after_a_restart(client, empty_store):
    post(client, view())
    events_api.reset_event_stores()  # as if the server restarted
    assert post(client, view()).json()["duplicates"] == 1


def test_2_events_already_in_the_store_data_are_duplicates():
    mock = load_store("mock")
    first = mock.events.iloc[0].to_dict()
    store = EventStore("mock", catalog=mock.products["itemid"], existing=mock.events,
                       root=None)
    payload = {k: int(v) if k != "event" else v for k, v in first.items()
               if not (k == "transactionid" and pd.isna(v))}
    result = store.add([payload])
    assert (result.accepted, result.duplicates) == (0, 1)


def test_2_unknown_products_are_rejected(client):
    body = post(client, [view(itemid=1), view()]).json()
    assert body["accepted"] == 1
    assert body["rejected"] == [{"index": 0, "reason": "unknown product 1"}]


# 3. Only the standard event format --------------------------------------

@pytest.mark.parametrize("event", [
    {"visitorid": VISITOR, "event": "view", "itemid": ITEM},           # missing timestamp
    view(store="mock"),                                                 # extra field
    view(timestamp=T0 // 1000),                                         # seconds
    {**view(), "event": "click"},                                       # unknown type
    view(visitorid="939872"),                                           # ID as a string
    view(itemid=1.5),                                                   # non-integer ID
    view(transactionid=5),                                              # transactionid on a view
    "view",                                                             # not an object
])
def test_3_non_standard_events_are_rejected(client, empty_store, event):
    body = post(client, [event]).json()
    assert body["accepted"] == 0
    assert len(body["rejected"]) == 1 and body["rejected"][0]["index"] == 0
    assert not received_events_path(empty_store).exists()


def test_3_bad_events_do_not_block_good_ones(client):
    body = post(client, [view(timestamp=5), view()]).json()
    assert (body["accepted"], [r["index"] for r in body["rejected"]]) == (1, [0])


# 4. Received events and mock data read the same -------------------------

def test_4_received_events_read_the_same_as_the_mock_data(client, empty_store):
    # What a store's site sends: integers, and no transactionid on views or carts.
    raw = pd.read_csv(MOCK_DIR / "events.csv", dtype={"transactionid": "Int64"})
    payloads = [
        {k: v for k, v in row.items() if not (k == "transactionid" and pd.isna(v))}
        for row in json.loads(raw.to_json(orient="records"))
    ]
    for start in range(0, len(payloads), events_api.MAX_BATCH):
        body = post(client, payloads[start:start + events_api.MAX_BATCH]).json()
        assert body["rejected"] == [] and body["duplicates"] == 0

    mock_events = read_events(MOCK_DIR / "events.csv")
    received = read_events(received_events_path(empty_store))

    # Pipeline: the artifact build reads events through read_events().
    pd.testing.assert_frame_equal(received, mock_events)

    # Analytics: the same funnel numbers.
    mock = load_store("mock")
    shop = with_received(load_store(empty_store), received)
    pd.testing.assert_frame_equal(
        product_funnel(shop.events, itemids=shop.products["itemid"]),
        product_funnel(mock.events, itemids=mock.products["itemid"]),
    )

    # And through the API.
    by_api = client.get("/analytics/shop/products/funnel", params={"by": "views", "n": 5}).json()
    expected = product_funnel(mock.events, itemids=mock.products["itemid"])
    top = expected.sort_values(["views", "itemid"], ascending=[False, True]).head(5)
    assert [p["itemid"] for p in by_api["products"]] == top["itemid"].tolist()
