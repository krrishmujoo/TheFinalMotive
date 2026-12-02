"""Store endpoints for the owner dashboard (S3-03).

    GET /stores/current   with header X-Motive-Key: <store key>
"""

from __future__ import annotations

from typing import Optional

from fastapi import APIRouter, Header, HTTPException

from src.stores import KEY_HEADER, store_for_key

router = APIRouter(prefix="/stores", tags=["stores"])


@router.get("/current")
def current_store(key: Optional[str] = Header(None, alias=KEY_HEADER)):
    store = store_for_key(key)
    if store is None:
        raise HTTPException(status_code=401, detail="Unknown store key.")
    return {"store": store}
