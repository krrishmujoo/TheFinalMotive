"""What to change for weak products, backed by the store's own numbers.

Each rule flags one weak pattern for a product and states its evidence next
to the store average. Every number in a message is one of the evidence
values; nothing is estimated, and no LLM is involved.
"""

from __future__ import annotations

from typing import Optional

import pandas as pd

from src.funnel import DAY_MS, product_funnel, to_epoch_ms


RATING_COLUMNS_REQUIRED = ("timestamp", "itemid", "stars")

# Thresholds.
MIN_VIEWS = 50
MIN_CARTS = 10
RATE_RATIO = 0.5
MIN_RATINGS = 3
LOW_RATING = 3.0
RECENT_DAYS = 30
MIN_RATING_DROP = 0.5

RULES = ("low_view_to_cart", "low_cart_to_purchase", "low_rating", "falling_rating")


def _check_ratings(ratings: pd.DataFrame) -> None:
    missing = [c for c in RATING_COLUMNS_REQUIRED if c not in ratings.columns]
    if missing:
        raise ValueError(f"Ratings are missing columns: {', '.join(missing)}")


def _ratio(numerator, denominator) -> Optional[float]:
    return float(numerator) / float(denominator) if denominator > 0 else None


def default_rating_as_of(ratings: pd.DataFrame) -> Optional[int]:
    """UTC midnight after the latest rating's day, in milliseconds."""
    if ratings.empty:
        return None
    latest = int(ratings["timestamp"].max())
    return (latest // DAY_MS + 1) * DAY_MS


# ------------------------------------------------------------------
# Funnel rules
# ------------------------------------------------------------------

def _funnel_suggestions(events: pd.DataFrame) -> list[dict]:
    funnel = product_funnel(events)
    if funnel.empty:
        return []

    store_view_to_cart = _ratio(funnel["addtocarts"].sum(), funnel["views"].sum())
    store_cart_to_purchase = _ratio(funnel["purchases"].sum(), funnel["addtocarts"].sum())

    suggestions = []
    for row in funnel.itertuples(index=False):
        itemid = int(row.itemid)
        views, carts, purchases = int(row.views), int(row.addtocarts), int(row.purchases)

        if (
            store_view_to_cart is not None
            and views >= MIN_VIEWS
            and carts / views < RATE_RATIO * store_view_to_cart
        ):
            rate = carts / views
            suggestions.append({
                "itemid": itemid,
                "rule": "low_view_to_cart",
                "message": (
                    f"Viewed {views:,} times but added to cart {rate:.1%} of the time; "
                    f"the store average is {store_view_to_cart:.1%}. "
                    "Review the product page to see what stops shoppers adding it to the cart."
                ),
                "evidence": {
                    "views": views,
                    "addtocarts": carts,
                    "view_to_cart_rate": rate,
                    "store_view_to_cart_rate": store_view_to_cart,
                },
            })

        if (
            store_cart_to_purchase is not None
            and carts >= MIN_CARTS
            and purchases / carts < RATE_RATIO * store_cart_to_purchase
        ):
            rate = purchases / carts
            suggestions.append({
                "itemid": itemid,
                "rule": "low_cart_to_purchase",
                "message": (
                    f"Added to cart {carts:,} times but bought {rate:.1%} of the time; "
                    f"the store average is {store_cart_to_purchase:.1%}. "
                    "Look at what happens between the cart and checkout for this product."
                ),
                "evidence": {
                    "addtocarts": carts,
                    "purchases": purchases,
                    "cart_to_purchase_rate": rate,
                    "store_cart_to_purchase_rate": store_cart_to_purchase,
                },
            })

    return suggestions


# ------------------------------------------------------------------
# Rating rules
# ------------------------------------------------------------------

def _rating_suggestions(ratings: pd.DataFrame, as_of=None) -> list[dict]:
    if ratings.empty:
        return []

    stars = ratings["stars"].astype("float64")
    items = ratings["itemid"].astype("int64")
    timestamps = ratings["timestamp"].astype("int64")
    store_average = float(stars.mean())

    suggestions = []

    # Low average rating.
    by_item = stars.groupby(items.values).agg(["mean", "size"])
    for itemid, row in by_item.iterrows():
        count, average = int(row["size"]), float(row["mean"])
        if count >= MIN_RATINGS and average <= LOW_RATING:
            suggestions.append({
                "itemid": int(itemid),
                "rule": "low_rating",
                "message": (
                    f"Rated {average:.1f} stars on average from {count:,} ratings; "
                    f"the store average is {store_average:.1f}. "
                    "Read its low-star reviews to find the common complaint."
                ),
                "evidence": {
                    "average_rating": average,
                    "rating_count": count,
                    "store_average_rating": store_average,
                },
            })

    # Falling rating: the last RECENT_DAYS before as_of against everything earlier.
    end_ms = to_epoch_ms(as_of) if as_of is not None else default_rating_as_of(ratings)
    cut_ms = end_ms - RECENT_DAYS * DAY_MS
    before_end = timestamps < end_ms
    recent_mask = before_end & (timestamps >= cut_ms)
    earlier_mask = timestamps < cut_ms

    recent = stars[recent_mask].groupby(items[recent_mask].values).agg(["mean", "size"])
    earlier = stars[earlier_mask].groupby(items[earlier_mask].values).agg(["mean", "size"])

    for itemid in sorted(set(recent.index) & set(earlier.index)):
        recent_count = int(recent.loc[itemid, "size"])
        earlier_count = int(earlier.loc[itemid, "size"])
        recent_average = float(recent.loc[itemid, "mean"])
        earlier_average = float(earlier.loc[itemid, "mean"])
        if (
            recent_count >= MIN_RATINGS
            and earlier_count >= MIN_RATINGS
            and earlier_average - recent_average >= MIN_RATING_DROP
        ):
            suggestions.append({
                "itemid": int(itemid),
                "rule": "falling_rating",
                "message": (
                    f"Average rating fell from {earlier_average:.1f} ({earlier_count:,} ratings) "
                    f"to {recent_average:.1f} ({recent_count:,} ratings) "
                    f"in the last {RECENT_DAYS} days. "
                    "Check what changed recently for this product."
                ),
                "evidence": {
                    "earlier_average": earlier_average,
                    "earlier_count": earlier_count,
                    "recent_average": recent_average,
                    "recent_count": recent_count,
                    "recent_days": RECENT_DAYS,
                },
            })

    return suggestions


# ------------------------------------------------------------------
# Public functions
# ------------------------------------------------------------------

def store_suggestions(events: pd.DataFrame, ratings: pd.DataFrame, as_of=None) -> list[dict]:
    """Suggestions for every product, ordered by itemid and then by rule."""
    _check_ratings(ratings)
    suggestions = _funnel_suggestions(events) + _rating_suggestions(ratings, as_of)
    order = {rule: index for index, rule in enumerate(RULES)}
    return sorted(suggestions, key=lambda s: (s["itemid"], order[s["rule"]]))


def product_suggestions(
    events: pd.DataFrame,
    ratings: pd.DataFrame,
    itemid: int,
    as_of=None,
) -> list[dict]:
    """Suggestions for one product; [] when there is nothing to flag."""
    return [
        suggestion
        for suggestion in store_suggestions(events, ratings, as_of)
        if suggestion["itemid"] == int(itemid)
    ]
