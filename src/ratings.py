"""How shoppers judge each product: ratings and reviews per product (S2-05).

Ratings and reviews are the S1-06 tables from src/store_data.py. Every number
comes straight from those tables; nothing is estimated.
"""

from __future__ import annotations

from typing import Iterable, Optional

import numpy as np
import pandas as pd

from src.store_data import load_store

SUMMARY_COLUMNS = ("itemid", "average_rating", "rating_count", "review_count")


def _require(frame: pd.DataFrame, table: str, columns: Iterable[str]) -> None:
    missing = [c for c in columns if c not in frame.columns]
    if missing:
        raise ValueError(f"{table} is missing column(s): {', '.join(missing)}")


def _empty_summary() -> pd.DataFrame:
    return pd.DataFrame(
        {
            "itemid": pd.Series(dtype="int64"),
            "average_rating": pd.Series(dtype="float64"),
            "rating_count": pd.Series(dtype="int64"),
            "review_count": pd.Series(dtype="int64"),
        }
    )


def ratings_summary(
    ratings: pd.DataFrame,
    reviews: pd.DataFrame,
    itemids: Optional[Iterable[int]] = None,
) -> pd.DataFrame:
    """Average rating, rating count and review count for each product.

    Without itemids, every product with at least one rating or review gets a
    row. With itemids, exactly those products do. A product with no ratings
    has rating_count 0 and a NaN average_rating.
    """
    _require(ratings, "ratings", ("itemid", "stars"))
    _require(reviews, "reviews", ("itemid",))

    rating_items = ratings["itemid"].astype("int64")
    stars = ratings["stars"].astype("float64")
    by_item = stars.groupby(rating_items.values)
    average = by_item.mean()
    rating_count = by_item.size()
    review_count = reviews["itemid"].astype("int64").value_counts()

    if itemids is None:
        index = sorted(set(rating_count.index) | set(review_count.index))
    else:
        index = sorted({int(i) for i in itemids})

    if not index:
        return _empty_summary()

    result = pd.DataFrame({"itemid": np.asarray(index, dtype="int64")})
    result["average_rating"] = average.reindex(index).to_numpy(dtype="float64")
    result["rating_count"] = rating_count.reindex(index, fill_value=0).to_numpy(dtype="int64")
    result["review_count"] = review_count.reindex(index, fill_value=0).to_numpy(dtype="int64")
    return result[list(SUMMARY_COLUMNS)]


def store_ratings_summary(store: str = "mock", include_unrated: bool = False) -> pd.DataFrame:
    """ratings_summary for a store's accepted ratings and reviews.

    With include_unrated, every product in the store's catalog gets a row.
    """
    data = load_store(store)
    itemids = data.products["itemid"].tolist() if include_unrated else None
    return ratings_summary(data.ratings, data.reviews, itemids=itemids)
