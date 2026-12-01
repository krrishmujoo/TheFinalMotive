"""Task tests for S2-05: average rating, rating count and review count per product."""

import math

import pandas as pd
import pytest

from src.ratings import SUMMARY_COLUMNS, ratings_summary, store_ratings_summary
from src.store_data import RATING_COLUMNS, REVIEW_COLUMNS, store_dir

DAY = 86_400_000
T0 = 1_786_000_000_000

# Item 10: three ratings, two reviews. Item 20: one rating, no reviews.
# Item 30: a review but no rating (reviews are counted from their own table).
RATINGS = pd.DataFrame(
    [
        (T0, 1, 10, 5),
        (T0 + DAY, 2, 10, 4),
        (T0 + 2 * DAY, 3, 10, 2),
        (T0 + 3 * DAY, 1, 20, 3),
    ],
    columns=RATING_COLUMNS,
)
REVIEWS = pd.DataFrame(
    [
        (1, T0, 1, 10, 5, "Great."),
        (2, T0 + 2 * DAY, 3, 10, 2, "Broke quickly."),
        (3, T0 + 4 * DAY, 4, 30, 4, "Good value."),
    ],
    columns=REVIEW_COLUMNS,
)


def row(summary, itemid):
    rows = summary[summary["itemid"] == itemid]
    assert len(rows) == 1
    return rows.iloc[0]


# Criterion 1
def test_S2_05_rating_count_and_average_match_raw_rows():
    summary = ratings_summary(RATINGS, REVIEWS)
    for itemid, group in RATINGS.groupby("itemid"):
        r = row(summary, itemid)
        assert r["rating_count"] == len(group)
        assert r["average_rating"] == pytest.approx(group["stars"].mean())
    assert row(summary, 10)["average_rating"] == pytest.approx(11 / 3)


# Criterion 1
def test_S2_05_columns_and_order():
    summary = ratings_summary(RATINGS, REVIEWS)
    assert tuple(summary.columns) == SUMMARY_COLUMNS
    assert summary["itemid"].tolist() == [10, 20, 30]


# Criterion 2
def test_S2_05_review_count_matches_raw_rows():
    summary = ratings_summary(RATINGS, REVIEWS)
    assert row(summary, 10)["review_count"] == 2
    assert row(summary, 20)["review_count"] == 0
    assert row(summary, 30)["review_count"] == 1


# Criterion 2
def test_S2_05_review_count_does_not_depend_on_ratings():
    summary = ratings_summary(RATINGS.iloc[0:0], REVIEWS)
    assert dict(zip(summary["itemid"], summary["review_count"])) == {10: 2, 30: 1}


# Criterion 3
def test_S2_05_no_ratings_gives_zero_count_and_nan_average():
    r = row(ratings_summary(RATINGS, REVIEWS), 30)
    assert r["rating_count"] == 0
    assert math.isnan(r["average_rating"])


# Criterion 4
def test_S2_05_itemids_give_exactly_one_row_each():
    summary = ratings_summary(RATINGS, REVIEWS, itemids=[20, 99, 10])
    assert summary["itemid"].tolist() == [10, 20, 99]
    unknown = row(summary, 99)
    assert unknown["rating_count"] == 0
    assert unknown["review_count"] == 0
    assert math.isnan(unknown["average_rating"])


# Criterion 4
def test_S2_05_without_itemids_only_rated_or_reviewed_products():
    summary = ratings_summary(RATINGS, REVIEWS)
    assert set(summary["itemid"]) == {10, 20, 30}


# Criterion 5
def test_S2_05_empty_tables_give_empty_result():
    summary = ratings_summary(RATINGS.iloc[0:0], REVIEWS.iloc[0:0])
    assert summary.empty
    assert tuple(summary.columns) == SUMMARY_COLUMNS


# Criterion 5
@pytest.mark.parametrize(
    "ratings, reviews",
    [
        (RATINGS.drop(columns="stars"), REVIEWS),
        (RATINGS.drop(columns="itemid"), REVIEWS),
        (RATINGS, REVIEWS.drop(columns="itemid")),
    ],
)
def test_S2_05_missing_column_raises(ratings, reviews):
    with pytest.raises(ValueError):
        ratings_summary(ratings, reviews)


# Criterion 5
def test_S2_05_inputs_not_modified():
    ratings, reviews = RATINGS.copy(), REVIEWS.copy()
    ratings_summary(ratings, reviews, itemids=[10, 99])
    pd.testing.assert_frame_equal(ratings, RATINGS)
    pd.testing.assert_frame_equal(reviews, REVIEWS)


# Criterion 6
def test_S2_05_mock_store_totals_match_files():
    directory = store_dir("mock")
    raw_ratings = pd.read_csv(directory / "ratings.csv")
    raw_reviews = pd.read_csv(directory / "reviews.csv")

    summary = store_ratings_summary("mock")
    assert summary["rating_count"].sum() == len(raw_ratings)
    assert summary["review_count"].sum() == len(raw_reviews)
    assert summary["itemid"].is_unique


# Criterion 6
def test_S2_05_mock_store_include_unrated_covers_catalog():
    products = pd.read_csv(store_dir("mock") / "products.csv")
    summary = store_ratings_summary("mock", include_unrated=True)
    assert sorted(summary["itemid"]) == sorted(products["itemid"])
    unrated = summary[summary["rating_count"] == 0]
    assert unrated["average_rating"].isna().all()
