"""Task tests for S3-02b: common complaints in a product's low-star reviews."""

from pathlib import Path

import pandas as pd
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

import api.funnel as funnel_api
import api.suggestions as suggestions_api
from src.complaints import product_complaints


T0 = 1441065600000  # 2015-09-01 00:00 UTC

# (review_id, minutes after T0, visitorid, itemid, stars, text)
REVIEWS = [
    (1, 1, 11, 1, 1, "Stopped working quickly."),
    (2, 2, 12, 1, 2, "Quality could be better."),
    (3, 3, 13, 1, 1, "Cheap and it BROKE after a week."),
    (4, 4, 14, 1, 2, "Okay at first, then disappointing."),
    (5, 5, 15, 1, 2, "Arrived late."),
    (6, 6, 16, 1, 1, "Stopped working quickly."),
    (7, 7, 17, 1, 3, "Average, nothing special."),
    (8, 8, 18, 1, 5, "Love it."),
    (9, 9, 19, 2, 5, "Excellent, exactly what I needed."),
    (10, 10, 20, 3, 1, "Would not buy again."),
]


def _reviews():
    return pd.DataFrame(
        [(rid, T0 + m * 60_000, v, i, s, t) for rid, m, v, i, s, t in REVIEWS],
        columns=["review_id", "timestamp", "visitorid", "itemid", "stars", "text"],
    )


def _by_theme(result):
    return {c["theme"]: c for c in result["complaints"]}


# Criterion 1
def test_S3_02b_counts_only_low_star_reviews_of_the_product():
    result = product_complaints(_reviews(), 1)

    # Item 1 has 6 reviews with 1 or 2 stars; its 3- and 5-star reviews are left out,
    # and item 3's one-star review is another product's.
    assert result["itemid"] == 1
    assert result["low_star_reviews"] == 6
    assert sum(c["count"] for c in result["complaints"] if c["theme"] == "other") == 1

    wider = product_complaints(_reviews(), 1, max_stars=3)
    assert wider["low_star_reviews"] == 7
    assert _by_theme(wider)["other"]["count"] == 2


# Criterion 2
def test_S3_02b_reviews_count_toward_every_matching_theme():
    themes = _by_theme(product_complaints(_reviews(), 1))

    # "Cheap and it BROKE after a week." matches quality and stopped working, in any case.
    assert themes["stopped working"]["count"] == 3
    assert themes["quality"]["count"] == 2
    assert themes["not as expected"]["count"] == 1
    assert themes["other"]["count"] == 1
    assert themes["other"]["examples"] == ["Arrived late."]
    assert "would not buy again" not in themes


# Criterion 3
def test_S3_02b_counts_shares_and_order():
    result = product_complaints(_reviews(), 1)

    assert [(c["theme"], c["count"]) for c in result["complaints"]] == [
        ("stopped working", 3),
        ("quality", 2),
        ("not as expected", 1),
        ("other", 1),
    ]
    shares = [c["share"] for c in result["complaints"]]
    assert shares == [pytest.approx(3 / 6), pytest.approx(2 / 6), pytest.approx(1 / 6), pytest.approx(1 / 6)]


# Criterion 4
def test_S3_02b_examples_are_distinct_verbatim_and_most_recent_first():
    themes = _by_theme(product_complaints(_reviews(), 1))

    # Most recent first: review 6, then 3; review 1 repeats review 6's text.
    assert themes["stopped working"]["examples"] == [
        "Stopped working quickly.",
        "Cheap and it BROKE after a week.",
    ]

    one = _by_theme(product_complaints(_reviews(), 1, max_examples=1))
    assert one["stopped working"]["examples"] == ["Stopped working quickly."]

    texts = set(_reviews()["text"])
    for complaint in product_complaints(_reviews(), 1)["complaints"]:
        assert len(complaint["examples"]) <= 2
        assert set(complaint["examples"]) <= texts


def test_S3_02b_examples_tie_broken_by_higher_review_id():
    reviews = pd.DataFrame(
        {
            "review_id": [1, 2],
            "timestamp": [T0, T0],
            "visitorid": [1, 2],
            "itemid": [5, 5],
            "stars": [1, 1],
            "text": ["Quality is poor.", "Flimsy build quality."],
        }
    )

    themes = _by_theme(product_complaints(reviews, 5, max_examples=1))

    assert themes["quality"]["examples"] == ["Flimsy build quality."]


# Criterion 5
def test_S3_02b_product_without_low_star_reviews():
    assert product_complaints(_reviews(), 2) == {
        "itemid": 2,
        "low_star_reviews": 0,
        "complaints": [],
    }
    assert product_complaints(_reviews(), 999)["complaints"] == []


# Criterion 6
@pytest.mark.parametrize("kwargs", [{"max_stars": 0}, {"max_stars": 5}, {"max_examples": 0}])
def test_S3_02b_invalid_arguments_raise(kwargs):
    with pytest.raises(ValueError):
        product_complaints(_reviews(), 1, **kwargs)


