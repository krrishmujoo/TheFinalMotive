"""S3 Stores-and-hosting: store API keys and per-store data separation."""

import json
import shutil

import pandas as pd
import pytest
from fastapi.testclient import TestClient

import api.events as api_events
import src.store_data as store_data
from api.main import app
from src.events import EventStore
from src.stores import KEYS_FILE_ENV, issue_key, revoke_keys, store_for_key

MOCK_DIR = store_data.STORE_DIRS["mock"]
ITEM = int(pd.read_csv(MOCK_DIR / "products.csv")["itemid"].iloc[0])

STORE_ENDPOINTS = [
    ("post", "/events"),
    ("get", "/analytics/products/funnel"),
    ("get", f"/analytics/products/{ITEM}/funnel"),
    ("get", "/analytics/products/trends"),
    ("get", "/analytics/ratings"),
    ("get", f"/analytics/products/{ITEM}/ratings"),
    ("get", "/analytics/ratings/trend?start=0&end=1"),
    ("get", f"/analytics/products/{ITEM}/rating-trend?start=0&end=1"),
    ("get", f"/analytics/products/{ITEM}/suggestions"),
    ("get", f"/analytics/products/{ITEM}/complaints"),
    ("get", "/snippet/recommendations?visitorid=1"),
    ("get", "/stores/current"),
]


def view(**changes):
    event = {"timestamp": 1_442_004_589_439, "visitorid": 257_597, "event": "view", "itemid": ITEM}
    event.update(changes)
    return event


def call(client, method, path, key=None):
    headers = {} if key is None else {"X-Motive-Key": key}
    if method == "post":
        return client.post(path, json=view(), headers=headers)
    return client.get(path, headers=headers)


@pytest.fixture
def keys_file(tmp_path, monkeypatch):
    path = tmp_path / "store_keys.json"
    monkeypatch.setenv(KEYS_FILE_ENV, str(path))
    return path


# 1. Store API keys --------------------------------------------------

@pytest.mark.parametrize("method,path", STORE_ENDPOINTS)
def test_every_store_endpoint_needs_a_key(method, path):
    client = TestClient(app)
    assert call(client, method, path).status_code == 401
    assert call(client, method, path, key="not-a-store").status_code == 401


def test_issued_key_maps_to_its_store_and_only_its_hash_is_saved(keys_file):
    key = issue_key("mock")
    assert key.startswith("mk_") and len(key) > 30
    assert store_for_key(key) == "mock"
    saved = keys_file.read_text()
    assert key not in saved
    assert list(json.loads(saved).values()) == ["mock"]


def test_once_keys_are_issued_store_names_stop_working(keys_file):
    assert store_for_key("mock") == "mock"   # development: no keys file yet
    key = issue_key("mock")
    assert store_for_key("mock") is None
    assert store_for_key(key) == "mock"
    assert store_for_key(key + "x") is None


def test_issued_key_works_on_the_api_and_store_name_does_not(keys_file):
    key = issue_key("mock")
    client = TestClient(app)
    assert client.get("/stores/current", headers={"X-Motive-Key": key}).json() == {"store": "mock"}
    assert client.get("/stores/current", headers={"X-Motive-Key": "mock"}).status_code == 401


def test_revoked_keys_stop_working(keys_file):
    key = issue_key("mock")
    assert revoke_keys("mock") == 1
    assert store_for_key(key) is None


def test_unreadable_keys_file_accepts_nothing(keys_file):
    keys_file.write_text("not json")
    assert store_for_key("mock") is None


def test_keys_for_unknown_stores_are_refused(keys_file):
    with pytest.raises(KeyError):
        issue_key("nope")


# 2. Every query is scoped to one store ------------------------------

@pytest.fixture
def two_stores(tmp_path, monkeypatch):
    """The mock store plus a copy of it named "other", with separate received events."""
    other = tmp_path / "other"
    shutil.copytree(MOCK_DIR, other)
    dirs = {"mock": MOCK_DIR, "other": other}
    monkeypatch.setattr(store_data, "STORE_DIRS", dirs)
    for module in ("api.funnel", "api.suggestions", "api.ratings", "src.stores"):
        monkeypatch.setattr(f"{module}.STORE_DIRS", dirs)
    received = EventStore(store_dirs=dirs, received_root=tmp_path / "received")
    monkeypatch.setattr(api_events, "event_store", received)
    return received


def test_events_land_only_in_the_keyed_store(two_stores):
    client = TestClient(app)
    response = client.post("/events", json=view(), headers={"X-Motive-Key": "other"})
    assert response.json()["store"] == "other"
    assert len(two_stores.read("other")) == 1
    assert len(two_stores.read("mock")) == 0


def test_analytics_only_count_the_keyed_store(two_stores):
    client = TestClient(app)

    def views(key):
        return client.get(f"/analytics/products/{ITEM}/funnel", headers={"X-Motive-Key": key}).json()["views"]

    before_mock, before_other = views("mock"), views("other")
    client.post("/events", json=view(), headers={"X-Motive-Key": "other"})
    assert views("other") == before_other + 1
    assert views("mock") == before_mock


def test_dashboard_sees_the_store_its_key_names(two_stores):
    client = TestClient(app)
    assert client.get("/stores/current", headers={"X-Motive-Key": "other"}).json() == {"store": "other"}
