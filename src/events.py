"""Events received from stores through POST /events (S2, Track-what-shoppers-do).

Each store's received events are appended to one CSV in the standard event
format (src/snippet_contract.py), so they read through
src.store_data.read_events exactly like the mock data.

Rules, checked per request before anything is written:
- an event that doesn't match the standard format is rejected;
- an event for a product that isn't in the store's catalog is rejected;
- an event identical to one already stored, or repeated in the same
  request, is dropped as a duplicate.

A request with any rejected event writes nothing, so a store never ends up
with half of a batch.
"""

from __future__ import annotations

import csv
import threading
from dataclasses import dataclass, field
from pathlib import Path
from typing import Iterable, Optional

import pandas as pd

from src.snippet_contract import EVENT_COLUMNS, TrackedEvent, parse_event
from src.store_data import PROJECT_ROOT, STORE_DIRS, TABLE_FILES, events_frame, read_events

# Received events live apart from the committed mock data, one folder per store.
RECEIVED_ROOT = PROJECT_ROOT / "data" / "received"
RECEIVED_FILE = "events.csv"


def _event_key(event: TrackedEvent) -> tuple:
    return tuple(getattr(event, column) for column in EVENT_COLUMNS)


@dataclass
class EventResult:
    accepted: int = 0
    duplicates: int = 0
    errors: list[dict] = field(default_factory=list)


class EventStore:
    """Validates and stores events for the stores Motive knows."""

    def __init__(
        self,
        store_dirs: Optional[dict[str, Path]] = None,
        received_root: Path = RECEIVED_ROOT,
    ):
        self.store_dirs = dict(STORE_DIRS if store_dirs is None else store_dirs)
        self.received_root = Path(received_root)
        self._lock = threading.Lock()
        self._known_items: dict[str, set[int]] = {}
        self._seen: dict[str, set[tuple]] = {}

    # -- paths and lookups ---------------------------------------------

    def has_store(self, store: str) -> bool:
        return store in self.store_dirs

    def received_path(self, store: str) -> Path:
        return self.received_root / store / RECEIVED_FILE

    def _catalog(self, store: str) -> set[int]:
        if store not in self._known_items:
            products = pd.read_csv(self.store_dirs[store] / TABLE_FILES["products"])
            self._known_items[store] = {int(i) for i in products["itemid"]}
        return self._known_items[store]

    def _stored_keys(self, store: str) -> set[tuple]:
        if store not in self._seen:
            self._seen[store] = {
                _event_key(TrackedEvent(**{k: v for k, v in record.items() if not pd.isna(v)}))
                for record in self.read(store).astype(object).to_dict("records")
            }
        return self._seen[store]

    # -- receiving -----------------------------------------------------

    def add(self, store: str, payloads: Iterable) -> EventResult:
        if not self.has_store(store):
            raise KeyError(f"unknown store: {store!r}")

        result = EventResult()
        events: list[TrackedEvent] = []
        known = self._catalog(store)
        for index, payload in enumerate(payloads):
            try:
                event = parse_event(payload)
            except ValueError as exc:
                result.errors.append({"index": index, "reason": str(exc).splitlines()[0]})
                continue
            if event.itemid not in known:
                result.errors.append({"index": index, "reason": f"unknown product {event.itemid}"})
                continue
            events.append(event)

        if result.errors:
            return result

        with self._lock:
            seen = self._stored_keys(store)
            new_rows = []
            for event in events:
                key = _event_key(event)
                if key in seen:
                    result.duplicates += 1
                    continue
                seen.add(key)
                new_rows.append([getattr(event, c) for c in EVENT_COLUMNS])
            if new_rows:
                self._append(store, new_rows)
            result.accepted = len(new_rows)
        return result

    def _append(self, store: str, rows: list[list]) -> None:
        path = self.received_path(store)
        path.parent.mkdir(parents=True, exist_ok=True)
        new_file = not path.exists()
        with path.open("a", newline="") as handle:
            writer = csv.writer(handle)
            if new_file:
                writer.writerow(EVENT_COLUMNS)
            writer.writerows(["" if value is None else value for value in row] for row in rows)

    def read(self, store: str) -> pd.DataFrame:
        """A store's received events, read the same way as the mock data."""
        path = self.received_path(store)
        return read_events(path) if path.exists() else events_frame([])
