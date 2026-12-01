"""Pipeline settings, one set per store (S2-01).

The artifact build (scripts/build_artifacts.py) and the reranker scripts read
their input files, split dates and tuning values from here instead of
hard-coding data/events.csv and the 2015 dates.

Pick a store with `--store` on scripts/build_artifacts.py, or with the
MOTIVE_STORE environment variable for any script. The default is
"retailrocket", which reproduces the original notebook and scripts exactly.
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional

PROJECT_ROOT = Path(__file__).resolve().parents[1]
DATA_DIR = PROJECT_ROOT / "data"
ARTIFACT_DIR = PROJECT_ROOT / "artifacts"

DEFAULT_STORE = "retailrocket"
STORE_ENV_VAR = "MOTIVE_STORE"


@dataclass(frozen=True)
class PipelineConfig:
    name: str

    # Inputs
    events_path: Path
    item_properties_paths: tuple[Path, ...]
    # Store data is checked against the standard event format on load.
    # The raw Retailrocket export is read as-is.
    validate_events: bool

    # Output
    artifact_dir: Path

    # Chronological splits (ISO dates; each is the exclusive end of a period)
    train_end: str               # notebook train/test split
    reranker_history_end: str    # co-visitation and reranker history
    reranker_label_end: str      # reranker labels: history_end to label_end

    # Behaviour weights: view, add-to-cart, purchase
    interaction_weights: dict = field(
        default_factory=lambda: {"view": 1, "addtocart": 3, "transaction": 5}
    )

    # Content similarity
    min_feature_items: int = 5      # keep feature tokens on at least this many items
    content_k: int = 20             # neighbours stored per cached item
    cache_users_per_segment: int = 500
    cache_all_items_below: int = 5_000  # small catalogs cache every item
    extra_cache_items: tuple[int, ...] = ()

    # Co-visitation
    session_gap_minutes: int = 30
    min_session_items: int = 2
    max_session_items: int = 20
    covisitation_top_k: int = 100

    # Reranker training
    reranker_users_per_segment: int = 1000
    # A trained tree reranker to compare the new one against.
    compare_model_path: Optional[Path] = None

    @property
    def training_data_path(self) -> Path:
        return self.artifact_dir / "reranker_training_data.pkl"

    @property
    def logistic_model_path(self) -> Path:
        return self.artifact_dir / "reranker_logistic.pkl"

    @property
    def tree_model_path(self) -> Path:
        return self.artifact_dir / "reranker_tree.pkl"

    @property
    def covisitation_path(self) -> Path:
        return self.artifact_dir / "reranker_covisitation.pkl"


CONFIGS = {
    "retailrocket": PipelineConfig(
        name="retailrocket",
        events_path=DATA_DIR / "events.csv",
        item_properties_paths=(
            DATA_DIR / "item_properties_part1.csv",
            DATA_DIR / "item_properties_part2.csv",
        ),
        validate_events=False,
        artifact_dir=ARTIFACT_DIR,
        train_end="2015-09-01",
        reranker_history_end="2015-08-01",
        reranker_label_end="2015-09-01",
        # Notebook 02 cell 299 also looked up this item before saving.
        extra_cache_items=(460429,),
    ),
    "mock": PipelineConfig(
        name="mock",
        events_path=DATA_DIR / "mock" / "events.csv",
        item_properties_paths=(DATA_DIR / "mock" / "item_properties.csv",),
        validate_events=True,
        artifact_dir=ARTIFACT_DIR / "stores" / "mock",
        # Mock data runs 2026-08-03 to 2026-11-30: 9 weeks of history,
        # 4 weeks of reranker labels, then 4 weeks held out.
        train_end="2026-11-02",
        reranker_history_end="2026-10-05",
        reranker_label_end="2026-11-02",
        # 300 products: a token shared by two items is already informative.
        min_feature_items=2,
        compare_model_path=ARTIFACT_DIR / "reranker_tree.pkl",
    ),
}


def get_config(name: Optional[str] = None) -> PipelineConfig:
    """The settings for a store; defaults to MOTIVE_STORE, then retailrocket."""
    name = name or os.environ.get(STORE_ENV_VAR) or DEFAULT_STORE
    try:
        return CONFIGS[name]
    except KeyError:
        raise KeyError(
            f"unknown store {name!r}; choose one of {sorted(CONFIGS)}"
        ) from None
