"""The contract between a store and Motive (S1-07).

docs/SNIPPET_CONTRACT.md describes it in prose. This module pins the parts
that code can check, so the mock store, the snippet, POST /events and the
pipeline all use the same names and formats.
"""

from __future__ import annotations

import secrets
from typing import Callable, Literal, Optional

from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator

# ------------------------------------------------------------------
# Snippet as the only link
# ------------------------------------------------------------------

SCRIPT_TAG = (
    '<script src="{MOTIVE_HOST}/snippet.js" '
    'data-motive-store="{STORE_KEY}" async></script>'
)
PLACEHOLDER_ID = "motive-recommendations"
PLACEHOLDER_DIV = f'<div id="{PLACEHOLDER_ID}"></div>'
TRACK_FUNCTION = "window.Motive.track(event, itemid)"

# Product pages put their item ID on the placeholder.
ITEM_ATTRIBUTE = "data-motive-itemid"

# ------------------------------------------------------------------
# Shopper ID
# ------------------------------------------------------------------

VISITOR_ATTRIBUTE = "data-motive-visitorid"  # on <body>, logged-in shoppers only
GUEST_COOKIE = "motive_vid"

# Every Retailrocket visitor ID is below this, so guest IDs never collide
# with a shopper the pipeline was trained on.
GUEST_ID_MIN = 10_000_000
GUEST_ID_MAX = 2**53 - 1  # largest integer JavaScript represents exactly


def _as_id(value) -> Optional[int]:
    """A non-negative integer ID from a page attribute or cookie, or None."""
    if value is None:
        return None
    text = str(value).strip()
    if not text.isdigit():
        return None
    number = int(text)
    return number if number <= GUEST_ID_MAX else None


def new_guest_id() -> int:
    return GUEST_ID_MIN + secrets.randbelow(GUEST_ID_MAX - GUEST_ID_MIN + 1)


def resolve_visitorid(
    page_visitorid: Optional[str],
    cookie_value: Optional[str],
    make_guest_id: Callable[[], int] = new_guest_id,
) -> tuple[int, bool]:
    """Return (visitorid, store_in_cookie).

    A logged-in shopper's ID on the page wins. Otherwise a valid guest
    cookie is reused. Otherwise a new guest ID is made, and the snippet
    must store it in the cookie.
    """
    logged_in = _as_id(page_visitorid)
    if logged_in is not None:
        return logged_in, False

    guest = _as_id(cookie_value)
    if guest is not None and guest >= GUEST_ID_MIN:
        return guest, False

    return make_guest_id(), True


# ------------------------------------------------------------------
# Standard events
# ------------------------------------------------------------------

EVENT_TYPES = ("view", "addtocart", "transaction")

# Columns of the event data the pipeline reads, in order.
EVENT_COLUMNS = ("timestamp", "visitorid", "event", "itemid", "transactionid")

# Milliseconds since the Unix epoch, 2000-01-01 to 2100-01-01. A timestamp
# in seconds falls below this range.
MIN_TIMESTAMP_MS = 946_684_800_000
MAX_TIMESTAMP_MS = 4_102_444_800_000


class TrackedEvent(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, frozen=True)

    timestamp: int = Field(ge=MIN_TIMESTAMP_MS, lt=MAX_TIMESTAMP_MS)
    visitorid: int = Field(ge=0)
    event: Literal["view", "addtocart", "transaction"]
    itemid: int = Field(ge=0)
    transactionid: Optional[int] = Field(default=None, ge=0)

    @model_validator(mode="after")
    def _transactionid_only_on_transaction(self):
        if self.transactionid is not None and self.event != "transaction":
            raise ValueError("transactionid is only allowed on transaction events")
        return self


def parse_event(payload) -> TrackedEvent:
    """Validate one event. Anything outside the standard format is rejected."""
    if not isinstance(payload, dict):
        raise ValueError("an event must be a JSON object")
    try:
        return TrackedEvent.model_validate(payload)
    except ValidationError as exc:
        raise ValueError(f"invalid event: {exc}") from exc


def event_to_row(event: TrackedEvent) -> dict:
    """The event as one row of the pipeline's event data."""
    return {column: getattr(event, column) for column in EVENT_COLUMNS}


# ------------------------------------------------------------------
# Recommendation response the snippet receives
# ------------------------------------------------------------------

class SnippetRecommendation(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    itemid: int
    rank: int = Field(ge=1)
    explanation: str = Field(min_length=1)


class SnippetResponse(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    visitorid: int
    segment: str
    recommendations: list[SnippetRecommendation]


def build_snippet_response(api_response: dict) -> SnippetResponse:
    """Build what the snippet receives from a POST /recommend/intelligent response.

    Ranks follow the recommendation order. Each explanation is the text the
    explanation generator built from recorded evidence; an item without one
    is left out instead of getting generic text.
    """
    explanations = {
        int(entry["itemid"]): entry["explanation"]
        for entry in api_response.get("explanations") or []
        if isinstance(entry.get("explanation"), str) and entry["explanation"].strip()
    }

    items = []
    for record in api_response.get("recommendations") or []:
        itemid = int(record["itemid"])
        text = explanations.get(itemid)
        if text is None:
            continue
        items.append(
            SnippetRecommendation(itemid=itemid, rank=len(items) + 1, explanation=text)
        )

    return SnippetResponse(
        visitorid=int(api_response["user_id"]),
        segment=str(api_response["segment"]),
        recommendations=items,
    )
