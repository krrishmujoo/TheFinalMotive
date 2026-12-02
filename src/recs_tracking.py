"""When recommendations are shown and clicked (S4-02, Recs-performance).

The snippet reports an impression for every recommendation card it shows and
a click when a shopper clicks one. These reports are stored per store, apart
from the standard events, so they never reach the funnel or the pipeline.
Only observed impressions and clicks are reported; nothing here measures
sales caused by recommendations.
"""

from __future__ import annotations

import csv
import threading
from dataclasses import dataclass, field
from pathlib import Path
from typing import Iterable, Literal, Optional

import pandas as pd
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from src.funnel import filter_events
from src.snippet_contract import MAX_TIMESTAMP_MS, MIN_TIMESTAMP_MS
from src.store_data import PROJECT_ROOT, STORE_DIRS, TABLE_FILES

RECEIVED_ROOT = PROJECT_ROOT / "data" / "received"
RECS_FILE = "recs_events.csv"

RECS_COLUMNS = ("timestamp", "visitorid", "type", "itemid", "rank", "context_itemid")
RECS_TYPES = ("impression", "click")
MAX_BATCH = 50


class RecsEvent(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, frozen=True)

    timestamp: int = Field(ge=MIN_TIMESTAMP_MS, lt=MAX_TIMESTAMP_MS)
    visitorid: int = Field(ge=0)
    type: Literal["impression", "click"]
    itemid: int = Field(ge=0)
    rank: int = Field(ge=1)
    context_itemid: Optional[int] = Field(default=None, ge=0)


def parse_recs_event(payload) -> RecsEvent:
    """Validate one recommendation event; anything else is a ValueError."""
    if not isinstance(payload, dict):
        raise ValueError("a recommendation event must be a JSON object")
    try:
        return RecsEvent.model_validate(payload)
    except ValidationError as exc:
        first = exc.errors()[0]
        where = ".".join(map(str, first["loc"])) or "event"
        raise ValueError(f"{where}: {first['msg']}") from exc


def _key(event: RecsEvent) -> tuple:
    return tuple(getattr(event, column) for column in RECS_COLUMNS)


def empty_recs_frame() -> pd.DataFrame:
    return pd.DataFrame(
        {
            "timestamp": pd.Series(dtype="int64"),
            "visitorid": pd.Series(dtype="int64"),
            "type": pd.Series(dtype="object"),
            "itemid": pd.Series(dtype="int64"),
            "rank": pd.Series(dtype="int64"),
            "context_itemid": pd.Series(dtype="Int64"),
        }
    )


@dataclass
class RecsResult:
    accepted: int = 0
    duplicates: int = 0
    errors: list[dict] = field(default_factory=list)


class RecsEventStore:
    """Validates and stores impressions and clicks for the stores Motive knows."""

    def __init__(
        self,
        store_dirs: Optional[dict[str, Path]] = None,
        received_root: Path = RECEIVED_ROOT,
    ):
        self.store_dirs = dict(STORE_DIRS if store_dirs is None else store_dirs)
        self.received_root = Path(received_root)
        self._lock = threading.Lock()
        self._catalogs: dict[str, set[int]] = {}
        self._seen: dict[str, set[tuple]] = {}

    def path(self, store: str) -> Path:
        return self.received_root / store / RECS_FILE

    def _catalog(self, store: str) -> set[int]:
        if store not in self._catalogs:
            products = pd.read_csv(self.store_dirs[store] / TABLE_FILES["products"], usecols=["itemid"])
            self._catalogs[store] = {int(i) for i in products["itemid"]}
        return self._catalogs[store]

    def _stored_keys(self, store: str) -> set[tuple]:
        if store not in self._seen:
            frame = self.read(store)
            self._seen[store] = {
                tuple(None if pd.isna(v) else int(v) if c != "type" else v for c, v in zip(RECS_COLUMNS, row))
                for row in frame[list(RECS_COLUMNS)].astype(object).itertuples(index=False)
            }
        return self._seen[store]

    def add(self, store: str, payloads: Iterable) -> RecsResult:
        if store not in self.store_dirs:
            raise KeyError(f"unknown store: {store!r}")

        result = RecsResult()
        events: list[RecsEvent] = []
        known = self._catalog(store)
        for index, payload in enumerate(payloads):
            try:
                event = parse_recs_event(payload)
            except ValueError as exc:
                result.errors.append({"index": index, "reason": str(exc)})
                continue
            if event.itemid not in known:
                result.errors.append({"index": index, "reason": f"unknown product {event.itemid}"})
                continue
            if event.context_itemid is not None and event.context_itemid not in known:
                result.errors.append(
                    {"index": index, "reason": f"unknown context product {event.context_itemid}"}
                )
                continue
            events.append(event)

        if result.errors:
            return result

        with self._lock:
            seen = self._stored_keys(store)
            rows = []
            for event in events:
                key = _key(event)
                if key in seen:
                    result.duplicates += 1
                    continue
                seen.add(key)
                rows.append(["" if value is None else value for value in key])
            if rows:
                self._append(store, rows)
            result.accepted = len(rows)
        return result

    def _append(self, store: str, rows: list[list]) -> None:
        path = self.path(store)
        path.parent.mkdir(parents=True, exist_ok=True)
        new_file = not path.exists()
        with path.open("a", newline="") as handle:
            writer = csv.writer(handle)
            if new_file:
                writer.writerow(RECS_COLUMNS)
            writer.writerows(rows)

    def read(self, store: str) -> pd.DataFrame:
        path = self.path(store)
        if not path.exists():
            return empty_recs_frame()
        frame = pd.read_csv(path)
        for column in ("timestamp", "visitorid", "itemid", "rank"):
            frame[column] = frame[column].astype("int64")
        frame["context_itemid"] = frame["context_itemid"].astype("Int64")
        frame["type"] = frame["type"].astype(str)
        return frame[list(RECS_COLUMNS)]


def _ctr(clicks: int, impressions: int) -> Optional[float]:
    return clicks / impressions if impressions > 0 else None


def recs_performance(events: pd.DataFrame, start=None, end=None, n: int = 10) -> dict:
    """Observed impressions, clicks and click-through rate, overall and per product."""
    if n < 1:
        raise ValueError("n must be at least 1.")

    # filter_events checks the time bounds; it needs an "event" column.
    framed = events.assign(event=events["type"]) if "type" in events.columns else events
    in_range = filter_events(framed, start, end)

    impressions = in_range[in_range["type"] == "impression"]["itemid"].value_counts()
    clicks = in_range[in_range["type"] == "click"]["itemid"].value_counts()

    total_impressions = int(impressions.sum())
    total_clicks = int(clicks.sum())

    items = sorted(set(impressions.index) | set(clicks.index))
    products = [
        {
            "itemid": int(itemid),
            "impressions": int(impressions.get(itemid, 0)),
            "clicks": int(clicks.get(itemid, 0)),
            "click_through_rate": _ctr(int(clicks.get(itemid, 0)), int(impressions.get(itemid, 0))),
        }
        for itemid in items
    ]
    products.sort(key=lambda p: (-p["impressions"], p["itemid"]))

    return {
        "impressions": total_impressions,
        "clicks": total_clicks,
        "click_through_rate": _ctr(total_clicks, total_impressions),
        "products": products[:n],
    }
