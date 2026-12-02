"""Store endpoints for the owner dashboard (S3-03).

    GET /stores/current   with header X-Motive-Key: <store key>
"""

from __future__ import annotations

from typing import Optional

from fastapi import APIRouter, Depends, Header, HTTPException

from src.stores import KEY_HEADER, store_for_key

router = APIRouter(prefix="/stores", tags=["stores"])


def require_store(key: Optional[str] = Header(None, alias=KEY_HEADER)) -> str:
    """The store named by the request's store key; 401 without a valid one.

    Every store endpoint depends on this, so each request only ever reads or
    writes the data of the one store its key belongs to.
    """
    store = store_for_key(key)
    if store is None:
        raise HTTPException(status_code=401, detail="Unknown store key.")
    return store


@router.get("/current")
def current_store(store: str = Depends(require_store)):
    return {"store": store}
