"""Common complaints in a product's low-star reviews.

Reviews are grouped into themes by a fixed keyword list. Examples are the
review text, unchanged. No LLM is involved, and nothing is invented.
"""

from __future__ import annotations

import pandas as pd


REVIEW_COLUMNS_REQUIRED = ("review_id", "timestamp", "itemid", "stars", "text")

COMPLAINT_THEMES = {
    "quality": ("quality", "cheap", "flimsy", "poorly made"),
    "stopped working": ("stopped working", "broke", "defect", "faulty"),
    "not as expected": ("expectation", "not what i hoped", "disappoint", "not as described"),
    "would not buy again": ("would not buy again", "not buy again", "return", "refund"),
}

OTHER = "other"


def _themes_for(text: str) -> list[str]:
    lowered = text.lower()
    themes = [
        theme
        for theme, keywords in COMPLAINT_THEMES.items()
        if any(keyword in lowered for keyword in keywords)
    ]
    return themes or [OTHER]


def product_complaints(
    reviews: pd.DataFrame,
    itemid: int,
    max_stars: int = 2,
    max_examples: int = 2,
) -> dict:
    """Complaint themes in one product's reviews with stars <= max_stars."""
    if not 1 <= max_stars <= 4:
        raise ValueError("max_stars must be between 1 and 4.")
    if max_examples < 1:
        raise ValueError("max_examples must be at least 1.")

    missing = [c for c in REVIEW_COLUMNS_REQUIRED if c not in reviews.columns]
    if missing:
        raise ValueError(f"Reviews are missing columns: {', '.join(missing)}")

    low = reviews[
        (reviews["itemid"].astype("int64") == int(itemid))
        & (reviews["stars"].astype("int64") <= max_stars)
    ]
    # Most recent first; ties by the higher review_id.
    low = low.sort_values(["timestamp", "review_id"], ascending=[False, False])

    counts: dict[str, int] = {}
    examples: dict[str, list[str]] = {}
    for text in low["text"]:
        text = str(text)
        for theme in _themes_for(text):
            counts[theme] = counts.get(theme, 0) + 1
            quoted = examples.setdefault(theme, [])
            if text not in quoted and len(quoted) < max_examples:
                quoted.append(text)

    total = len(low)
    complaints = [
        {
            "theme": theme,
            "count": count,
            "share": count / total,
            "examples": examples[theme],
        }
        for theme, count in sorted(counts.items(), key=lambda kv: (-kv[1], kv[0]))
    ]

    return {"itemid": int(itemid), "low_star_reviews": total, "complaints": complaints}
