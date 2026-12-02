"""Ratings-summary over the API, for the owner dashboard and product page."""

import math

import pytest
from fastapi.testclient import TestClient

from api.main import app
from src.rating_trend import rating_trend
from src.ratings import ratings_summary
from src.store_data import load_store

client = TestClient(app, headers={"X-Motive-Key": "mock"})
DATA = load_store("mock")
RATED = int(DATA.ratings["itemid"].value_counts().index[0])
UNRATED = next(int(i) for i in DATA.products["itemid"] if i not in set(DATA.ratings["itemid"]))
FIRST, LAST = int(DATA.ratings["timestamp"].min()), int(DATA.ratings["timestamp"].max())


def _close(a, b):
    if a is None or (isinstance(a, float) and math.isnan(a)):
        return b is None or (isinstance(b, float) and math.isnan(b))
    return a == pytest.approx(b)


def test_all_ratings_match_the_summary():
    body = client.get("/analytics/ratings").json()
    expected = ratings_summary(DATA.ratings, DATA.reviews).to_dict("records")
    assert len(body["products"]) == len(expected)
    for got, want in zip(body["products"], expected):
        assert got["itemid"] == want["itemid"]
        assert got["rating_count"] == want["rating_count"]
        assert got["review_count"] == want["review_count"]
        assert _close(got["average_rating"], want["average_rating"])


def test_include_unrated_lists_every_catalog_product():
    body = client.get("/analytics/ratings?include_unrated=true").json()
    assert len(body["products"]) == len(DATA.products)


def test_one_product_summary():
    body = client.get(f"/analytics/products/{RATED}/ratings").json()
    want = ratings_summary(DATA.ratings, DATA.reviews, itemids=[RATED]).iloc[0]
    assert body["rating_count"] == int(want["rating_count"]) > 0
    assert body["average_rating"] == pytest.approx(float(want["average_rating"]))


def test_unrated_catalog_product_has_no_average():
    body = client.get(f"/analytics/products/{UNRATED}/ratings").json()
    assert body["rating_count"] == 0
    assert body["average_rating"] is None


def test_unknown_product_and_store_are_404():
    assert client.get("/analytics/products/999999999/ratings").status_code == 404
    assert client.get("/analytics/products/999999999/rating-trend?start=0&end=1").status_code == 404
    assert client.get("/analytics/ratings", headers={"X-Motive-Key": "nope"}).status_code == 401


def test_trend_matches_the_function():
    params = f"start={FIRST}&end={LAST + 1}&period_days=14"
    body = client.get(f"/analytics/ratings/trend?{params}").json()
    expected = rating_trend(DATA.ratings, FIRST, LAST + 1, period_days=14)
    assert len(body["periods"]) == len(expected) > 0
    assert sum(p["rating_count"] for p in body["periods"]) == int(expected["rating_count"].sum())


def test_product_trend_accepts_iso_dates():
    start = "2026-01-01"
    response = client.get(f"/analytics/products/{RATED}/rating-trend?start={start}&end=2027-01-01")
    assert response.status_code == 200
    assert all(p["itemid"] == RATED for p in response.json()["periods"])


def test_bad_range_is_400():
    assert client.get("/analytics/ratings/trend?start=2026-02-01&end=2026-01-01").status_code == 400
    assert client.get("/analytics/ratings/trend?start=notadate&end=2026-01-01").status_code == 400
