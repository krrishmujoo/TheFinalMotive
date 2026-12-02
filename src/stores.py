"""Which store a key belongs to (S3-03).

This is the only place Motive checks a store key. Store API keys are not
issued yet (Stores-and-hosting), so for now a store's key is its store name,
the same way the snippet names its store (S3-01). Real keys replace the body
of store_for_key; callers don't change.
"""

from __future__ import annotations

from typing import Optional

from src.store_data import STORE_DIRS

KEY_HEADER = "X-Motive-Key"


def store_for_key(key: Optional[str]) -> Optional[str]:
    """The store a key belongs to, or None for a missing or unknown key."""
    if not isinstance(key, str) or not key:
        return None
    return key if key in STORE_DIRS else None
