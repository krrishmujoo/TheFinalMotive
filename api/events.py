"""POST /events: views, add-to-carts and purchases from a store's pages."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Body, HTTPException, Query

from src.events import EventStore

router = APIRouter()
event_store = EventStore()


@router.post("/events")
def receive_events(
    payload: Any = Body(..., description="One standard event, or a list of them."),
    store: str = Query("mock", description="The store the events come from."),
):
    if not event_store.has_store(store):
        raise HTTPException(status_code=404, detail=f"unknown store: {store}")

    events = payload if isinstance(payload, list) else [payload]
    if not events:
        raise HTTPException(status_code=400, detail="no events")

    result = event_store.add(store, events)
    if result.errors:
        raise HTTPException(
            status_code=400,
            detail={"message": "events rejected; nothing was stored", "errors": result.errors},
        )
    return {"store": store, "accepted": result.accepted, "duplicates": result.duplicates}
