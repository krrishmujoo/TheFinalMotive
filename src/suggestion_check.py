"""Suggestion-quality spike (S3-04): the facts a suggestion may use, and a
checker that tests every number a suggestion cites against those facts.

Both rule-written (S3-02) and Claude-written suggestions are checked the same
way. A number is "exact" when it is a fact (allowing for the rounding shown),
"derived" when it is the difference or ratio of two facts, and "unsupported"
otherwise.
"""

from __future__ import annotations

import math
import re
from itertools import combinations
from typing import Optional

import pandas as pd

from src.complaints import product_complaints
from src.funnel import DAY_MS, product_funnel
from src.ratings import ratings_summary
from src.suggestions import RECENT_DAYS, default_rating_as_of

# ------------------------------------------------------------------
# Which products the spike compares
# ------------------------------------------------------------------

RARER_RULES = ("low_cart_to_purchase", "low_rating", "falling_rating")
COMMON_RULE = "low_view_to_cart"


def select_products(rule_suggestions: list[dict], n: int = 20) -> list[int]:
    """Every product flagged by a rarer rule, then low_view_to_cart products,
    each group in item-ID order, up to n."""
    rare = sorted({s["itemid"] for s in rule_suggestions if s["rule"] in RARER_RULES})
    common = sorted(
        {s["itemid"] for s in rule_suggestions if s["rule"] == COMMON_RULE} - set(rare)
    )
    return (rare + common)[:n]


# ------------------------------------------------------------------
# Facts
# ------------------------------------------------------------------

RATE_FACTS = (
    "view_to_cart_rate",
    "cart_to_purchase_rate",
    "store_view_to_cart_rate",
    "store_cart_to_purchase_rate",
)
AVERAGE_FACTS = (
    "average_rating",
    "store_average_rating",
    "earlier_average_rating",
    "recent_average_rating",
)
COUNT_FACTS = (
    "itemid",
    "views",
    "addtocarts",
    "purchases",
    "rating_count",
    "earlier_rating_count",
    "recent_rating_count",
    "recent_days",
    "low_star_reviews",
)


def _ratio(a, b) -> Optional[float]:
    return float(a) / float(b) if b else None


def _mean_or_none(series: pd.Series) -> Optional[float]:
    return float(series.mean()) if len(series) else None


def product_facts(data, itemid: int) -> dict:
    """The numbers both approaches may use for one product.

    data is a loaded store (src.store_data.StoreData). Nothing about the
    product's name, category, price or stock is included.
    """
    itemid = int(itemid)

    funnel = product_funnel(data.events)
    row = funnel[funnel["itemid"] == itemid]
    views = int(row["views"].iloc[0]) if len(row) else 0
    carts = int(row["addtocarts"].iloc[0]) if len(row) else 0
    purchases = int(row["purchases"].iloc[0]) if len(row) else 0

    summary = ratings_summary(data.ratings, data.reviews, itemids=[itemid]).iloc[0]
    stars = data.ratings["stars"].astype("float64")

    # Earlier vs the last RECENT_DAYS days, split as S3-02's falling_rating.
    end_ms = default_rating_as_of(data.ratings)
    mine = data.ratings[data.ratings["itemid"].astype("int64") == itemid]
    ts = mine["timestamp"].astype("int64")
    if end_ms is None:
        recent = earlier = mine.iloc[0:0]
    else:
        cut_ms = end_ms - RECENT_DAYS * DAY_MS
        recent = mine[(ts >= cut_ms) & (ts < end_ms)]
        earlier = mine[ts < cut_ms]

    complaints = product_complaints(data.reviews, itemid)

    return {
        "itemid": itemid,
        "views": views,
        "addtocarts": carts,
        "purchases": purchases,
        "view_to_cart_rate": _ratio(carts, views),
        "cart_to_purchase_rate": _ratio(purchases, carts),
        "store_view_to_cart_rate": _ratio(funnel["addtocarts"].sum(), funnel["views"].sum()),
        "store_cart_to_purchase_rate": _ratio(funnel["purchases"].sum(), funnel["addtocarts"].sum()),
        "rating_count": int(summary["rating_count"]),
        "average_rating": None if math.isnan(summary["average_rating"]) else float(summary["average_rating"]),
        "store_average_rating": _mean_or_none(stars),
        "earlier_rating_count": int(len(earlier)),
        "earlier_average_rating": _mean_or_none(earlier["stars"].astype("float64")),
        "recent_rating_count": int(len(recent)),
        "recent_average_rating": _mean_or_none(recent["stars"].astype("float64")),
        "recent_days": RECENT_DAYS,
        "low_star_reviews": int(complaints["low_star_reviews"]),
        "complaints": [
            {"theme": c["theme"], "count": int(c["count"]), "examples": list(c["examples"])}
            for c in complaints["complaints"]
        ],
    }


