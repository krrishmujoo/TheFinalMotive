"""Per-product rating summaries for store owners (S2-05).

Average rating and rating count come from the ratings table; review count
from the reviews table (S1-06). A product nobody has rated has no average,
not an average of 0.
"""

from __future__ import annotations

from typing import Optional, Union

import numpy as np
import pandas as pd

DateLike = Union[str, pd.Timestamp, None]

SUMMARY_COLUMNS = ("itemid", "average_rating", "rating_count", "review_count")
TREND_COLUMNS = ("period_start", "average_rating", "rating_count")

# Trend periods: calendar days, weeks starting Monday, or calendar months.
PERIODS = {"day": "D", "week": "W-MON", "month": "MS"}


def _to_ms(value: DateLike) -> Optional[int]:
    if value is None:
        return None
    stamp = pd.Timestamp(value)
    if stamp.tzinfo is not None:
        stamp = stamp.tz_convert("UTC").tz_localize(None)
    return int(stamp.value // 1_000_000)


def _in_range(frame: pd.DataFrame, start: DateLike, end: DateLike) -> pd.DataFrame:
    """Rows with start <= timestamp < end."""
    start_ms, end_ms = _to_ms(start), _to_ms(end)
    if start_ms is not None and end_ms is not None and start_ms >= end_ms:
        raise ValueError("start must be before end")
    mask = pd.Series(True, index=frame.index)
    if start_ms is not None:
        mask &= frame["timestamp"] >= start_ms
    if end_ms is not None:
        mask &= frame["timestamp"] < end_ms
    return frame[mask]


def ratings_summary(ratings: pd.DataFrame, reviews: pd.DataFrame, itemids=None,
                    start: DateLike = None, end: DateLike = None) -> pd.DataFrame:
    """Average rating, rating count and review count, one row per product.

    itemids: the store's catalog, so unrated products appear with no average
    and zero counts. start/end optionally limit both tables (start inclusive,
    end exclusive).
    """
    ratings = _in_range(ratings, start, end)
    reviews = _in_range(reviews, start, end)

    index = sorted(
        set(itemids) if itemids is not None
        else set(ratings["itemid"]) | set(reviews["itemid"])
    )
    table = pd.DataFrame(index=pd.Index(index, name="itemid"))
    grouped = ratings.groupby("itemid")["stars"]
    table["average_rating"] = grouped.mean().reindex(table.index).astype(float)
    table["rating_count"] = grouped.size().reindex(table.index, fill_value=0)
    table["review_count"] = reviews.groupby("itemid").size().reindex(table.index, fill_value=0)
    table[["rating_count", "review_count"]] = (
        table[["rating_count", "review_count"]].fillna(0).astype("int64")
    )
    return table.reset_index()[list(SUMMARY_COLUMNS)]


def rating_trend(ratings: pd.DataFrame, start: DateLike, end: DateLike,
                 itemid: Optional[int] = None, period: str = "week") -> pd.DataFrame:
    """Average rating and count per period between start and end.

    One row per period that overlaps [start, end), including periods with no
    ratings (no average, count 0). itemid limits it to one product.
    """
    if period not in PERIODS:
        raise ValueError(f"period must be one of {list(PERIODS)}")
    if start is None or end is None:
        raise ValueError("a trend needs both start and end")

    window = _in_range(ratings, start, end)
    if itemid is not None:
        window = window[window["itemid"] == itemid]

    start_ts, end_ts = pd.Timestamp(_to_ms(start), unit="ms"), pd.Timestamp(_to_ms(end), unit="ms")
    if period == "week":
        first = start_ts.normalize() - pd.Timedelta(days=start_ts.weekday())
    elif period == "month":
        first = start_ts.normalize().replace(day=1)
    else:
        first = start_ts.normalize()
    periods = pd.date_range(first, end_ts - pd.Timedelta(milliseconds=1),
                            freq=PERIODS[period])
    if len(periods) == 0 or periods[0] != first:
        periods = periods.insert(0, first)

    stamps = pd.to_datetime(window["timestamp"], unit="ms")
    if period == "week":
        keys = stamps.dt.normalize() - pd.to_timedelta(stamps.dt.weekday, unit="D")
    elif period == "month":
        keys = stamps.dt.to_period("M").dt.to_timestamp()
    else:
        keys = stamps.dt.normalize()

    grouped = window.groupby(keys.to_numpy())["stars"]
    table = pd.DataFrame(index=pd.DatetimeIndex(periods, name="period_start"))
    table["average_rating"] = grouped.mean().reindex(table.index).astype(float)
    table["rating_count"] = grouped.size().reindex(table.index, fill_value=0).fillna(0).astype("int64")
    return table.reset_index()[list(TREND_COLUMNS)]


def records(frame: pd.DataFrame) -> list[dict]:
    """JSON-ready rows: missing averages become null, dates become ISO strings."""
    out = []
    for row in frame.to_dict(orient="records"):
        clean = {}
        for key, value in row.items():
            if isinstance(value, pd.Timestamp):
                value = value.date().isoformat()
            elif isinstance(value, np.integer):
                value = int(value)
            elif isinstance(value, (float, np.floating)):
                value = None if np.isnan(value) else round(float(value), 4)
            clean[key] = value
        out.append(clean)
    return out
