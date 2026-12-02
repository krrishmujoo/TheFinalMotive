"""S2 Track-what-shoppers-do: POST /events."""

import pandas as pd
import pytest
from fastapi.testclient import TestClient

import api.events as api_events
from api.main import app
from src.events import EventStore
from src.store_data import STORE_DIRS, read_events

MOCK_DIR = STORE_DIRS["mock"]
ITEM = int(pd.read_csv(MOCK_DIR / "products.csv")["itemid"].iloc[0])
UNKNOWN_ITEM = 999_999_999


def view(**changes):
    event = {"timestamp": 1_442_004_589_439, "visitorid": 257_597, "event": "view", "itemid": ITEM}
    event.update(changes)
    return event


@pytest.fixture
def store(tmp_path):
    return EventStore(received_root=tmp_path)


@pytest.fixture
def client(store, monkeypatch):
    monkeypatch.setattr(api_events, "event_store", store)
    return TestClient(app, headers={"X-Motive-Key": "mock"})


# 1. POST /events stores views, add-to-carts and purchases per store -----

def test_1_single_event_is_stored(client, store):
    response = client.post("/events", json=view())
    assert response.status_code == 200
    assert response.json() == {"store": "mock", "accepted": 1, "duplicates": 0}
    assert store.read("mock").to_dict("records")[0]["itemid"] == ITEM


def test_1_all_three_event_types_are_stored(client, store):
    batch = [
        view(),
        view(event="addtocart", timestamp=1_442_004_600_000),
        view(event="transaction", timestamp=1_442_004_700_000, transactionid=7),
    ]
    assert client.post("/events", json=batch).json()["accepted"] == 3
    events = store.read("mock")
    assert list(events["event"]) == ["view", "addtocart", "transaction"]
    assert events["transactionid"].iloc[2] == 7
    assert pd.isna(events["transactionid"].iloc[0])


def test_1_store_comes_from_the_key(client):
    assert client.post("/events", json=view()).status_code == 200
    assert client.post("/events", json=view(), headers={"X-Motive-Key": "nope"}).status_code == 401
    assert client.post("/events", json=view(), headers={"X-Motive-Key": ""}).status_code == 401


def test_1_stores_are_kept_apart(tmp_path):
    store = EventStore(store_dirs={"a": MOCK_DIR, "b": MOCK_DIR}, received_root=tmp_path)
    store.add("a", [view()])
    assert len(store.read("a")) == 1
    assert len(store.read("b")) == 0


def test_1_events_persist_across_restarts(tmp_path):
    EventStore(received_root=tmp_path).add("mock", [view()])
    assert len(EventStore(received_root=tmp_path).read("mock")) == 1


def test_1_get_events_is_not_the_html_page(client):
    assert client.get("/events").status_code in (404, 405)


# 2. Duplicates dropped, unknown products rejected ---------------------

def test_2_repeat_of_a_stored_event_is_dropped(client, store):
    client.post("/events", json=view())
    response = client.post("/events", json=view())
    assert response.json() == {"store": "mock", "accepted": 0, "duplicates": 1}
    assert len(store.read("mock")) == 1


def test_2_repeat_within_one_request_is_dropped(client, store):
    assert client.post("/events", json=[view(), view()]).json()["duplicates"] == 1
    assert len(store.read("mock")) == 1


def test_2_duplicates_survive_a_restart(tmp_path):
    EventStore(received_root=tmp_path).add("mock", [view(event="transaction", transactionid=3)])
    result = EventStore(received_root=tmp_path).add("mock", [view(event="transaction", transactionid=3)])
    assert (result.accepted, result.duplicates) == (0, 1)


def test_2_unknown_product_is_rejected(client, store):
    response = client.post("/events", json=view(itemid=UNKNOWN_ITEM))
    assert response.status_code == 400
    assert "unknown product" in response.json()["detail"]["errors"][0]["reason"]
    assert len(store.read("mock")) == 0


# 3. Standard events: anything else is rejected ------------------------

