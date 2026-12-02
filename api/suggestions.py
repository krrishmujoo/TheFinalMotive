"""What-to-change endpoint: suggestions for a weak product."""

from __future__ import annotations

import os
from pathlib import Path

import pandas as pd
from fastapi import APIRouter, Depends, HTTPException

from api.funnel import get_events
from src.store_data import RATING_COLUMNS, STORE_DIRS, TABLE_FILES, validate_ratings
from src.suggestions import product_suggestions


RATINGS_PATH_ENV = "MOTIVE_RATINGS_PATH"
DEFAULT_RATINGS_PATH = STORE_DIRS["mock"] / TABLE_FILES["ratings"]

BAD_RATINGS = "Rating data is not in the store ratings format."


router = APIRouter(prefix="/analytics", tags=["analytics"])


def get_ratings() -> pd.DataFrame:
    """Store ratings from the CSV named by MOTIVE_RATINGS_PATH, validated."""
    path = Path(os.getenv(RATINGS_PATH_ENV) or DEFAULT_RATINGS_PATH)

    if not path.is_file():
        raise HTTPException(status_code=503, detail="No rating data loaded.")

    try:
        rows, rejected = validate_ratings(pd.read_csv(path))
    except ValueError as exc:
        raise HTTPException(status_code=503, detail=BAD_RATINGS) from exc

    if rejected:
        raise HTTPException(status_code=503, detail=BAD_RATINGS)

    return pd.DataFrame(rows, columns=list(RATING_COLUMNS))


@router.get("/products/{itemid}/suggestions")
def suggestions_for_product(
    itemid: int,
    events: pd.DataFrame = Depends(get_events),
    ratings: pd.DataFrame = Depends(get_ratings),
):
    return {
        "itemid": itemid,
        "suggestions": product_suggestions(events, ratings, itemid),
    }
