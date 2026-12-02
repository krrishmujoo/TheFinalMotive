"""What-to-change endpoints: suggestions and review complaints for a product."""

from __future__ import annotations

import os
from pathlib import Path

import pandas as pd
from fastapi import APIRouter, Depends, HTTPException, Query

from api.funnel import get_events
from api.stores import require_store
from src.complaints import product_complaints
from src.store_data import (
    RATING_COLUMNS,
    REVIEW_COLUMNS,
    STORE_DIRS,
    TABLE_FILES,
    validate_ratings,
    validate_reviews,
)
from src.suggestions import product_suggestions


RATINGS_PATH_ENV = "MOTIVE_RATINGS_PATH"
DEFAULT_RATINGS_PATH = STORE_DIRS["mock"] / TABLE_FILES["ratings"]

BAD_RATINGS = "Rating data is not in the store ratings format."

REVIEWS_PATH_ENV = "MOTIVE_REVIEWS_PATH"
DEFAULT_REVIEWS_PATH = STORE_DIRS["mock"] / TABLE_FILES["reviews"]

BAD_REVIEWS = "Review data is not in the store reviews format."


router = APIRouter(prefix="/analytics", tags=["analytics"])


def get_ratings(store: str = Depends(require_store)) -> pd.DataFrame:
    """Store ratings from the CSV named by MOTIVE_RATINGS_PATH, validated."""
    path = Path(os.getenv(RATINGS_PATH_ENV) or STORE_DIRS[store] / TABLE_FILES["ratings"])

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


def get_reviews(store: str = Depends(require_store)) -> pd.DataFrame:
    """Store reviews from the CSV named by MOTIVE_REVIEWS_PATH, validated."""
    path = Path(os.getenv(REVIEWS_PATH_ENV) or STORE_DIRS[store] / TABLE_FILES["reviews"])

    if not path.is_file():
        raise HTTPException(status_code=503, detail="No review data loaded.")

    try:
        rows, rejected = validate_reviews(pd.read_csv(path))
    except ValueError as exc:
        raise HTTPException(status_code=503, detail=BAD_REVIEWS) from exc

    if rejected:
        raise HTTPException(status_code=503, detail=BAD_REVIEWS)

    return pd.DataFrame(rows, columns=list(REVIEW_COLUMNS))


@router.get("/products/{itemid}/complaints")
def complaints_for_product(
    itemid: int,
    max_stars: int = Query(2, ge=1, le=4),
    reviews: pd.DataFrame = Depends(get_reviews),
):
    return product_complaints(reviews, itemid, max_stars=max_stars)