@pytest.mark.parametrize("event", [
    {k: v for k, v in view().items() if k != "visitorid"},   # missing field
    view(extra="x"),                                         # extra field
    view(event="click"),                                     # other event name
    view(itemid="355908"),                                   # string ID
    view(timestamp=1_442_004_589),                           # seconds, not ms
    view(transactionid=5),                                   # transactionid on a view
    "view",                                                  # not an object
])
def test_3_non_standard_event_is_rejected(client, store, event):
    response = client.post("/events", json=event)
    assert response.status_code == 400
    assert len(store.read("mock")) == 0


def test_3_one_bad_event_rejects_the_whole_batch(client, store):
    response = client.post("/events", json=[view(), view(event="click")])
    assert response.status_code == 400
    assert response.json()["detail"]["errors"][0]["index"] == 1
    assert len(store.read("mock")) == 0


def test_3_empty_batch_is_rejected(client):
    assert client.post("/events", json=[]).status_code == 400


# 4. Received events and the mock data read the same -------------------

def test_4_mock_events_sent_through_post_read_the_same(client, store):
    mock = read_events(MOCK_DIR / "events.csv").head(500)
    payload = []
    for record in mock.astype(object).to_dict("records"):
        payload.append({k: v for k, v in record.items() if not pd.isna(v)})

    response = client.post("/events", json=payload)
    assert response.status_code == 200
    assert response.json()["accepted"] == len(mock)

    received = store.read("mock")
    pd.testing.assert_frame_equal(received, mock.reset_index(drop=True))


def _post_all(client, events: pd.DataFrame, batch: int = 5_000) -> None:
    records = events.astype(object).to_dict("records")
    for start in range(0, len(records), batch):
        payload = [{k: v for k, v in r.items() if not pd.isna(v)} for r in records[start:start + batch]]
        response = client.post("/events", json=payload)
        assert response.status_code == 200, response.text
        assert response.json()["duplicates"] == 0


def test_4_received_events_give_the_same_funnel_and_trends(client, store):
    from src.funnel import product_funnel, weekly_change

    mock = read_events(MOCK_DIR / "events.csv")
    _post_all(client, mock)
    received = store.read("mock")
    assert len(received) == len(mock)

    pd.testing.assert_frame_equal(product_funnel(received), product_funnel(mock))
    # A date range covering the middle third of the data.
    first, last = int(mock["timestamp"].min()), int(mock["timestamp"].max())
    start, end = first + (last - first) // 3, first + 2 * (last - first) // 3
    windowed = product_funnel(mock, start=start, end=end)
    assert 0 < windowed["views"].sum() < product_funnel(mock)["views"].sum()
    pd.testing.assert_frame_equal(product_funnel(received, start=start, end=end), windowed)
    for metric in ("views", "addtocarts", "purchases"):
        trends = weekly_change(mock, metric=metric)
        assert len(trends) > 0
        pd.testing.assert_frame_equal(weekly_change(received, metric=metric), trends)


def _funnel(client, itemid):
    response = client.get(f"/analytics/products/{itemid}/funnel")
    assert response.status_code == 200, response.text
    return response.json()


def test_4_events_received_through_post_reach_the_owner_numbers(client, monkeypatch):
    monkeypatch.delenv("MOTIVE_EVENTS_PATH", raising=False)
    before = _funnel(client, ITEM)

    last = int(read_events(MOCK_DIR / "events.csv")["timestamp"].max())
    new = [
        view(timestamp=last + 1_000),
        view(timestamp=last + 2_000, event="addtocart"),
        view(timestamp=last + 3_000, event="transaction", transactionid=99),
    ]
    assert client.post("/events", json=new).json()["accepted"] == 3

    after = _funnel(client, ITEM)
    assert after["views"] == before["views"] + 1
    assert after["addtocarts"] == before["addtocarts"] + 1
    assert after["purchases"] == before["purchases"] + 1


def test_4_received_copy_of_a_mock_event_counts_once(client, monkeypatch):
    monkeypatch.delenv("MOTIVE_EVENTS_PATH", raising=False)
    mock = read_events(MOCK_DIR / "events.csv")
    record = mock.iloc[0].astype(object).to_dict()
    itemid = int(record["itemid"])
    before = _funnel(client, itemid)

    payload = {k: (int(v) if k != "event" else v) for k, v in record.items() if not pd.isna(v)}
    assert client.post("/events", json=payload).json()["accepted"] == 1
    assert _funnel(client, itemid) == before
