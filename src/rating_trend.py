"""How each product's rating changes over a date range (S2-05b).

Ratings are the S1-06 table from src/store_data.py. The range is split into
equal periods, and each product gets its rating count and average per
period. Nothing is smoothed or estimated: a period with no ratings shows as
a gap (count 0, average NaN).
"""

from __future__ import annotations

from datetime import datetime
from typing import Iterable, Optional, Union

import numpy as np
import pandas as pd

from src.store_data import load_store

TREND_COLUMNS = ("itemid", "period_start", "period_end", "rating_count", "average_rating")

DAY_MS = 86_400_000
_EPOCH = pd.Timestamp(0, tz="UTC")

Bound = Union[int, str, datetime, pd.Timestamp]


def to_ms(value: Bound) -> int:
    """A date bound as milliseconds since the Unix epoch. Naive values are UTC."""
    if isinstance(value, bool):
        raise ValueError(f"not a date: {value!r}")
    if isinstance(value, (int, np.integer)):
        return int(value)
    if isinstance(value, (str, datetime, pd.Timestamp)):
        try:
            stamp = pd.Timestamp(value)
        except (ValueError, TypeError) as exc:
            raise ValueError(f"not a date: {value!r}") from exc
        if stamp is pd.NaT:
            raise ValueError(f"not a date: {value!r}")
        stamp = stamp.tz_localize("UTC") if stamp.tzinfo is None else stamp.tz_convert("UTC")
        return int((stamp - _EPOCH) // pd.Timedelta(milliseconds=1))
    raise ValueError(f"not a date: {value!r}")


def _utc(ms: np.ndarray) -> pd.Series:
    return pd.Series(pd.to_datetime(np.asarray(ms, dtype="int64"), unit="ms", utc=True))


def _empty_trend() -> pd.DataFrame:
    return pd.DataFrame(
        {
            "itemid": pd.Series(dtype="int64"),
            "period_start": pd.Series(dtype="datetime64[ms, UTC]"),
            "period_end": pd.Series(dtype="datetime64[ms, UTC]"),
            "rating_count": pd.Series(dtype="int64"),
            "average_rating": pd.Series(dtype="float64"),
        }
    )


def rating_trend(
    ratings: pd.DataFrame,
    start: Bound,
    end: Bound,
    period_days: int = 7,
    itemids: Optional[Iterable[int]] = None,
) -> pd.DataFrame:
    """Rating count and average per product for each period in [start, end)."""
    missing = [c for c in ("timestamp", "itemid", "stars") if c not in ratings.columns]
    if missing:
        raise ValueError(f"ratings is missing column(s): {', '.join(missing)}")

    start_ms, end_ms = to_ms(start), to_ms(end)
    if start_ms >= end_ms:
        raise ValueError("start must be before end")
    if isinstance(period_days, bool) or not isinstance(period_days, (int, np.integer)) or period_days < 1:
        raise ValueError("period_days must be a whole number of at least 1")

    period_ms = int(period_days) * DAY_MS
    starts = np.arange(start_ms, end_ms, period_ms, dtype="int64")
    ends = np.minimum(starts + period_ms, end_ms)

    timestamps = ratings["timestamp"].astype("int64").to_numpy()
    in_range = (timestamps >= start_ms) & (timestamps < end_ms)
    items = ratings["itemid"].astype("int64").to_numpy()[in_range]
    stars = ratings["stars"].astype("float64").to_numpy()[in_range]
    period = (timestamps[in_range] - start_ms) // period_ms

    if itemids is None:
        products = sorted(set(items.tolist()))
    else:
        products = sorted({int(i) for i in itemids})
    if not products:
        return _empty_trend()

    grouped = (
        pd.DataFrame({"itemid": items, "period": period, "stars": stars})
        .groupby(["itemid", "period"])["stars"]
        .agg(["size", "mean"])
    )
    grid = pd.MultiIndex.from_product(
        [products, range(len(starts))], names=["itemid", "period"]
    )
    grouped = grouped.reindex(grid)

    result = pd.DataFrame(
        {
            "itemid": grid.get_level_values("itemid").to_numpy(dtype="int64"),
            "period_start": _utc(starts[grid.get_level_values("period")]),
            "period_end": _utc(ends[grid.get_level_values("period")]),
            "rating_count": grouped["size"].fillna(0).to_numpy(dtype="int64"),
            "average_rating": grouped["mean"].to_numpy(dtype="float64"),
        }
    )
    return result[list(TREND_COLUMNS)]


def store_rating_trend(
    store: str,
    start: Bound,
    end: Bound,
    period_days: int = 7,
    itemids: Optional[Iterable[int]] = None,
) -> pd.DataFrame:
    """rating_trend for a store's accepted ratings."""
    data = load_store(store)
    return rating_trend(data.ratings, start, end, period_days=period_days, itemids=itemids)
