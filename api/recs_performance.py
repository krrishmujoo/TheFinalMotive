"""Recommendation impressions and clicks (S4-02, Recs-performance).

    POST /events/recommendations?key=<store key>     the snippet's beacons
    GET  /analytics/recommendations/performance      header X-Motive-Key

The snippet reports with navigator.sendBeacon, which can't set headers, so
the POST also accepts the store key as a query parameter (the same key is
already public in the store's script tag) and a text/plain JSON body.
"""

from __future__ import annotations

import json
from datetime import datetime
from typing import Optional

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request

from api.stores import require_store
from src.recs_tracking import MAX_BATCH, RecsEventStore, recs_performance
from src.stores import KEY_HEADER, store_for_key

router = APIRouter(tags=["recommendations"])
recs_store = RecsEventStore()


@router.post("/events/recommendations")
async def receive_recs_events(
    request: Request,
    key: Optional[str] = Query(None, description="Store key (beacons can't send headers)"),
    header_key: Optional[str] = Header(None, alias=KEY_HEADER),
):
    store = store_for_key(header_key or key)
    if store is None:
        raise HTTPException(status_code=401, detail="Unknown store key.")

    try:
        payload = json.loads(await request.body())
    except (ValueError, UnicodeDecodeError) as exc:
        raise HTTPException(status_code=400, detail="Body must be JSON.") from exc

    events = payload if isinstance(payload, list) else [payload]
    if not events:
        raise HTTPException(status_code=400, detail="no events")
    if len(events) > MAX_BATCH:
        raise HTTPException(status_code=400, detail=f"at most {MAX_BATCH} events per request")

    result = recs_store.add(store, events)
    if result.errors:
        raise HTTPException(
            status_code=400,
            detail={"message": "events rejected; nothing was stored", "errors": result.errors},
        )
    return {"store": store, "accepted": result.accepted, "duplicates": result.duplicates}


@router.get("/analytics/recommendations/performance")
def recommendations_performance(
    store: str = Depends(require_store),
    start: Optional[datetime] = None,
    end: Optional[datetime] = None,
    n: int = Query(10, ge=1, le=100),
):
    try:
        return recs_performance(recs_store.read(store), start=start, end=end, n=n)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
