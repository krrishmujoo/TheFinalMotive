"""Per-product funnel numbers computed from store events.

Events use the standard event format from the snippet contract:
timestamp (milliseconds since the Unix epoch, UTC), visitorid, event
(view, addtocart or transaction), itemid and, for transactions,
transactionid.
"""

from __future__ import annotations

from datetime import date, datetime
from typing import Iterable, Optional

import numpy as np
import pandas as pd


REQUIRED_COLUMNS = ("timestamp", "event", "itemid")

# Event name -> funnel count column, in funnel order.
EVENT_COUNTS = {
    "view": "views",
    "addtocart": "addtocarts",
    "transaction": "purchases",
}

COUNT_COLUMNS = list(EVENT_COUNTS.values())

FUNNEL_COLUMNS = [
    "itemid",
    *COUNT_COLUMNS,
    "view_to_cart_rate",
    "cart_to_purchase_rate",
]


def to_epoch_ms(value) -> Optional[int]:
    """Convert a time bound to milliseconds since the Unix epoch (UTC).

    Accepts None, an integer in milliseconds, an ISO date or datetime
    string, a date, a datetime or a pandas Timestamp. Naive values are
    read as UTC.
    """
    if value is None:
        return None

    if isinstance(value, bool):
        raise TypeError("A time bound cannot be a boolean.")

    if isinstance(value, (int, np.integer)):
        return int(value)

    if not isinstance(value, (str, date, datetime, pd.Timestamp)):
        raise TypeError(f"Unsupported time bound: {value!r}")

    try:
        stamp = pd.Timestamp(value)
    except (ValueError, TypeError) as exc:
        raise ValueError(f"Invalid time bound: {value!r}") from exc

    if stamp.tzinfo is None:
        stamp = stamp.tz_localize("UTC")
    else:
        stamp = stamp.tz_convert("UTC")

    return int(stamp.as_unit("ns").value // 1_000_000)


def _check_columns(events: pd.DataFrame) -> None:
    missing = [c for c in REQUIRED_COLUMNS if c not in events.columns]
    if missing:
        raise ValueError(f"Events are missing columns: {', '.join(missing)}")


def filter_events(events: pd.DataFrame, start=None, end=None) -> pd.DataFrame:
    """Events with start <= timestamp < end (either bound optional)."""
    _check_columns(events)

    start_ms = to_epoch_ms(start)
    end_ms = to_epoch_ms(end)

    if start_ms is not None and end_ms is not None and start_ms >= end_ms:
        raise ValueError("start must be before end.")

    mask = pd.Series(True, index=events.index)
    if start_ms is not None:
        mask &= events["timestamp"] >= start_ms
    if end_ms is not None:
        mask &= events["timestamp"] < end_ms

    return events.loc[mask]


def _rate(numerator: pd.Series, denominator: pd.Series) -> pd.Series:
    num = numerator.astype("float64")
    den = denominator.astype("float64")
    return (num / den).where(den > 0, np.nan)


def product_funnel(
    events: pd.DataFrame,
    start=None,
    end=None,
    itemids: Optional[Iterable[int]] = None,
) -> pd.DataFrame:
    """Views, add-to-carts, purchases and conversion rates per product.

    Every event counts, including repeats by the same shopper. Rates are
    NaN when their denominator is 0.
    """
    in_range = filter_events(events, start, end)
    in_range = in_range[in_range["event"].isin(EVENT_COUNTS)]

    counts = (
        in_range.groupby(["itemid", "event"])
        .size()
        .unstack("event", fill_value=0)
        .reindex(columns=list(EVENT_COUNTS), fill_value=0)
        .rename(columns=EVENT_COUNTS)
    )
    counts.index = counts.index.astype("int64")

    if itemids is not None:
        wanted = pd.Index([int(i) for i in itemids], dtype="int64").unique()
        counts = counts.reindex(wanted, fill_value=0)

    counts = counts.sort_index().astype("int64")
    counts.index.name = "itemid"

    result = counts.reset_index()
    result["view_to_cart_rate"] = _rate(result["addtocarts"], result["views"])
    result["cart_to_purchase_rate"] = _rate(result["purchases"], result["addtocarts"])

    return result[FUNNEL_COLUMNS].reset_index(drop=True)


def funnel_records(funnel: pd.DataFrame) -> list[dict]:
    """Funnel rows as JSON-safe dicts: plain ints and floats, NaN as None."""
    records = []
    for row in funnel.itertuples(index=False):
        record = {}
        for column, value in zip(funnel.columns, row):
            if column in ("view_to_cart_rate", "cart_to_purchase_rate"):
                record[column] = None if pd.isna(value) else float(value)
            else:
                record[column] = int(value)
        records.append(record)
    return records


# ------------------------------------------------------------------
# Week-over-week change
# ------------------------------------------------------------------

DAY_MS = 24 * 60 * 60 * 1000
WEEK_MS = 7 * DAY_MS

# Metric name -> event counted.
METRIC_EVENTS = {count: event for event, count in EVENT_COUNTS.items()}

TREND_COLUMNS = ["itemid", "current", "previous", "change", "pct_change", "trend"]


def default_as_of(events: pd.DataFrame) -> Optional[int]:
    """UTC midnight at the end of the latest event's day, in milliseconds."""
    _check_columns(events)
    if events.empty:
        return None
    latest = int(events["timestamp"].max())
    return (latest // DAY_MS + 1) * DAY_MS


def _trend(current: int, previous: int, pct: float, min_events: int, threshold: float) -> str:
    if previous == 0:
        return "new" if current >= min_events else "steady"
    if max(current, previous) < min_events:
        return "steady"
    if pct >= threshold:
        return "rising"
    if pct <= -threshold:
        return "falling"
    return "steady"


def weekly_change(
    events: pd.DataFrame,
    as_of=None,
    metric: str = "views",
    min_events: int = 5,
    threshold: float = 0.2,
) -> pd.DataFrame:
    """Compare each product's metric in the last 7 days with the 7 days before.

    The current week is [as_of - 7 days, as_of) and the previous week is
    [as_of - 14 days, as_of - 7 days). Products are labelled rising,
    falling, new or steady.
    """
    if metric not in METRIC_EVENTS:
        raise ValueError(f"metric must be one of {', '.join(METRIC_EVENTS)}")
    if min_events < 1:
        raise ValueError("min_events must be at least 1.")
    if threshold <= 0:
        raise ValueError("threshold must be greater than 0.")

    _check_columns(events)

    end_ms = to_epoch_ms(as_of) if as_of is not None else default_as_of(events)
    if end_ms is None:
        return pd.DataFrame({column: [] for column in TREND_COLUMNS})

    mid_ms = end_ms - WEEK_MS
    start_ms = end_ms - 2 * WEEK_MS

    window = events[
        (events["timestamp"] >= start_ms)
        & (events["timestamp"] < end_ms)
        & events["event"].isin(EVENT_COUNTS)
    ]
    itemids = sorted(int(i) for i in window["itemid"].unique())

    counted = window[window["event"] == METRIC_EVENTS[metric]]
    in_current = counted["timestamp"] >= mid_ms
    current = counted[in_current].groupby("itemid").size()
    previous = counted[~in_current].groupby("itemid").size()

    result = pd.DataFrame({"itemid": pd.Series(itemids, dtype="int64")})
    result["current"] = result["itemid"].map(current).fillna(0).astype("int64")
    result["previous"] = result["itemid"].map(previous).fillna(0).astype("int64")
    result["change"] = result["current"] - result["previous"]
    result["pct_change"] = _rate(result["change"], result["previous"])
    result["trend"] = [
        _trend(c, p, pct, min_events, threshold)
        for c, p, pct in zip(result["current"], result["previous"], result["pct_change"])
    ]

    return result[TREND_COLUMNS]


def trend_records(trends: pd.DataFrame) -> list[dict]:
    """Trend rows as JSON-safe dicts: plain ints and floats, NaN as None."""
    return [
        {
            "itemid": int(row.itemid),
            "current": int(row.current),
            "previous": int(row.previous),
            "change": int(row.change),
            "pct_change": None if pd.isna(row.pct_change) else float(row.pct_change),
            "trend": row.trend,
        }
        for row in trends.itertuples(index=False)
    ]
