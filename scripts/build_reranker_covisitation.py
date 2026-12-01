"""Build the session co-visitation neighbour map (reranker_covisitation.pkl).

    python -m scripts.build_reranker_covisitation            # Retailrocket
    MOTIVE_STORE=mock python -m scripts.build_reranker_covisitation

Two items are co-visited when one shopper views both in the same session
(no gap longer than session_gap_minutes). Only events before
reranker_history_end count, so reranker labels stay unseen.
Settings come from src/config.py (S2-01); the algorithm is unchanged.
"""

from collections import Counter, defaultdict
from itertools import combinations
import pickle

import pandas as pd

from src.config import get_config


def load_events(config):
    """Events with duplicates dropped and a datetime column added."""
    if config.validate_events:
        from src.store_data import read_events

        events = read_events(config.events_path)
    else:
        events = pd.read_csv(config.events_path)

    events = events.drop_duplicates().copy()

    events["datetime"] = pd.to_datetime(
        events["timestamp"],
        unit="ms"
    )
    return events


def build_covisitation(events, config, verbose=True):
    log = print if verbose else (lambda *args, **kwargs: None)

    history = events[
        events["datetime"] < config.reranker_history_end
    ].copy()

    log("History rows:", history.shape)

    history = history.sort_values(
        ["visitorid", "datetime"]
    ).copy()

    history["previous_time"] = (
        history.groupby("visitorid")["datetime"].shift(1)
    )

    history["gap_minutes"] = (
        (history["datetime"] - history["previous_time"])
        .dt.total_seconds()
        / 60
    )

    history["new_session"] = (
        history["previous_time"].isna()
        | (history["gap_minutes"] > config.session_gap_minutes)
    )

    history["session_number"] = (
        history.groupby("visitorid")["new_session"].cumsum()
    )

    history["session_id"] = (
        history["visitorid"].astype(str)
        + "_"
        + history["session_number"].astype(str)
    )

    log("Sessions:", history["session_id"].nunique())

    session_items = (
        history[["session_id", "itemid"]]
        .drop_duplicates()
    )

    session_sizes = (
        session_items.groupby("session_id")["itemid"].nunique()
    )

    log("\nSession size summary:")
    log(session_sizes.describe())

    valid_sessions = session_sizes[
        (session_sizes >= config.min_session_items)
        & (session_sizes <= config.max_session_items)
    ].index

    session_items = session_items[
        session_items["session_id"].isin(valid_sessions)
    ]

    log("\nValid multi-item sessions:", len(valid_sessions))

    pair_counts = Counter()

    grouped_sessions = (
        session_items.groupby("session_id")["itemid"].apply(list)
    )

    for i, items in enumerate(grouped_sessions):
        items = [int(item) for item in items]

        for item_a, item_b in combinations(items, 2):
            if item_a == item_b:
                continue
            pair_counts[(item_a, item_b)] += 1
            pair_counts[(item_b, item_a)] += 1

        if (i + 1) % 100000 == 0:
            log(f"Processed {i + 1:,} sessions")

    log("\nDirected item pairs:", len(pair_counts))

    neighbors = defaultdict(list)

    for (source_item, target_item), score in pair_counts.items():
        neighbors[source_item].append((target_item, float(score)))

    covisitation_neighbor_map = {}

    for item_id, item_neighbors in neighbors.items():
        item_neighbors.sort(key=lambda x: x[1], reverse=True)
        covisitation_neighbor_map[int(item_id)] = (
            item_neighbors[:config.covisitation_top_k]
        )

    log(
        "\nItems with co-visitation neighbors:",
        len(covisitation_neighbor_map)
    )
    return covisitation_neighbor_map


def main(config=None, events=None):
    config = config or get_config()
    if events is None:
        events = load_events(config)

    covisitation_neighbor_map = build_covisitation(events, config)

    config.artifact_dir.mkdir(parents=True, exist_ok=True)
    with open(config.covisitation_path, "wb") as f:
        pickle.dump(covisitation_neighbor_map, f)

    print("Saved to:", config.covisitation_path)
    return covisitation_neighbor_map


if __name__ == "__main__":
    main()
