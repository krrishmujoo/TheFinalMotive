"""Task tests for S3-03: owner sign-in to the dashboard with a store key.

Criteria 1-2 test the backend here. The dashboard's sign-in logic and
screens (criteria 3-7) are added once the dashboard site (S3-03b) is on main.
"""

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from api.stores import router
from src.store_data import STORE_DIRS
from src.stores import KEY_HEADER, store_for_key


@pytest.fixture(scope="module")
def stores_client():
    app = FastAPI()
    app.include_router(router)
    return TestClient(app)


# Criterion 1 ----------------------------------------------------------------

def test_S3_03_valid_key_returns_the_store(stores_client):
    response = stores_client.get("/stores/current", headers={KEY_HEADER: "mock"})
    assert response.status_code == 200
    assert response.json() == {"store": "mock"}


@pytest.mark.parametrize("headers", [{}, {KEY_HEADER: ""}, {KEY_HEADER: "not-a-store"}, {KEY_HEADER: "MOCK"}])
def test_S3_03_missing_empty_or_unknown_key_is_401(stores_client, headers):
    response = stores_client.get("/stores/current", headers=headers)
    assert response.status_code == 401
    assert response.json() == {"detail": "Unknown store key."}


def test_S3_03_key_header_name():
    assert KEY_HEADER == "X-Motive-Key"


def test_S3_03_main_app_serves_stores_not_the_frontend():
    import api.main as api_main

    assert "stores" in api_main.API_PATH_PREFIXES
    client = TestClient(api_main.app)
    assert client.get("/stores/current", headers={KEY_HEADER: "mock"}).json() == {"store": "mock"}
    assert client.get("/stores/current").status_code == 401


# Criterion 2 ----------------------------------------------------------------

def test_S3_03_every_store_key_maps_to_its_store():
    assert STORE_DIRS, "no stores configured"
    for store in STORE_DIRS:
        assert store_for_key(store) == store


@pytest.mark.parametrize("key", [None, "", " mock", "mock ", "unknown", 123, "../mock"])
def test_S3_03_anything_else_is_not_a_store(key):
    assert store_for_key(key) is None


def test_S3_03_store_for_key_is_the_only_key_check():
    import api.stores as api_stores

    source = (api_stores.__file__ and open(api_stores.__file__).read())
    assert "store_for_key(" in source
    assert "STORE_DIRS" not in source
