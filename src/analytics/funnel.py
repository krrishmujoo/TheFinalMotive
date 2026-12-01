"""Per-product funnel numbers for store owners (S2-03).

For each product: views, add-to-carts, purchases, view-to-cart rate and
cart-to-purchase rate, over an optional date range (start inclusive, end
exclusive), plus week-over-week change in views to flag rising and falling
products. Counts come straight from the store's events (standard event format).
"""

from __future__ import annotations

from typing import Optional, Union

import numpy as np
import pandas as pd

DateLike = Union[str, pd.Timestamp, None]

COUNT_COLUMNS = ("views", "addtocarts", "purchases")
RATE_COLUMNS = ("view_to_cart", "cart_to_purchase")
TREND_COLUMNS = ("views_this_week", "views_last_week", "views_change", "trend")
FUNNEL_COLUMNS = ("itemid",) + COUNT_COLUMNS + RATE_COLUMNS + TREND_COLUMNS
SORTABLE = COUNT_COLUMNS + RATE_COLUMNS + ("views_change",)

EVENT_TO_COUNT = {"view": "views", "addtocart": "addtocarts", "transaction": "purchases"}

# A product is rising or falling when this week's views differ from last
# week's by at least TREND_THRESHOLD, the two weeks together have at least
# TREND_MIN_VIEWS views, and the difference is bigger than week-to-week noise:
# at least TREND_NOISE_SIGMAS standard deviations of a difference of two
# Poisson counts, sqrt(this week + last week).
TREND_THRESHOLD = 0.25
TREND_MIN_VIEWS = 10
TREND_NOISE_SIGMAS = 2.0

WEEK = pd.Timedelta(days=7)


def to_ms(value: DateLike) -> Optional[int]:
    """A date or datetime (UTC) as epoch milliseconds, or None."""
    if value is None:
        return None
    stamp = pd.Timestamp(value)
    if stamp.tzinfo is not None:
        stamp = stamp.tz_convert("UTC").tz_localize(None)
    return int(stamp.value // 1_000_000)


def in_range(events: pd.DataFrame, start: DateLike = None, end: DateLike = None) -> pd.DataFrame:
    """Events with start <= timestamp < end. Either bound may be left out."""
    start_ms, end_ms = to_ms(start), to_ms(end)
    if start_ms is not None and end_ms is not None and start_ms >= end_ms:
        raise ValueError("start must be before end")
    mask = pd.Series(True, index=events.index)
    if start_ms is not None:
        mask &= events["timestamp"] >= start_ms
    if end_ms is not None:
        mask &= events["timestamp"] < end_ms
    return events[mask]


def _rate(numerator: pd.Series, denominator: pd.Series) -> pd.Series:
    rate = numerator / denominator.where(denominator > 0)
    return rate.astype(float)


def counts(events: pd.DataFrame, itemids=None) -> pd.DataFrame:
    """Views, add-to-carts and purchases per product (one row per product)."""
    table = (
        events.groupby(["itemid", "event"]).size()
        .unstack(fill_value=0)
        .rename(columns=EVENT_TO_COUNT)
        .reindex(columns=list(COUNT_COLUMNS), fill_value=0)
    )
    if itemids is not None:
        table = table.reindex(pd.Index(sorted(set(itemids)), name="itemid"), fill_value=0)
    table.index.name = "itemid"
    return table.astype("int64")


def week_over_week(events: pd.DataFrame, as_of: DateLike = None, itemids=None) -> pd.DataFrame:
    """Views in the 7 days before as_of against the 7 days before that.

    as_of is exclusive and defaults to the midnight after the last event.
    """
    if as_of is None:
        if events.empty:
            as_of_ms = 0
        else:
            last = pd.Timestamp(int(events["timestamp"].max()), unit="ms")
            as_of_ms = to_ms(last.normalize() + pd.Timedelta(days=1))
    else:
        as_of_ms = to_ms(as_of)

    week_ms = int(WEEK.value // 1_000_000)
    views = events[events["event"] == "view"]
    this_week = views[(views["timestamp"] >= as_of_ms - week_ms) & (views["timestamp"] < as_of_ms)]
    last_week = views[(views["timestamp"] >= as_of_ms - 2 * week_ms)
                      & (views["timestamp"] < as_of_ms - week_ms)]

    index = sorted(set(itemids) if itemids is not None else set(events["itemid"]))
    table = pd.DataFrame(index=pd.Index(index, name="itemid"))
    table["views_this_week"] = this_week.groupby("itemid").size().reindex(table.index, fill_value=0)
    table["views_last_week"] = last_week.groupby("itemid").size().reindex(table.index, fill_value=0)
    table = table.fillna(0).astype("int64")
    table["views_change"] = _rate(
        table["views_this_week"] - table["views_last_week"], table["views_last_week"]
    )

    total = table["views_this_week"] + table["views_last_week"]
    difference = (table["views_this_week"] - table["views_last_week"]).abs()
    enough = (total >= TREND_MIN_VIEWS) & (difference >= TREND_NOISE_SIGMAS * np.sqrt(total))
    grew = table["views_change"] >= TREND_THRESHOLD
    # New this week (no views last week) counts as rising.
    grew |= table["views_last_week"].eq(0) & table["views_this_week"].gt(0)
    shrank = table["views_change"] <= -TREND_THRESHOLD
    table["trend"] = np.select([enough & grew, enough & shrank], ["rising", "falling"], "steady")
    return table


def product_funnel(events: pd.DataFrame, start: DateLike = None, end: DateLike = None,
                   itemids=None, as_of: DateLike = None) -> pd.DataFrame:
    """The funnel for every product, one row each, sorted by item ID.

    itemids: the store's catalog, so products with no events still appear.
    as_of: end of the trend week; defaults to end, then the last event's day.
    """
    window = in_range(events, start, end)
    table = counts(window, itemids)
    table["view_to_cart"] = _rate(table["addtocarts"], table["views"])
    table["cart_to_purchase"] = _rate(table["purchases"], table["addtocarts"])

    trend_events = in_range(events, None, as_of or end)
    trend = week_over_week(trend_events, as_of or end, itemids=table.index)
    table = table.join(trend)
    return table.reset_index()[list(FUNNEL_COLUMNS)]


def rank_products(funnel: pd.DataFrame, by: str = "purchases", order: str = "top",
                  n: int = 10) -> pd.DataFrame:
    """The top or bottom n products by one funnel column.

    Products without a value (a rate with nothing to divide by) come last
    either way; ties go to the lower item ID.
    """
    if by not in SORTABLE:
        raise ValueError(f"by must be one of {list(SORTABLE)}")
    if order not in ("top", "bottom"):
        raise ValueError("order must be 'top' or 'bottom'")
    if n < 1:
        raise ValueError("n must be at least 1")
    ranked = funnel.sort_values(
        [by, "itemid"], ascending=[order == "bottom", True], na_position="last", kind="stable"
    )
    return ranked.head(n).reset_index(drop=True)


def funnel_records(funnel: pd.DataFrame) -> list[dict]:
    """JSON-ready rows: missing rates become null."""
    records = []
    for row in funnel.to_dict(orient="records"):
        clean = {}
        for key, value in row.items():
            if isinstance(value, (np.integer,)):
                value = int(value)
            elif isinstance(value, (float, np.floating)):
                value = None if np.isnan(value) else round(float(value), 6)
            clean[key] = value
        records.append(clean)
    return records
