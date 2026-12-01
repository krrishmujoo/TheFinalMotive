"""Build every runtime artifact for one store (S2-01).

    python -m scripts.build_artifacts --store mock
    python -m scripts.build_artifacts --store mock --with-reranker
    python -m scripts.build_artifacts                 # Retailrocket; needs the raw CSVs in data/

This is notebook 02's artifact-building code (see
notebooks/ARTIFACT_BUILD_CELLS.md), moved into functions. Input files, split
dates and tuning values come from src/config.py. Writes to the store's
artifact directory:

    normalized_item_matrix.npz  item_ids.npy  item_to_index.pkl
    weighted_popularity.pkl     user_history_count.pkl
    content_neighbors.pkl       user_item_strength.pkl
    reranker_covisitation.pkl

With --with-reranker it then builds the reranker training data and trains the
tree reranker (scripts/build_reranker_dataset.py, scripts/train_reranker.py),
writing reranker_tree.pkl and, when the store has a model to compare against,
reranker_comparison.json.
"""

from __future__ import annotations

import argparse
import os
import pickle
import runpy
from dataclasses import dataclass

import numpy as np
import pandas as pd
from scipy.sparse import csr_matrix, save_npz
from sklearn.preprocessing import normalize

from scripts.build_reranker_covisitation import build_covisitation, load_events
from src.config import STORE_ENV_VAR, PipelineConfig, get_config


@dataclass
class ContentModel:
    item_ids: np.ndarray                  # item ID of each matrix row
    item_to_index: dict                   # item ID -> matrix row
    feature_matrix: csr_matrix            # binary items x feature tokens
    normalized_item_matrix: csr_matrix    # L2-normalised float32 copy


# ------------------------------------------------------------------
# Content similarity (notebook 02 cells 87-113, 293, 295)
# ------------------------------------------------------------------

def load_item_properties(config: PipelineConfig) -> pd.DataFrame:
    frames = [pd.read_csv(path) for path in config.item_properties_paths]
    return pd.concat(frames, ignore_index=True)


def build_content(item_props_full: pd.DataFrame, min_feature_items: int) -> ContentModel:
    # Latest value of each property per item. A stable sort keeps rows with
    # the same timestamp in file order, so item and feature order (and so the
    # matrix rows) are the same on every machine.
    item_props_latest = (
        item_props_full
        .sort_values("timestamp", kind="stable")
        .drop_duplicates(subset=["itemid", "property"], keep="last")
    )

    # property + "_" + each whitespace-separated value token.
    tokens_full = item_props_latest[["itemid", "property", "value"]].copy()
    tokens_full["value_token"] = tokens_full["value"].astype(str).str.split()
    tokens_full = tokens_full.explode("value_token")
    tokens_full["feature_token"] = (
        tokens_full["property"].astype(str)
        + "_"
        + tokens_full["value_token"].astype(str)
    )

    item_feature_pairs = (
        tokens_full[["itemid", "feature_token"]]
        .drop_duplicates()
    )

    # Drop tokens too rare to say anything about similarity.
    feature_counts = item_feature_pairs["feature_token"].value_counts()
    useful_features = feature_counts[feature_counts >= min_feature_items].index
    filtered_pairs = item_feature_pairs[
        item_feature_pairs["feature_token"].isin(useful_features)
    ]

    item_codes, item_ids_full = pd.factorize(filtered_pairs["itemid"])
    feature_codes, feature_names = pd.factorize(filtered_pairs["feature_token"])

    data = np.ones(len(filtered_pairs), dtype=np.uint8)
    full_item_feature_matrix = csr_matrix(
        (data, (item_codes, feature_codes)),
        shape=(len(item_ids_full), len(feature_names)),
    )

    item_ids_full = np.asarray(item_ids_full)
    item_to_index = {
        int(item_id): idx
        for idx, item_id in enumerate(item_ids_full)
    }

    normalized_item_matrix = normalize(
        full_item_feature_matrix.astype("float32"),
        norm="l2",
        axis=1,
        copy=True,
    )

    return ContentModel(item_ids_full, item_to_index, full_item_feature_matrix,
                        normalized_item_matrix)


