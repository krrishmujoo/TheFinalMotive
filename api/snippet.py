"""The snippet and the recommendations it shows (S3-01).

    GET /snippet.js                       the script stores load (snippet/snippet.js)
    GET /snippet/recommendations?visitorid=939872&itemid=461686&k=4   (header X-Motive-Key)

The store comes from the X-Motive-Key header (src/stores.py).
"""

from __future__ import annotations

from pathlib import Path
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query

from api.stores import require_store
from fastapi.responses import FileResponse

from src.snippet_service import DEFAULT_K, MAX_K, known_store, snippet_recommendations

PROJECT_ROOT = Path(__file__).resolve().parents[1]
SNIPPET_PATH = PROJECT_ROOT / "snippet" / "snippet.js"

router = APIRouter(tags=["snippet"])


@router.get("/snippet.js", include_in_schema=False)
def snippet_js():
    return FileResponse(
        SNIPPET_PATH,
        media_type="application/javascript",
        headers={"Cache-Control": "no-cache"},
    )


@router.get("/snippet/recommendations")
def recommendations(
    store: str = Depends(require_store),
    visitorid: int = Query(..., ge=0, description="Shopper ID from the page or guest cookie"),
    itemid: Optional[int] = Query(None, ge=0, description="Product on the page, if any"),
    k: int = Query(DEFAULT_K, ge=1, le=MAX_K),
):
    if not known_store(store):
        raise HTTPException(status_code=404, detail=f"No recommendations set up for store: {store}")
    try:
        return snippet_recommendations(store, visitorid, itemid=itemid, k=k)
    except Exception as exc:  # the snippet leaves the page unchanged on any error
        raise HTTPException(status_code=500, detail=f"Recommendations failed: {exc}") from exc
