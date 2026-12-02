"""S3 Stores-and-hosting: CORS for store sites, and 404s for mistyped paths."""

import pytest
from fastapi.testclient import TestClient

import api.main as api_main
from api.main import app
from src.snippet_service import STORE_ORIGINS

client = TestClient(app)


def _preflight(origin: str):
    return client.options(
        "/events",
        headers={"Origin": origin, "Access-Control-Request-Method": "POST"},
    )


# CORS ---------------------------------------------------------------

@pytest.mark.parametrize("origin", [o for site in STORE_ORIGINS.values() for o in site])
def test_store_sites_may_call_the_api(origin):
    response = _preflight(origin)
    assert response.status_code == 200
    assert response.headers["access-control-allow-origin"] == origin


def test_frontend_dev_origin_is_still_allowed():
    assert _preflight("http://localhost:5173").status_code == 200


def test_other_sites_are_not_allowed():
    response = _preflight("https://evil.example")
    assert "access-control-allow-origin" not in response.headers


def test_extra_origins_come_from_the_environment(monkeypatch):
    monkeypatch.setenv(api_main.ALLOWED_ORIGINS_ENV, " https://shop.example/ , https://b.example")
    origins = api_main.allowed_origins()
    assert "https://shop.example" in origins
    assert "https://b.example" in origins
    assert len(origins) == len(set(origins))


# Mistyped paths -----------------------------------------------------

@pytest.mark.parametrize("path", ["/recomend/123", "/some/typo", "/analytics/nope", "/discover"])
def test_mistyped_paths_are_404_not_the_page(path):
    response = client.get(path)
    assert response.status_code == 404
    assert "text/html" not in response.headers.get("content-type", "")


def test_root_still_serves_the_app():
    response = client.get("/")
    assert response.status_code == 200


def test_hosted_root_points_to_the_store_and_dashboard(monkeypatch):
    import api.main as api_main

    monkeypatch.setattr(api_main, "frontend_is_built", lambda: False)
    monkeypatch.setenv("MOTIVE_STORE_URL", "https://store.example")
    monkeypatch.setenv("MOTIVE_DASHBOARD_URL", "https://dash.example")
    body = client.get("/").json()
    assert body["store"] == "https://store.example"
    assert body["dashboard"] == "https://dash.example"
    assert "npm run build" not in str(body)
