"""Task tests for S2-05b: each product's rating over a date range."""

import math
from datetime import datetime, timezone

import pandas as pd
import pytest

from src.rating_trend import TREND_COLUMNS, rating_trend, store_rating_trend, to_ms
from src.store_data import RATING_COLUMNS, store_dir

DAY = 86_400_000
# 2026-09-07 00:00 UTC, a Monday.
START = 1_788_739_200_000
END = START + 14 * DAY

RATINGS = pd.DataFrame(
    [
        # item 10: week 1 is good, week 2 is worse
        (START, 1, 10, 5),  # exactly at start: counted, week 1
        (START + 2 * DAY, 2, 10, 4),
        (START + 7 * DAY, 3, 10, 2),  # exactly at the boundary: week 2
        (START + 10 * DAY, 4, 10, 1),
        # item 20: only week 2
        (START + 8 * DAY, 5, 20, 3),
        # out of range
        (END, 6, 10, 5),  # exactly at end: not counted
        (START - 1, 7, 30, 4),
    ],
    columns=RATING_COLUMNS,
)


def cell(trend, itemid, period):
    rows = trend[trend["itemid"] == itemid].reset_index(drop=True)
    return rows.iloc[period]


# Criterion 1
def test_S2_05b_counts_and_averages_match_raw_rows():
    trend = rating_trend(RATINGS, START, END)
    for _, r in trend.iterrows():
        lo = to_ms(r["period_start"])
        hi = to_ms(r["period_end"])
        raw = RATINGS[
            (RATINGS["itemid"] == r["itemid"])
            & (RATINGS["timestamp"] >= lo)
            & (RATINGS["timestamp"] < hi)
        ]
        assert r["rating_count"] == len(raw)
        if len(raw):
            assert r["average_rating"] == pytest.approx(raw["stars"].mean())
    assert cell(trend, 10, 0)["average_rating"] == pytest.approx(4.5)
    assert cell(trend, 10, 1)["average_rating"] == pytest.approx(1.5)


# Criterion 1
def test_S2_05b_columns_and_order():
    trend = rating_trend(RATINGS, START, END)
    assert tuple(trend.columns) == TREND_COLUMNS
    assert list(zip(trend["itemid"], trend["period_start"])) == sorted(
        zip(trend["itemid"], trend["period_start"])
    )


# Criterion 2
def test_S2_05b_start_inclusive_end_exclusive_boundary_goes_later():
    trend = rating_trend(RATINGS, START, END)
    assert cell(trend, 10, 0)["rating_count"] == 2  # START and START + 2 days
    assert cell(trend, 10, 1)["rating_count"] == 2  # boundary and START + 10 days
    assert trend["rating_count"].sum() == 5
    assert 30 not in set(trend["itemid"])


# Criterion 3
def test_S2_05b_periods_are_consecutive_and_clipped_at_end():
    trend = rating_trend(RATINGS, START, START + 10 * DAY, period_days=4)
    periods = trend[trend["itemid"] == 10][["period_start", "period_end"]]
    starts = [to_ms(t) for t in periods["period_start"]]
    ends = [to_ms(t) for t in periods["period_end"]]
    assert starts == [START, START + 4 * DAY, START + 8 * DAY]
    assert ends == [START + 4 * DAY, START + 8 * DAY, START + 10 * DAY]
    assert all(t.tzinfo is not None and t.utcoffset().total_seconds() == 0 for t in periods["period_start"])


# Criterion 4
def test_S2_05b_every_product_gets_every_period_with_gaps_as_nan():
    trend = rating_trend(RATINGS, START, END)
    assert trend.groupby("itemid").size().to_dict() == {10: 2, 20: 2}
    gap = cell(trend, 20, 0)
    assert gap["rating_count"] == 0
    assert math.isnan(gap["average_rating"])


# Criterion 4
def test_S2_05b_itemids_give_exactly_those_products():
    trend = rating_trend(RATINGS, START, END, itemids=[99, 20])
    assert sorted(set(trend["itemid"])) == [20, 99]
    unknown = trend[trend["itemid"] == 99]
    assert len(unknown) == 2
    assert (unknown["rating_count"] == 0).all()
    assert unknown["average_rating"].isna().all()


# Criterion 5
@pytest.mark.parametrize(
    "start, end",
    [
        ("2026-09-07", "2026-09-21"),
        ("2026-09-07T00:00:00", "2026-09-21T00:00:00"),
        (datetime(2026, 9, 7), datetime(2026, 9, 21)),
        (datetime(2026, 9, 7, tzinfo=timezone.utc), datetime(2026, 9, 21, tzinfo=timezone.utc)),
        (pd.Timestamp("2026-09-07"), pd.Timestamp("2026-09-21", tz="UTC")),
        ("2026-09-07T02:00:00+02:00", "2026-09-21T02:00:00+02:00"),
    ],
)
def test_S2_05b_bound_formats_agree(start, end):
    expected = rating_trend(RATINGS, START, END)
    pd.testing.assert_frame_equal(rating_trend(RATINGS, start, end), expected)


# Criterion 6
@pytest.mark.parametrize(
    "kwargs",
    [
        {"start": END, "end": START},
        {"start": START, "end": START},
        {"start": START, "end": END, "period_days": 0},
        {"start": START, "end": END, "period_days": 1.5},
        {"start": "not a date", "end": END},
        {"start": START, "end": True},
    ],
)
def test_S2_05b_bad_arguments_raise(kwargs):
    with pytest.raises(ValueError):
        rating_trend(RATINGS, **kwargs)


# Criterion 6
@pytest.mark.parametrize("column", ["timestamp", "itemid", "stars"])
def test_S2_05b_missing_column_raises(column):
    with pytest.raises(ValueError):
        rating_trend(RATINGS.drop(columns=column), START, END)


# Criterion 6
def test_S2_05b_no_ratings_in_range_gives_empty_result():
    trend = rating_trend(RATINGS, END + DAY, END + 30 * DAY)
    assert trend.empty
    assert tuple(trend.columns) == TREND_COLUMNS


# Criterion 6
def test_S2_05b_input_not_modified():
    ratings = RATINGS.copy()
    rating_trend(ratings, START, END, itemids=[10, 99])
    pd.testing.assert_frame_equal(ratings, RATINGS)


# Criterion 7
def test_S2_05b_mock_store_counts_add_up():
    raw = pd.read_csv(store_dir("mock") / "ratings.csv")
    start = int(raw["timestamp"].min())
    end = int(raw["timestamp"].max()) + 1

    whole = store_rating_trend("mock", start, end, period_days=365)
    assert len(whole) == whole["itemid"].nunique()
    assert whole["rating_count"].sum() == len(raw)

    weekly = store_rating_trend("mock", start, end)
    assert weekly["rating_count"].sum() == len(raw)
    assert weekly.groupby("itemid").size().nunique() == 1
