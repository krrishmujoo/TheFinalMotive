"""Receive views, add-to-carts and purchases from a store's site (S2-04).

    POST /events?store=mock
    body: one event object, or a list of them, in the standard event format
          {"timestamp", "visitorid", "event", "itemid"[, "transactionid"]}

Response: how many events were received, accepted, dropped as duplicates,
and the index and reason of each rejected one. Rejected events are not
stored; the rest of the batch still is.

Which store sends an event is a query parameter for now; store API keys
replace it in Sprint 3 (Stores-and-hosting).
"""

from __future__ import annotations

from functools import lru_cache
from typing import Any, Union

from fastapi import APIRouter, Body, HTTPException, Query

from src.event_store import EventStore
from src.store_data import STORE_DIRS

router = APIRouter(tags=["events"])

MAX_BATCH = 10_000


@lru_cache(maxsize=None)
def event_store(store: str) -> EventStore:
    from api.analytics import base_store_data

    data = base_store_data(store)
    return EventStore(store, catalog=data.products["itemid"], existing=data.events)


def reset_event_stores() -> None:
    """Forget open event stores (used when MOTIVE_EVENTS_DIR changes)."""
    event_store.cache_clear()


@router.post("/events")
def receive_events(
    store: str = Query(..., description="Which store the events come from"),
    payload: Union[list[Any], dict[str, Any]] = Body(...),
):
    if store not in STORE_DIRS:
        raise HTTPException(status_code=404, detail=f"Unknown store: {store}")

    events = payload if isinstance(payload, list) else [payload]
    if len(events) > MAX_BATCH:
        raise HTTPException(status_code=413, detail=f"At most {MAX_BATCH} events per request")

    result = event_store(store).add(events)
    return {"store": store, **result.as_dict()}