@pytest.mark.parametrize("column", ["review_id", "timestamp", "itemid", "stars", "text"])
def test_S3_02b_missing_column_raises(column):
    with pytest.raises(ValueError):
        product_complaints(_reviews().drop(columns=[column]), 1)


def test_S3_02b_input_not_modified():
    reviews = _reviews()
    before = reviews.copy()

    product_complaints(reviews, 1)

    pd.testing.assert_frame_equal(reviews, before)


# Criterion 7
@pytest.fixture
def client():
    reviews = _reviews()
    app = FastAPI()
    app.include_router(suggestions_api.router)
    app.dependency_overrides[suggestions_api.get_reviews] = lambda: reviews
    return TestClient(app, headers={"X-Motive-Key": "mock"})


def test_S3_02b_api_returns_complaints(client):
    response = client.get("/analytics/products/1/complaints")

    assert response.status_code == 200
    body = response.json()
    assert body["itemid"] == 1
    assert body["low_star_reviews"] == 6
    assert body["complaints"][0] == {
        "theme": "stopped working",
        "count": 3,
        "share": 0.5,
        "examples": ["Stopped working quickly.", "Cheap and it BROKE after a week."],
    }


def test_S3_02b_api_honours_max_stars(client):
    body = client.get("/analytics/products/1/complaints", params={"max_stars": 3}).json()
    assert body["low_star_reviews"] == 7


@pytest.mark.parametrize("value", [0, 5])
def test_S3_02b_api_rejects_bad_max_stars(client, value):
    response = client.get("/analytics/products/1/complaints", params={"max_stars": value})
    assert response.status_code == 422


# Criterion 8
def _client_with_real_reviews():
    app = FastAPI()
    app.include_router(suggestions_api.router)
    return TestClient(app, headers={"X-Motive-Key": "mock"})


def test_S3_02b_api_reads_reviews_path_from_env(monkeypatch, tmp_path):
    path = tmp_path / "reviews.csv"
    _reviews().to_csv(path, index=False)
    monkeypatch.setenv(suggestions_api.REVIEWS_PATH_ENV, str(path))

    body = _client_with_real_reviews().get("/analytics/products/3/complaints").json()

    assert body["complaints"] == [
        {
            "theme": "would not buy again",
            "count": 1,
            "share": 1.0,
            "examples": ["Would not buy again."],
        }
    ]


def test_S3_02b_default_reviews_are_the_mock_store(monkeypatch):
    monkeypatch.delenv(suggestions_api.REVIEWS_PATH_ENV, raising=False)
    mock = Path(__file__).resolve().parents[1] / "data" / "mock" / "reviews.csv"

    assert suggestions_api.DEFAULT_REVIEWS_PATH.resolve() == mock
    assert len(suggestions_api.get_reviews("mock")) > 0


def test_S3_02b_api_503_without_reviews_file(monkeypatch, tmp_path):
    monkeypatch.setenv(suggestions_api.REVIEWS_PATH_ENV, str(tmp_path / "missing.csv"))

    response = _client_with_real_reviews().get("/analytics/products/1/complaints")

    assert response.status_code == 503
    assert response.json() == {"detail": "No review data loaded."}


@pytest.mark.parametrize(
    "content",
    [
        "review_id,timestamp,visitorid,itemid,stars,text\n1,1441065600000,1,100,9,Bad.\n",
        "review_id,timestamp,visitorid,itemid,stars\n1,1441065600000,1,100,1\n",
    ],
)
def test_S3_02b_api_503_for_bad_reviews_file(monkeypatch, tmp_path, content):
    path = tmp_path / "reviews.csv"
    path.write_text(content)
    monkeypatch.setenv(suggestions_api.REVIEWS_PATH_ENV, str(path))

    response = _client_with_real_reviews().get("/analytics/products/1/complaints")

    assert response.status_code == 503
    assert response.json() == {"detail": "Review data is not in the store reviews format."}


# Criterion 9
def test_S3_02b_suggestions_endpoint_unchanged():
    events = pd.DataFrame(
        {
            "timestamp": [T0 + k for k in range(60)],
            "visitorid": list(range(60)),
            "event": ["view"] * 60,
            "itemid": [1] * 60,
        }
    )
    ratings = pd.DataFrame(columns=["timestamp", "visitorid", "itemid", "stars"])
    app = FastAPI()
    app.include_router(suggestions_api.router)
    app.dependency_overrides[funnel_api.get_events] = lambda: events
    app.dependency_overrides[suggestions_api.get_ratings] = lambda: ratings

    body = TestClient(app, headers={"X-Motive-Key": "mock"}).get("/analytics/products/1/suggestions").json()

    assert set(body) == {"itemid", "suggestions"}
    assert body["suggestions"] == []