# ------------------------------------------------------------------
# Checking
# ------------------------------------------------------------------

UNCHECKABLE_TOPICS = re.compile(
    r"\$|\b(price[sd]?|pricing|costs?|discount\w*|brand\w*|shipping|ship|deliver\w*|competitor\w*)\b",
    re.IGNORECASE,
)

# "1-star", "4 stars", "1-2 star", "1 or 2 stars": a point on the 1-5 scale,
# not a claim. Whole numbers only; "2.6 stars" is an average and is checked.
STAR_LEVEL = re.compile(
    r"(?<![\d.])[1-5](?:\s*(?:-|–|to|or)\s*[1-5])?\s*-?\s*stars?\b",
    re.IGNORECASE,
)

NUMBER = re.compile(
    r"(?<![\w.])(?P<int>\d{1,3}(?:,\d{3})+|\d+)(?P<frac>\.\d+)?(?P<pct>\s?%| percent\b)?",
    re.IGNORECASE,
)


def _close(value: float, target: float, decimals: int) -> bool:
    return abs(value - target) <= 0.5 * 10 ** (-decimals) + 1e-9


def _numeric_facts(facts: dict) -> dict[str, list[float]]:
    def present(names):
        return [float(facts[n]) for n in names if facts.get(n) is not None]

    counts = present(COUNT_FACTS) + [float(c["count"]) for c in facts.get("complaints", [])]
    return {"rates": present(RATE_FACTS), "averages": present(AVERAGE_FACTS), "counts": counts}


def _derived(values: list[float]) -> list[float]:
    out = []
    for a, b in combinations(values, 2):
        out.append(abs(a - b))
        if a and b:
            out += [a / b, b / a]
    return out


def classify_number(value: float, decimals: int, is_percent: bool, facts: dict) -> str:
    groups = _numeric_facts(facts)
    rates, averages, counts = groups["rates"], groups["averages"], groups["counts"]

    if is_percent:
        if any(_close(value, 100 * r, decimals) for r in rates):
            return "exact"
        candidates = [100 * abs(a - b) for a, b in combinations(rates, 2)]
        candidates += [100 * abs(a / b - 1) for a in rates for b in rates if a is not b and b]
        candidates += [100 * abs(a / b - 1) for a, b in combinations(averages, 2) if b]
        candidates += [100 * abs(a / b - 1) for a, b in combinations(counts, 2) if b]
        candidates += [100 * a / b for a, b in combinations(counts, 2) if b] + [
            100 * b / a for a, b in combinations(counts, 2) if a
        ]
        if any(_close(value, c, decimals) for c in candidates):
            return "derived"
        return "unsupported"

    if decimals == 0 and any(value == c for c in counts):
        return "exact"
    if any(_close(value, a, decimals) for a in averages):
        return "exact"
    candidates = _derived(counts) + _derived(averages) + _derived(rates)
    # "7.9 percentage points": a difference of two rates, written in percent.
    candidates += [100 * abs(a - b) for a, b in combinations(rates, 2)]
    if any(_close(value, c, decimals) for c in candidates):
        return "derived"
    return "unsupported"


def check_suggestion(message: str, facts: dict) -> dict:
    """Every number in a suggestion, classed against the product's facts."""
    text = STAR_LEVEL.sub(" ", message)
    numbers = []
    for match in NUMBER.finditer(text):
        whole = match.group("int").replace(",", "")
        frac = match.group("frac") or ""
        value = float(whole + frac)
        decimals = len(frac) - 1 if frac else 0
        is_percent = bool(match.group("pct"))
        numbers.append({
            "text": match.group(0).strip(),
            "class": classify_number(value, decimals, is_percent, facts),
        })

    topics = sorted({m.group(0).lower() for m in UNCHECKABLE_TOPICS.finditer(message)})
    counts = {c: sum(1 for n in numbers if n["class"] == c) for c in ("exact", "derived", "unsupported")}
    return {"numbers": numbers, **counts, "topics": topics}