# ------------------------------------------------------------------
# Behaviour (cells 2-9, 130-133, 254-255, 272, 320-321)
# ------------------------------------------------------------------

def split_events(events: pd.DataFrame, config: PipelineConfig):
    train_data = events[events["datetime"] < config.train_end].copy()
    test_data = events[events["datetime"] >= config.train_end].copy()
    return train_data, test_data


def build_user_item_strength(train_data, interaction_weights) -> pd.DataFrame:
    train_cf = train_data[["visitorid", "itemid", "event"]].copy()
    train_cf["weight"] = train_cf["event"].map(interaction_weights)
    return (
        train_cf
        .groupby(["visitorid", "itemid"])["weight"]
        .sum()
        .reset_index()
    )


def build_user_history_count(user_item_strength) -> dict:
    return (
        user_item_strength
        .groupby("visitorid")["itemid"]
        .nunique()
        .to_dict()
    )


def build_weighted_popularity(train_data, interaction_weights) -> pd.Series:
    # groupby sorts by item ID; a stable sort keeps equal scores in item-ID
    # order, so the result is the same on every machine.
    return (
        train_data
        .assign(event_weight=train_data["event"].map(interaction_weights))
        .groupby("itemid")["event_weight"]
        .sum()
        .sort_values(ascending=False, kind="stable")
    )


# ------------------------------------------------------------------
# Content neighbour cache (cells 266, 280, 283-284, 299, 302-308)
# ------------------------------------------------------------------

def segment_of(history_count: int) -> str:
    if history_count == 0:
        return "new_user"
    if history_count <= 2:
        return "low_history"
    return "established"


def cache_source_items(test_data, user_history_count, user_item_strength,
                       content: ContentModel, config: PipelineConfig) -> list[int]:
    """Items whose neighbours the notebook cached before saving.

    Small catalogs cache every item instead.
    """
    if len(content.item_ids) <= config.cache_all_items_below:
        return [int(i) for i in content.item_ids]

    routing = pd.DataFrame({"visitorid": test_data["visitorid"].unique()})
    routing["segment"] = [
        segment_of(user_history_count.get(v, 0)) for v in routing["visitorid"]
    ]

    samples = {}
    for segment in ["new_user", "low_history", "established"]:
        users = routing[routing["segment"] == segment]["visitorid"]
        samples[segment] = users.sample(
            n=min(config.cache_users_per_segment, len(users)),
            random_state=42,
        ).tolist()

    by_user = user_item_strength.groupby("visitorid")
    items = set(config.extra_cache_items)
    for user_id in samples["low_history"]:
        if user_id in by_user.groups:
            items.update(by_user.get_group(user_id)["itemid"].astype(int))
    for user_id in samples["established"]:
        if user_id in by_user.groups:
            top = by_user.get_group(user_id).sort_values("weight", ascending=False, kind="stable").head(20)
            items.update(top["itemid"].astype(int))

    return [i for i in items if i in content.item_to_index]


def top_k_indices(scores: np.ndarray, item_ids: np.ndarray, k: int) -> np.ndarray:
    """Indices of the k highest scores, highest first; ties go to the lower item ID.

    argpartition and argsort leave the order of equal scores to the CPU's sort
    routine, so ties are broken explicitly to give the same neighbours on every
    machine.
    """
    kth = np.partition(scores, -k)[-k]
    candidates = np.flatnonzero(scores >= kth)
    order = np.lexsort((item_ids[candidates], -np.round(scores[candidates], 6)))
    return candidates[order[:k]]


def build_content_neighbors(item_ids, content: ContentModel, k: int,
                            batch_size: int = 16) -> dict:
    """{(itemid, k): DataFrame[itemid, similarity]}, most similar first."""
    matrix = content.normalized_item_matrix
    k = min(k, len(content.item_ids) - 1)
    cache = {}
    item_ids = [int(i) for i in item_ids if int(i) in content.item_to_index]

    for start in range(0, len(item_ids), batch_size):
        batch_items = item_ids[start:start + batch_size]
        batch_indices = [content.item_to_index[i] for i in batch_items]
        similarities = (matrix[batch_indices] @ matrix.T).toarray()

        for row, (item_id, target_index) in enumerate(zip(batch_items, batch_indices)):
            scores = similarities[row]
            scores[target_index] = -1
            top = top_k_indices(scores, content.item_ids, k)
            cache[(item_id, k)] = pd.DataFrame({
                "itemid": content.item_ids[top],
                "similarity": scores[top],
            }).reset_index(drop=True)

    return cache


