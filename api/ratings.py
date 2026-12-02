"""Ratings endpoints for store owners (Ratings-summary over the API).

    GET /analytics/ratings                          every rated product's summary
    GET /analytics/products/{itemid}/ratings        one product's summary
    GET /analytics/ratings/trend?start=&end=        rating count and average per period
    GET /analytics/products/{itemid}/rating-trend   the same for one product

Dates are ISO dates or datetimes (UTC when no zone is given) or milliseconds
since the Unix epoch. The range is start inclusive, end exclusive.
"""

from __future__ import annotations

import math
from typing import Optional

import pandas as pd
from fastapi import APIRouter, Depends, HTTPException, Query

from api.stores import require_store

from src.rating_trend import rating_trend
from src.ratings import ratings_summary
from src.store_data import STORE_DIRS, load_store

router = APIRouter(prefix="/analytics", tags=["ratings"])


def _store(store: str):
    if store not in STORE_DIRS:
        raise HTTPException(status_code=404, detail=f"Unknown store: {store}")
    return load_store(store)


def _bound(value: str):
    return int(value) if value.strip().isdigit() else value


def _records(frame: pd.DataFrame) -> list[dict]:
    records = []
    for row in frame.to_dict("records"):
        clean = {}
        for key, value in row.items():
            if isinstance(value, pd.Timestamp):
                value = value.isoformat()
            elif isinstance(value, float) and math.isnan(value):
                value = None
            elif hasattr(value, "item"):
                value = value.item()
            clean[key] = value
        records.append(clean)
    return records


def _known_product(data, itemid: int) -> None:
    if itemid not in set(int(i) for i in data.products["itemid"]):
        raise HTTPException(status_code=404, detail=f"Unknown product: {itemid}")


def _trend(data, start: str, end: str, period_days: int, itemids=None) -> list[dict]:
    try:
        frame = rating_trend(
            data.ratings, _bound(start), _bound(end), period_days=period_days, itemids=itemids
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return _records(frame)


@router.get("/ratings")
def all_ratings(
    store: str = Depends(require_store),
    include_unrated: bool = Query(False, description="Also list catalog products with no ratings"),
):
    data = _store(store)
    itemids = data.products["itemid"].tolist() if include_unrated else None
    return {"store": store, "products": _records(ratings_summary(data.ratings, data.reviews, itemids))}


@router.get("/products/{itemid}/ratings")
def product_ratings(itemid: int, store: str = Depends(require_store)):
    data = _store(store)
    _known_product(data, itemid)
    return _records(ratings_summary(data.ratings, data.reviews, itemids=[itemid]))[0]


@router.get("/ratings/trend")
def ratings_trend(
    start: str,
    end: str,
    period_days: int = Query(7, ge=1, le=366),
    store: str = Depends(require_store),
):
    data = _store(store)
    return {"store": store, "periods": _trend(data, start, end, period_days)}


@router.get("/products/{itemid}/rating-trend")
def product_rating_trend(
    itemid: int,
    start: str,
    end: str,
    period_days: int = Query(7, ge=1, le=366),
    store: str = Depends(require_store),
):
    data = _store(store)
    _known_product(data, itemid)
    return {"store": store, "itemid": itemid, "periods": _trend(data, start, end, period_days, [itemid])}
