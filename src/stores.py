"""Which store a key belongs to (S3-03, Stores-and-hosting).

This is the only place Motive checks a store key.

Issued keys: `python -m scripts.issue_store_key --store mock` makes a random
key, prints it once, and saves only its SHA-256 hash in the keys file
(data/store_keys.json, or the file named by MOTIVE_STORE_KEYS_FILE). The file
is gitignored, so keys never reach the repository.

Development: while no keys file exists, a store's name is accepted as its key,
so the mock store, the dashboard and the tests work without setup. As soon as
a keys file exists, only issued keys are accepted. A hosted backend must have
one.
"""

from __future__ import annotations

import hashlib
import json
import os
import secrets
from pathlib import Path
from typing import Optional

from src.store_data import PROJECT_ROOT, STORE_DIRS

KEY_HEADER = "X-Motive-Key"
KEYS_FILE_ENV = "MOTIVE_STORE_KEYS_FILE"
DEFAULT_KEYS_FILE = PROJECT_ROOT / "data" / "store_keys.json"
KEY_PREFIX = "mk_"


def keys_file() -> Path:
    return Path(os.getenv(KEYS_FILE_ENV) or DEFAULT_KEYS_FILE)


def _hash(key: str) -> str:
    return hashlib.sha256(key.encode("utf-8")).hexdigest()


def _load(path: Path) -> dict[str, str]:
    """{sha256 of key: store}; an unreadable file accepts no keys at all."""
    try:
        data = json.loads(path.read_text())
    except (OSError, ValueError):
        return {}
    if not isinstance(data, dict):
        return {}
    return {str(h): str(s) for h, s in data.items() if s in STORE_DIRS}


def issued_keys_in_use() -> bool:
    return keys_file().exists()


def store_for_key(key: Optional[str]) -> Optional[str]:
    """The store a key belongs to, or None for a missing or unknown key."""
    if not isinstance(key, str) or not key:
        return None
    path = keys_file()
    if not path.exists():
        return key if key in STORE_DIRS else None
    return _load(path).get(_hash(key))


def issue_key(store: str, path: Optional[Path] = None) -> str:
    """Make a new key for a store, save its hash and return the key."""
    if store not in STORE_DIRS:
        raise KeyError(f"unknown store: {store!r}")
    path = Path(path or keys_file())
    keys = _load(path) if path.exists() else {}
    key = KEY_PREFIX + secrets.token_urlsafe(24)
    keys[_hash(key)] = store
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(keys, indent=2, sort_keys=True) + "\n")
    os.chmod(tmp, 0o600)
    tmp.replace(path)
    return key


def revoke_keys(store: str, path: Optional[Path] = None) -> int:
    """Remove every key of a store; returns how many were removed."""
    path = Path(path or keys_file())
    if not path.exists():
        return 0
    keys = _load(path)
    kept = {h: s for h, s in keys.items() if s != store}
    path.write_text(json.dumps(kept, indent=2, sort_keys=True) + "\n")
    return len(keys) - len(kept)
