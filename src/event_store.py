"""Events received from a store's site, kept per store (S2-04).

POST /events hands each batch to EventStore.add(). Every event is checked
against the standard event format (src/snippet_contract.py) and the store's
catalog, exact repeats of an event the store already has are dropped, and the
rest are appended to that store's received-events CSV in the pipeline's
column order. read_events() in src/store_data.py reads that file the same way
it reads the mock data, so the pipeline and the analytics see received events
and mock events identically.

Received events live under var/stores/<store>/events.csv (not committed).
Set MOTIVE_EVENTS_DIR to keep them somewhere else.
"""

from __future__ import annotations

import os
import threading
from dataclasses import dataclass, field
from pathlib import Path
from typing import Iterable, Optional

import pandas as pd

from src.snippet_contract import EVENT_COLUMNS, event_to_row, parse_event
from src.store_data import PROJECT_ROOT, StoreData, events_frame, read_events

EVENTS_DIR_ENV = "MOTIVE_EVENTS_DIR"
DEFAULT_EVENTS_DIR = PROJECT_ROOT / "var" / "stores"


def events_root() -> Path:
    return Path(os.environ.get(EVENTS_DIR_ENV) or DEFAULT_EVENTS_DIR)


def received_events_path(store: str, root: Optional[Path] = None) -> Path:
    return Path(root or events_root()) / store / "events.csv"


def _key(row: dict) -> tuple:
    return tuple(
        None if pd.isna(row[c]) else int(row[c]) if c != "event" else row[c]
        for c in EVENT_COLUMNS
    )


@dataclass
class AddResult:
    received: int = 0
    accepted: int = 0
    duplicates: int = 0
    rejected: list = field(default_factory=list)  # [{"index", "reason"}]

    def as_dict(self) -> dict:
        return {
            "received": self.received,
            "accepted": self.accepted,
            "duplicates": self.duplicates,
            "rejected": self.rejected,
        }


class EventStore:
    """One store's received events, with duplicate checking."""

    def __init__(self, store: str, catalog: Iterable[int], existing: pd.DataFrame,
                 root: Optional[Path] = None):
        self.store = store
        self.catalog = {int(i) for i in catalog}
        self.path = received_events_path(store, root)
        self._lock = threading.Lock()
        self._seen = {_key(row) for row in existing.to_dict(orient="records")}
        for row in self.received().to_dict(orient="records"):
            self._seen.add(_key(row))

    def received(self) -> pd.DataFrame:
        if not self.path.exists():
            return events_frame([])
        return read_events(self.path)

    def add(self, payloads: list) -> AddResult:
        result = AddResult(received=len(payloads))
        rows = []
        with self._lock:
            for index, payload in enumerate(payloads):
                try:
                    event = parse_event(payload)
                except ValueError as exc:
                    result.rejected.append({"index": index, "reason": str(exc).splitlines()[0]})
                    continue
                if event.itemid not in self.catalog:
                    result.rejected.append({"index": index, "reason": f"unknown product {event.itemid}"})
                    continue
                row = event_to_row(event)
                key = _key(row)
                if key in self._seen:
                    result.duplicates += 1
                    continue
                self._seen.add(key)
                rows.append(row)

            if rows:
                self.path.parent.mkdir(parents=True, exist_ok=True)
                frame = events_frame(rows)
                frame.to_csv(self.path, mode="a", index=False,
                             header=not self.path.exists())
            result.accepted = len(rows)
        return result


def with_received(data: StoreData, received: pd.DataFrame) -> StoreData:
    """The store's data with received events added after its own."""
    if received.empty:
        return data
    events = pd.concat([data.events, received], ignore_index=True)
    return StoreData(
        products=data.products,
        events=events_frame(events.to_dict(orient="records")),
        ratings=data.ratings,
        reviews=data.reviews,
        rejected=list(data.rejected),
    )
