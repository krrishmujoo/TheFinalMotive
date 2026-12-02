"""A store's own data in Motive: products, events, ratings and reviews (S1-06).

Every table is keyed by Retailrocket item and visitor IDs, so a store's data
lines up with the IDs the ML pipeline trains on. Events use the standard event
format from the snippet contract (src/snippet_contract.py).

Loading always validates. Rows that break a rule are rejected, not fixed, and
each rejection is reported with its table, row number and reason:
- events, ratings and reviews for a product the store doesn't sell
- events that don't match the standard format
- stars outside 1 to 5
- duplicate rows (a repeated event, a second rating or review of the same
  product by the same shopper, a repeated product or review ID)
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Iterable, Optional

import pandas as pd
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from src.snippet_contract import (
    EVENT_COLUMNS,
    MAX_TIMESTAMP_MS,
    MIN_TIMESTAMP_MS,
    parse_event,
)

PROJECT_ROOT = Path(__file__).resolve().parents[1]

# ------------------------------------------------------------------
# Stores
# ------------------------------------------------------------------

# Where each store's data lives. The mock store is the only one until
# per-store data arrives in Sprint 3 (Stores-and-hosting).
STORE_DIRS = {
    "mock": PROJECT_ROOT / "data" / "mock",
}


def store_dir(store: str) -> Path:
    try:
        return STORE_DIRS[store]
    except KeyError:
        raise KeyError(f"unknown store: {store!r}") from None


# ------------------------------------------------------------------
# Tables
# ------------------------------------------------------------------

PRODUCT_COLUMNS = ("itemid", "name", "category", "price", "stock", "image")
RATING_COLUMNS = ("timestamp", "visitorid", "itemid", "stars")
REVIEW_COLUMNS = ("review_id", "timestamp", "visitorid", "itemid", "stars", "text")

TABLE_FILES = {
    "products": "products.csv",
    "events": "events.csv",
    "ratings": "ratings.csv",
    "reviews": "reviews.csv",
}

MIN_STARS = 1
MAX_STARS = 5


class Product(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, frozen=True)

    itemid: int = Field(ge=0)
    name: str = Field(min_length=1)
    category: str = Field(min_length=1)
    price: float = Field(ge=0)
    stock: int = Field(ge=0)
    image: str = Field(min_length=1)


class Rating(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, frozen=True)

    timestamp: int = Field(ge=MIN_TIMESTAMP_MS, lt=MAX_TIMESTAMP_MS)
    visitorid: int = Field(ge=0)
    itemid: int = Field(ge=0)
    stars: int = Field(ge=MIN_STARS, le=MAX_STARS)


class Review(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, frozen=True)

    review_id: int = Field(ge=0)
    timestamp: int = Field(ge=MIN_TIMESTAMP_MS, lt=MAX_TIMESTAMP_MS)
    visitorid: int = Field(ge=0)
    itemid: int = Field(ge=0)
    stars: int = Field(ge=MIN_STARS, le=MAX_STARS)
    text: str = Field(min_length=1)


# ------------------------------------------------------------------
# Results
# ------------------------------------------------------------------

@dataclass
class Rejection:
    table: str
    row: int  # position in the input, starting at 0
    reason: str


@dataclass
class StoreData:
    products: pd.DataFrame
    events: pd.DataFrame
    ratings: pd.DataFrame
    reviews: pd.DataFrame
    rejected: list[Rejection] = field(default_factory=list)

    def rejected_frame(self) -> pd.DataFrame:
        return pd.DataFrame(
            [vars(r) for r in self.rejected],
            columns=["table", "row", "reason"],
        )


# ------------------------------------------------------------------
# Reading
# ------------------------------------------------------------------

def _records(frame: pd.DataFrame, columns: Iterable[str]) -> list[dict]:
    """Rows as plain Python values, with missing values as None."""
    frame = frame.astype(object).where(frame.notna(), None)
    records = []
    for row in frame.to_dict(orient="records"):
        clean = {}
        for key, value in row.items():
            # CSV readers turn whole-number columns with gaps into floats.
            if isinstance(value, float) and value.is_integer() and key != "price":
                value = int(value)
            if key == "price" and isinstance(value, int):
                value = float(value)
            clean[key] = value
        records.append(clean)
    return records


def _frame(rows: list[dict], columns: Iterable[str]) -> pd.DataFrame:
    return pd.DataFrame(rows, columns=list(columns))


def events_frame(rows: list[dict]) -> pd.DataFrame:
    """Accepted events in the pipeline's column order and types."""
    frame = _frame(rows, EVENT_COLUMNS)
    for column in ("timestamp", "visitorid", "itemid"):
        frame[column] = frame[column].astype("int64")
    frame["event"] = frame["event"].astype(str)
    frame["transactionid"] = frame["transactionid"].astype("Int64")
    return frame


