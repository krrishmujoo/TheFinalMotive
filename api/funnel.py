"""Product-funnel endpoints for store owners."""

from __future__ import annotations

import os
from datetime import datetime, timezone
from pathlib import Path
from typing import Literal, Optional

import pandas as pd
from fastapi import APIRouter, Depends, HTTPException, Query

import api.events as events_api
from api.stores import require_store
from src.funnel import (
    default_as_of,
    funnel_records,
    product_funnel,
    to_epoch_ms,
    trend_records,
    weekly_change,
)
from src.store_data import STORE_DIRS, TABLE_FILES, read_events


EVENTS_PATH_ENV = "MOTIVE_EVENTS_PATH"
DEFAULT_EVENTS_PATH = STORE_DIRS["mock"] / TABLE_FILES["events"]

SortField = Literal[
    "views",
    "addtocarts",
    "purchases",
    "view_to_cart_rate",
    "cart_to_purchase_rate",
]

RATE_FIELDS = {"view_to_cart_rate", "cart_to_purchase_rate"}


router = APIRouter(prefix="/analytics", tags=["analytics"])


def known_items(store: str = "mock") -> set[int]:
    """Item IDs in the store's catalog (empty if it has none)."""
    path = STORE_DIRS[store] / TABLE_FILES["products"]
    if not path.is_file():
        return set()
    return {int(i) for i in pd.read_csv(path, usecols=["itemid"])["itemid"]}


def get_events(store: str = Depends(require_store)) -> pd.DataFrame:
    """The store's events: its event data plus events received through POST /events.

    MOTIVE_EVENTS_PATH, when set, names one CSV to read instead (no received
    events are added). Everything is read through src.store_data.read_events,
    the same reader the pipeline uses. An event that exactly repeats one
    already in the store's data counts once, as POST /events does.
    """
    override = os.getenv(EVENTS_PATH_ENV)
    path = Path(override or STORE_DIRS[store] / TABLE_FILES["events"])

    if not path.is_file():
        raise HTTPException(status_code=503, detail="No event data loaded.")

    try:
        events = read_events(path)
        if override:
            return events
        received = events_api.event_store.read(store)
    except ValueError as exc:
        raise HTTPException(
            status_code=503,
            detail="Event data is not in the standard event format.",
        ) from exc

    if received.empty:
        return events
    combined = pd.concat([events, received], ignore_index=True)
    combined = combined.drop_duplicates(ignore_index=True)
    return combined.sort_values("timestamp", kind="stable", ignore_index=True)


def _funnel_or_400(events, start, end, itemids=None) -> pd.DataFrame:
    try:
        return product_funnel(events, start=start, end=end, itemids=itemids)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.get("/products/funnel")
def top_products_funnel(
    order: Literal["top", "bottom"] = "top",
    n: int = Query(10, ge=1, le=100),
    sort_by: SortField = "views",
    start: Optional[datetime] = None,
    end: Optional[datetime] = None,
    events: pd.DataFrame = Depends(get_events),
):
    funnel = _funnel_or_400(events, start, end)

    if sort_by in RATE_FIELDS:
        funnel = funnel[funnel[sort_by].notna()]

    funnel = funnel.sort_values(
        [sort_by, "itemid"],
        ascending=[order == "bottom", True],
        kind="mergesort",
    ).head(n)

    return {
        "order": order,
        "sort_by": sort_by,
        "products": funnel_records(funnel),
    }


@router.get("/products/{itemid}/funnel")
def single_product_funnel(
    itemid: int,
    start: Optional[datetime] = None,
    end: Optional[datetime] = None,
    events: pd.DataFrame = Depends(get_events),
    store: str = Depends(require_store),
):
    if itemid not in known_items(store) and not (events["itemid"] == itemid).any():
        raise HTTPException(status_code=404, detail=f"Unknown product: {itemid}")
    funnel = _funnel_or_400(events, start, end, itemids=[itemid])
    return funnel_records(funnel)[0]


@router.get("/products/trends")
def product_trends(
    direction: Literal["rising", "falling"] = "rising",
    metric: Literal["views", "addtocarts", "purchases"] = "views",
    n: int = Query(10, ge=1, le=100),
    as_of: Optional[datetime] = None,
    min_events: int = Query(5, ge=1),
    threshold: float = Query(0.2, gt=0),
    events: pd.DataFrame = Depends(get_events),
):
    as_of_ms = to_epoch_ms(as_of) if as_of is not None else default_as_of(events)

    trends = weekly_change(
        events,
        as_of=as_of_ms,
        metric=metric,
        min_events=min_events,
        threshold=threshold,
    )

    if direction == "rising":
        trends = trends[trends["trend"].isin(["rising", "new"])]
        trends = trends.sort_values(
            ["change", "itemid"], ascending=[False, True], kind="mergesort"
        )
    else:
        trends = trends[trends["trend"] == "falling"]
        trends = trends.sort_values(
            ["change", "itemid"], ascending=[True, True], kind="mergesort"
        )

    as_of_text = None
    if as_of_ms is not None:
        as_of_text = (
            datetime.fromtimestamp(as_of_ms / 1000, tz=timezone.utc)
            .strftime("%Y-%m-%dT%H:%M:%SZ")
        )

    return {
        "as_of": as_of_text,
        "metric": metric,
        "direction": direction,
        "products": trend_records(trends.head(n)),
    }