# ------------------------------------------------------------------
# Build and save
# ------------------------------------------------------------------

def build_artifacts(config: PipelineConfig, events=None, item_properties=None,
                    verbose: bool = True) -> dict:
    """Build every runtime artifact in memory and return them by name."""
    log = print if verbose else (lambda *a, **kw: None)

    if events is None:
        events = load_events(config)
    if item_properties is None:
        item_properties = load_item_properties(config)

    log(f"[{config.name}] events: {len(events):,}, item properties: {len(item_properties):,}")

    content = build_content(item_properties, config.min_feature_items)
    log(f"content matrix: {content.feature_matrix.shape}")

    train_data, test_data = split_events(events, config)
    user_item_strength = build_user_item_strength(train_data, config.interaction_weights)
    user_history_count = build_user_history_count(user_item_strength)
    weighted_popularity = build_weighted_popularity(train_data, config.interaction_weights)

    sources = cache_source_items(test_data, user_history_count, user_item_strength,
                                 content, config)
    content_neighbors = build_content_neighbors(sources, content, config.content_k)
    log(f"cached neighbours for {len(content_neighbors):,} items")

    covisitation = build_covisitation(events, config, verbose=False)
    log(f"co-visitation neighbours for {len(covisitation):,} items")

    return {
        "normalized_item_matrix": content.normalized_item_matrix,
        "item_ids": content.item_ids,
        "item_to_index": content.item_to_index,
        "weighted_popularity": weighted_popularity,
        "user_history_count": user_history_count,
        "content_neighbors": content_neighbors,
        "user_item_strength": user_item_strength,
        "reranker_covisitation": covisitation,
    }


def save_artifacts(artifacts: dict, config: PipelineConfig) -> None:
    directory = config.artifact_dir
    directory.mkdir(parents=True, exist_ok=True)

    save_npz(directory / "normalized_item_matrix.npz", artifacts["normalized_item_matrix"])
    np.save(directory / "item_ids.npy", artifacts["item_ids"])
    for name in ["item_to_index", "weighted_popularity", "user_history_count"]:
        with open(directory / f"{name}.pkl", "wb") as f:
            pickle.dump(artifacts[name], f)
    with open(directory / "content_neighbors.pkl", "wb") as f:
        pickle.dump(artifacts["content_neighbors"], f)
    artifacts["user_item_strength"].to_pickle(directory / "user_item_strength.pkl")
    with open(config.covisitation_path, "wb") as f:
        pickle.dump(artifacts["reranker_covisitation"], f)


def train_reranker(config: PipelineConfig) -> None:
    """Run the reranker dataset and training scripts for this store."""
    previous = os.environ.get(STORE_ENV_VAR)
    os.environ[STORE_ENV_VAR] = config.name
    try:
        runpy.run_module("scripts.build_reranker_dataset", run_name="__main__")
        runpy.run_module("scripts.train_reranker", run_name="__main__")
    finally:
        if previous is None:
            os.environ.pop(STORE_ENV_VAR, None)
        else:
            os.environ[STORE_ENV_VAR] = previous


def main(argv=None) -> None:
    parser = argparse.ArgumentParser(description="Build every runtime artifact for one store.")
    parser.add_argument("--store", default=None,
                        help=f"store settings in src/config.py (default: ${STORE_ENV_VAR} or retailrocket)")
    parser.add_argument("--with-reranker", action="store_true",
                        help="also build reranker training data and train the tree reranker")
    args = parser.parse_args(argv)

    config = get_config(args.store)
    artifacts = build_artifacts(config)
    save_artifacts(artifacts, config)
    print(f"saved {len(artifacts)} artifacts to {config.artifact_dir}")

    if args.with_reranker:
        train_reranker(config)


if __name__ == "__main__":
    main()