def read_events(path: Path) -> pd.DataFrame:
    """Read an events CSV written in the standard event format.

    The pipeline and the analytics both read events through this function, so
    events from the mock data and events received through POST /events read
    the same.
    """
    raw = pd.read_csv(path)
    rows, rejected = validate_events(raw)
    if rejected:
        first = rejected[0]
        raise ValueError(
            f"{path}: {len(rejected)} events don't match the standard format "
            f"(first: row {first.row}, {first.reason})"
        )
    return events_frame(rows)


# ------------------------------------------------------------------
# Validation
# ------------------------------------------------------------------

def _validate_rows(table, raw, columns, model, key, known_items=None):
    accepted, rejected, seen = [], [], set()
    missing = [c for c in columns if c not in raw.columns]
    extra = [c for c in raw.columns if c not in columns]
    if missing or extra:
        raise ValueError(
            f"{table}: columns must be {list(columns)}; "
            f"missing {missing}, unexpected {extra}"
        )
    for row_number, record in enumerate(_records(raw[list(columns)], columns)):
        try:
            item = model.model_validate(record)
        except ValidationError as exc:
            reason = "; ".join(
                f"{'.'.join(map(str, e['loc'])) or 'row'}: {e['msg']}"
                for e in exc.errors()
            )
            rejected.append(Rejection(table, row_number, reason))
            continue
        if known_items is not None and item.itemid not in known_items:
            rejected.append(Rejection(table, row_number, f"unknown product {item.itemid}"))
            continue
        row_key = key(item)
        if row_key in seen:
            rejected.append(Rejection(table, row_number, "duplicate"))
            continue
        seen.add(row_key)
        accepted.append(item.model_dump())
    return accepted, rejected


def validate_products(raw: pd.DataFrame):
    return _validate_rows(
        "products", raw, PRODUCT_COLUMNS, Product, key=lambda p: p.itemid
    )


def validate_events(raw: pd.DataFrame, known_items: Optional[set] = None):
    """Validate events against the standard format; drop exact repeats."""
    missing = [c for c in EVENT_COLUMNS if c not in raw.columns and c != "transactionid"]
    extra = [c for c in raw.columns if c not in EVENT_COLUMNS]
    if missing or extra:
        raise ValueError(
            f"events: columns must be {list(EVENT_COLUMNS)}; "
            f"missing {missing}, unexpected {extra}"
        )
    columns = [c for c in EVENT_COLUMNS if c in raw.columns]
    accepted, rejected, seen = [], [], set()
    for row_number, record in enumerate(_records(raw[columns], columns)):
        if record.get("transactionid") is None:
            record.pop("transactionid", None)
        try:
            event = parse_event(record)
        except ValueError as exc:
            rejected.append(Rejection("events", row_number, str(exc).splitlines()[0]))
            continue
        if known_items is not None and event.itemid not in known_items:
            rejected.append(Rejection("events", row_number, f"unknown product {event.itemid}"))
            continue
        row_key = tuple(getattr(event, c) for c in EVENT_COLUMNS)
        if row_key in seen:
            rejected.append(Rejection("events", row_number, "duplicate"))
            continue
        seen.add(row_key)
        accepted.append(event.model_dump())
    return accepted, rejected


def validate_ratings(raw: pd.DataFrame, known_items: Optional[set] = None):
    # One rating per shopper per product.
    return _validate_rows(
        "ratings", raw, RATING_COLUMNS, Rating,
        key=lambda r: (r.visitorid, r.itemid), known_items=known_items,
    )


def validate_reviews(raw: pd.DataFrame, known_items: Optional[set] = None):
    accepted, rejected = _validate_rows(
        "reviews", raw, REVIEW_COLUMNS, Review,
        key=lambda r: r.review_id, known_items=known_items,
    )
    # One review per shopper per product.
    kept, seen = [], set()
    for row in accepted:
        pair = (row["visitorid"], row["itemid"])
        if pair in seen:
            row_number = int(
                raw.index[raw["review_id"] == row["review_id"]][0]
            )
            rejected.append(Rejection("reviews", row_number, "duplicate"))
            continue
        seen.add(pair)
        kept.append(row)
    return kept, rejected


