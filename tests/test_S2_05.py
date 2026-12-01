"""S2-05 Ratings-summary: average rating, counts and rating trend."""

import math

import pandas as pd
import pytest

from src.analytics.ratings import SUMMARY_COLUMNS, rating_trend, ratings_summary, records
from src.store_data import RATING_COLUMNS, REVIEW_COLUMNS, STORE_DIRS, load_store

DAY = 86_400_000
MON = int(pd.Timestamp("2026-11-02").value // 1_000_000)  # Monday


def r(day, visitor, item, stars):
    return (MON + day * DAY, visitor, item, stars)


# Item 1: 5, 4, 3 (avg 4.0), two reviews.  Item 2: 1 (avg 1.0), no review.
# Item 3: in the catalog, never rated.     Item 4: 5 then 1 a week later.
RATINGS = pd.DataFrame(
    [r(0, 7, 1, 5), r(1, 8, 1, 4), r(8, 9, 1, 3), r(2, 7, 2, 1),
     r(3, 10, 4, 5), r(10, 11, 4, 1)],
    columns=RATING_COLUMNS,
)
REVIEWS = pd.DataFrame(
    [(1, MON, 7, 1, 5, "Love it."), (2, MON + 8 * DAY, 9, 1, 3, "Does the job.")],
    columns=REVIEW_COLUMNS,
)
CATALOG = [1, 2, 3, 4]


@pytest.fixture(scope="module")
def summary():
    return ratings_summary(RATINGS, REVIEWS, itemids=CATALOG).set_index("itemid")


# 1. Average rating, rating count and review count per product -----------

def test_1_average_and_counts(summary):
    assert summary.loc[1].tolist() == [4.0, 3, 2]
    assert summary.loc[2].tolist() == [1.0, 1, 0]
    assert summary.loc[4].tolist() == [3.0, 2, 0]


def test_1_unrated_products_have_no_average(summary):
    assert math.isnan(summary.loc[3, "average_rating"])
    assert summary.loc[3, ["rating_count", "review_count"]].tolist() == [0, 0]


def test_1_columns_and_json(summary):
    assert ("itemid",) + tuple(summary.columns) == SUMMARY_COLUMNS
    rows = records(summary.reset_index())
    assert rows[2] == {"itemid": 3, "average_rating": None, "rating_count": 0, "review_count": 0}


def test_1_date_range_applies_to_ratings_and_reviews():
    week_two = ratings_summary(RATINGS, REVIEWS, itemids=CATALOG,
                               start="2026-11-09", end="2026-11-16").set_index("itemid")
    assert week_two.loc[1].tolist() == [3.0, 1, 1]
    assert week_two.loc[4].tolist() == [1.0, 1, 0]
    assert week_two.loc[2, "rating_count"] == 0


# 2. Rating trend over a date range --------------------------------------

def test_2_weekly_trend_for_one_product():
    trend = rating_trend(RATINGS, "2026-11-02", "2026-11-16", itemid=4)
    assert trend["period_start"].dt.strftime("%Y-%m-%d").tolist() == ["2026-11-02", "2026-11-09"]
    assert trend["average_rating"].tolist() == [5.0, 1.0]
    assert trend["rating_count"].tolist() == [1, 1]


def test_2_weekly_trend_for_all_products_includes_empty_weeks():
    trend = rating_trend(RATINGS, "2026-10-26", "2026-11-23")
    assert trend["rating_count"].tolist() == [0, 4, 2, 0]
    assert math.isnan(trend["average_rating"].iloc[0])
    assert trend["average_rating"].iloc[1] == pytest.approx((5 + 4 + 1 + 5) / 4)


def test_2_daily_and_monthly_periods():
    daily = rating_trend(RATINGS, "2026-11-02", "2026-11-04", period="day")
    assert daily["rating_count"].tolist() == [1, 1]
    monthly = rating_trend(RATINGS, "2026-10-15", "2026-12-01", period="month")
    assert monthly["period_start"].dt.strftime("%Y-%m-%d").tolist() == ["2026-10-01", "2026-11-01"]
    assert monthly["rating_count"].tolist() == [0, 6]


def test_2_range_is_start_inclusive_end_exclusive():
    # A rating exactly at end is left out; one exactly at start is kept.
    trend = rating_trend(RATINGS, pd.Timestamp(MON, unit="ms"),
                         pd.Timestamp(MON + DAY, unit="ms"), period="day")
    assert trend["rating_count"].tolist() == [1]


def test_2_bad_arguments():
    with pytest.raises(ValueError):
        rating_trend(RATINGS, "2026-11-10", "2026-11-02")
    with pytest.raises(ValueError):
        rating_trend(RATINGS, "2026-11-02", "2026-11-16", period="year")
    with pytest.raises(ValueError):
        rating_trend(RATINGS, None, "2026-11-16")


# 3. Fixture ratings and the mock store ----------------------------------

def test_3_matches_raw_ratings_on_the_mock_store():
    mock = load_store("mock")
    summary = ratings_summary(mock.ratings, mock.reviews, itemids=mock.products["itemid"])
    assert len(summary) == len(mock.products)
    assert summary["rating_count"].sum() == len(mock.ratings)
    assert summary["review_count"].sum() == len(mock.reviews)
    rated = summary.dropna(subset=["average_rating"]).set_index("itemid")
    expected = mock.ratings.groupby("itemid")["stars"].mean()
    pd.testing.assert_series_equal(rated["average_rating"], expected,
                                   check_names=False, check_index_type=False)


def test_3_mock_personalities_show_in_ratings():
    mock = load_store("mock")
    kinds = pd.read_csv(STORE_DIRS["mock"] / "personalities.csv").set_index("itemid")["personality"]
    ratings = mock.ratings.assign(kind=mock.ratings["itemid"].map(kinds))
    average = ratings.groupby("kind")["stars"].mean()
    assert average["high_view_low_buy"] < average["regular"] < average["niche"]
