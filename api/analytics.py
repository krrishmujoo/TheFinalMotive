"""Store-owner analytics endpoints (S2-03).

    GET /analytics/{store}/products/funnel?by=purchases&order=top&n=10&start=&end=
    GET /analytics/{store}/products/{itemid}/funnel?start=&end=

Dates are ISO dates or datetimes in UTC; start is inclusive, end exclusive.
"""

from __future__ import annotations

from functools import lru_cache
from typing import Literal, Optional

from fastapi import APIRouter, Depends, HTTPException, Query

from src.analytics.funnel import SORTABLE, funnel_records, product_funnel, rank_products
from src.store_data import STORE_DIRS, StoreData, load_store

router = APIRouter(prefix="/analytics", tags=["analytics"])


@lru_cache(maxsize=None)
def _load(store: str) -> StoreData:
    return load_store(store)


def store_data(store: str) -> StoreData:
    """The store's validated data. Tests replace this through dependency_overrides."""
    if store not in STORE_DIRS:
        raise HTTPException(status_code=404, detail=f"Unknown store: {store}")
    return _load(store)


def _funnel(data: StoreData, start, end):
    try:
        return product_funnel(data.events, start=start, end=end,
                              itemids=data.products["itemid"])
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.get("/{store}/products/funnel")
def top_products(
    store: str,
    by: Literal[SORTABLE] = "purchases",
    order: Literal["top", "bottom"] = "top",
    n: int = Query(10, ge=1, le=500),
    start: Optional[str] = None,
    end: Optional[str] = None,
    data: StoreData = Depends(store_data),
):
    funnel = _funnel(data, start, end)
    ranked = rank_products(funnel, by=by, order=order, n=n)
    return {
        "store": store,
        "by": by,
        "order": order,
        "start": start,
        "end": end,
        "products": funnel_records(ranked),
    }


@router.get("/{store}/products/{itemid}/funnel")
def one_product(
    store: str,
    itemid: int,
    start: Optional[str] = None,
    end: Optional[str] = None,
    data: StoreData = Depends(store_data),
):
    if itemid not in set(data.products["itemid"]):
        raise HTTPException(status_code=404, detail=f"Unknown product: {itemid}")
    funnel = _funnel(data, start, end)
    row = funnel[funnel["itemid"] == itemid]
    return {"store": store, "start": start, "end": end, **funnel_records(row)[0]}