def load_tables(
    products: pd.DataFrame,
    events: pd.DataFrame,
    ratings: pd.DataFrame,
    reviews: pd.DataFrame,
) -> StoreData:
    """Validate the four tables together and keep only accepted rows."""
    product_rows, rejected = validate_products(products)
    known_items = {row["itemid"] for row in product_rows}

    event_rows, more = validate_events(events, known_items)
    rejected += more
    rating_rows, more = validate_ratings(ratings, known_items)
    rejected += more
    review_rows, more = validate_reviews(reviews, known_items)
    rejected += more

    return StoreData(
        products=_frame(product_rows, PRODUCT_COLUMNS),
        events=events_frame(event_rows),
        ratings=_frame(rating_rows, RATING_COLUMNS),
        reviews=_frame(review_rows, REVIEW_COLUMNS),
        rejected=sorted(rejected, key=lambda r: (r.table, r.row)),
    )


def load_store_data(directory: Path) -> StoreData:
    """Load and validate a store's four CSV tables from one directory."""
    directory = Path(directory)
    frames = {
        name: pd.read_csv(directory / filename)
        for name, filename in TABLE_FILES.items()
    }
    return load_tables(**frames)


def load_store(store: str) -> StoreData:
    return load_store_data(store_dir(store))


# ------------------------------------------------------------------
# Category tree (Retailrocket category_tree.csv format)
# ------------------------------------------------------------------

CATEGORY_TREE_COLUMNS = ("categoryid", "parentid")
CATEGORY_TREE_FILE = "category_tree.csv"


def read_category_tree(path: Path) -> pd.DataFrame:
    """categoryid, parentid as nullable integers; an empty parentid is a root."""
    raw = pd.read_csv(path)
    if tuple(raw.columns) != CATEGORY_TREE_COLUMNS:
        raise ValueError(
            f"{path}: columns must be {list(CATEGORY_TREE_COLUMNS)}, got {list(raw.columns)}"
        )
    return raw.astype({"categoryid": "Int64", "parentid": "Int64"})


def check_category_tree(tree: pd.DataFrame, item_properties: pd.DataFrame) -> list[str]:
    """Problems with a category tree (an empty list when it is sound).

    Every category appears once with a non-negative ID, every parent is a
    category in the tree, there are no cycles, and every categoryid that
    item_properties gives a product is in the tree.
    """
    problems = []
    if tree["categoryid"].isna().any():
        problems.append("a row has no categoryid")
        return problems
    ids = [int(c) for c in tree["categoryid"]]
    if (tree["categoryid"] < 0).any():
        problems.append("negative categoryid")
    duplicated = sorted({c for c in ids if ids.count(c) > 1})
    if duplicated:
        problems.append(f"categories listed more than once: {duplicated}")

    parent_of = {
        int(c): (None if pd.isna(p) else int(p))
        for c, p in zip(tree["categoryid"], tree["parentid"])
    }
    unknown = sorted({p for p in parent_of.values() if p is not None and p not in parent_of})
    if unknown:
        problems.append(f"parents not in the tree: {unknown}")

    for start in parent_of:
        seen, node = set(), start
        while node is not None and node in parent_of:
            if node in seen:
                problems.append(f"cycle through category {start}")
                break
            seen.add(node)
            node = parent_of[node]

    used = item_properties.loc[item_properties["property"] == "categoryid", "value"]
    missing = sorted({int(v) for v in used} - set(parent_of))
    if missing:
        problems.append(f"product categories not in the tree: {missing}")
    return problems


# ------------------------------------------------------------------
# Matching IDs
# ------------------------------------------------------------------

def unmatched_ids(data: StoreData, trained_items, trained_visitors) -> dict:
    """Store IDs the ML pipeline doesn't train on (empty lists when all match).

    trained_items: item IDs with content features (artifacts["item_to_index"]).
    trained_visitors: visitor IDs with history (artifacts["user_history_count"]).
    """
    item_ids = set(data.products["itemid"])
    item_ids |= set(data.events["itemid"]) | set(data.ratings["itemid"])
    item_ids |= set(data.reviews["itemid"])

    visitor_ids = set(data.events["visitorid"]) | set(data.ratings["visitorid"])
    visitor_ids |= set(data.reviews["visitorid"])

    return {
        "items": sorted(int(i) for i in item_ids if i not in trained_items),
        "visitors": sorted(int(v) for v in visitor_ids if v not in trained_visitors),
    }
