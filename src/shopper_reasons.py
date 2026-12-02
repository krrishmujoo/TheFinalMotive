"""One-line, shopper-facing reasons from recorded evidence (S3-01).

The explanation generator (src/explanations.py) writes several sentences with
scores for analysts. Shoppers on a store page get one short line instead,
built from the same evidence, never from a generic template:

- co-visitation evidence: "Often viewed with {item}, which you looked at"
- content evidence:       "Similar to {item}, which you looked at"
- popularity only:        "Popular with shoppers at this store"

{item} is the history item that contributed most, named from the store's own
catalog. When several history items support the pick, the line says how many.
No reason mentions a brand, price or use case: the evidence holds none.
"""

from __future__ import annotations

from typing import Mapping, Optional

MAX_NAME_LENGTH = 40

POPULAR = "Popular with shoppers at this store"
COVISITED = "Often viewed with"
SIMILAR = "Similar to"
UNNAMED = "an item you looked at"


def _name(itemid: int, names: Mapping[int, str]) -> Optional[str]:
    name = names.get(int(itemid))
    if not name:
        return None
    if len(name) > MAX_NAME_LENGTH:
        name = name[: MAX_NAME_LENGTH - 1].rstrip() + "…"
    return name


def _strongest(sources: list) -> Optional[dict]:
    if not sources:
        return None
    return max(sources, key=lambda s: (float(s.get("weighted_contribution", 0)),
                                       -int(s["history_itemid"])))


def _line(lead: str, name: str, sources: list) -> str:
    others = len({int(s["history_itemid"]) for s in sources}) - 1
    if others <= 0:
        return f"{lead} {name}, which you looked at"
    return f"{lead} {name} and {others} more item{'s' if others > 1 else ''} you looked at"


def shopper_reason(evidence: dict, names: Mapping[int, str]) -> str:
    """The one-line reason for one recommendation's evidence record."""
    covisitation = evidence.get("covisitation_sources") or []
    content = evidence.get("content_sources") or []

    for lead, sources in ((COVISITED, covisitation), (SIMILAR, content)):
        source = _strongest(sources)
        if source is None:
            continue
        name = _name(source["history_itemid"], names)
        if name is None:
            return f"{lead} {UNNAMED}"
        return _line(lead, name, sources)

    reason_types = {r.get("type") for r in evidence.get("reasons") or []}
    if reason_types & {"cold_start_popularity", "popularity"}:
        return POPULAR

    # Nothing recorded to explain it: the caller leaves the item out rather
    # than inventing a reason.
    return ""
