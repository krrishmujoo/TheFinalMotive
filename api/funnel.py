"""Product-funnel endpoints for store owners."""

from __future__ import annotations

import os
from datetime import datetime
from pathlib import Path
from typing import Literal, Optional

import pandas as pd
from fastapi import APIRouter, Depends, HTTPException, Query

from src.funnel import funnel_records, product_funnel


PROJECT_ROOT = Path(__file__).resolve().parent.parent

EVENTS_PATH_ENV = "MOTIVE_EVENTS_PATH"
DEFAULT_EVENTS_PATH = PROJECT_ROOT / "data" / "events.csv"

SortField = Literal[
    "views",
    "addtocarts",
    "purchases",
    "view_to_cart_rate",
    "cart_to_purchase_rate",
]

RATE_FIELDS = {"view_to_cart_rate", "cart_to_purchase_rate"}


router = APIRouter(prefix="/analytics", tags=["analytics"])


def get_events() -> pd.DataFrame:
    """Store events from the CSV named by MOTIVE_EVENTS_PATH."""
    path = Path(os.getenv(EVENTS_PATH_ENV) or DEFAULT_EVENTS_PATH)

    if not path.is_file():
        raise HTTPException(status_code=503, detail="No event data loaded.")

    return pd.read_csv(path)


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
):
    funnel = _funnel_or_400(events, start, end, itemids=[itemid])
    return funnel_records(funnel)[0]
