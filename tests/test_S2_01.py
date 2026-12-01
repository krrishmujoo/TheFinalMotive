"""S2-01 Retrain-on-store-data: config, artifact build and mock retrain."""

import json
import pickle
from dataclasses import replace

import numpy as np
import pandas as pd
import pytest

from scripts.build_artifacts import build_artifacts, save_artifacts
from src.artifacts import load_artifacts
from src.config import CONFIGS, DATA_DIR, ARTIFACT_DIR, get_config
from src.content import ContentRecommender
from src.popularity import PopularityRecommender

DAY = 86_400_000
T0 = 1_785_715_200_000  # 2026-08-03 00:00 UTC


# ------------------------------------------------------------------
# A store with known data
# ------------------------------------------------------------------
# Items 1, 2 and 3 share most catalog tokens; 4 and 5 share theirs; 6 has a
# token of its own. Behaviour weights make the popularity order
# 4 (2 purchases = 10) > 5 (2 views + 1 cart = 5) > 2 (1 view + 1 cart = 4)
# > 1 (3 views = 3) > 3 (1 view = 1).

def known_store(tmp_path):
    properties = pd.DataFrame(
        [
            (T0, 1, "categoryid", "10"), (T0, 1, "features", "a b c"),
            (T0, 2, "categoryid", "10"), (T0, 2, "features", "a b c"),
            (T0, 3, "categoryid", "10"), (T0, 3, "features", "a b"),
            (T0, 4, "categoryid", "20"), (T0, 4, "features", "x y"),
            (T0, 5, "categoryid", "20"), (T0, 5, "features", "x y"),
            (T0, 6, "categoryid", "30"), (T0, 6, "features", "z"),
            # An older value is replaced by the latest one.
            (T0 - DAY, 6, "categoryid", "20"),
        ],
        columns=["timestamp", "itemid", "property", "value"],
    )
    minute = 60_000
    events = pd.DataFrame(
        [
            # Visitor 100: one session viewing 1 then 2 (co-visited), then 1 again.
            (T0, 100, "view", 1, None),
            (T0 + minute, 100, "view", 2, None),
            (T0 + 2 * minute, 100, "addtocart", 2, None),
            (T0 + 3 * minute, 100, "view", 1, None),
            # Visitor 200: two sessions an hour apart, so 1 and 5 are not co-visited.
            (T0 + DAY, 200, "view", 1, None),
            (T0 + DAY + 3_600_000, 200, "view", 5, None),
            (T0 + DAY + 3_660_000, 200, "addtocart", 5, None),
            (T0 + DAY + 3_720_000, 200, "view", 5, None),
            # Visitor 300 buys item 4 twice and views 3.
            (T0 + 2 * DAY, 300, "transaction", 4, 1),
            (T0 + 3 * DAY, 300, "transaction", 4, 2),
            (T0 + 3 * DAY + minute, 300, "view", 3, None),
            # After train_end: held out from popularity and history.
            (T0 + 20 * DAY, 400, "transaction", 6, 3),
        ],
        columns=["timestamp", "visitorid", "event", "itemid", "transactionid"],
    )
    events_path = tmp_path / "events.csv"
    properties_path = tmp_path / "item_properties.csv"
    events.to_csv(events_path, index=False)
    properties.to_csv(properties_path, index=False)
    return replace(
        CONFIGS["mock"],
        name="known",
        events_path=events_path,
        item_properties_paths=(properties_path,),
        artifact_dir=tmp_path / "artifacts",
        train_end="2026-08-13",
        reranker_history_end="2026-08-13",
        reranker_label_end="2026-08-31",
        min_feature_items=2,
        content_k=3,
        compare_model_path=None,
    )


@pytest.fixture
def known(tmp_path):
    config = known_store(tmp_path)
    artifacts = build_artifacts(config, verbose=False)
    save_artifacts(artifacts, config)
    return config, artifacts


# 1. Notebook code in scripts/build_artifacts.py -------------------------

def test_1_build_writes_every_runtime_artifact(known):
    config, _ = known
    names = {p.name for p in config.artifact_dir.iterdir()}
    assert names == {
        "normalized_item_matrix.npz", "item_ids.npy", "item_to_index.pkl",
        "weighted_popularity.pkl", "user_history_count.pkl",
        "content_neighbors.pkl", "user_item_strength.pkl",
        "reranker_covisitation.pkl",
    }
    loaded = load_artifacts(config.artifact_dir)
    assert set(loaded) == {
        "normalized_item_matrix", "item_ids", "item_to_index",
        "weighted_popularity", "user_history_count", "content_neighbors",
        "user_item_strength",
    }


def test_1_rare_tokens_are_dropped_and_latest_property_wins(known):
    _, artifacts = known
    # Item 6's only tokens ("categoryid_30", "features_z") appear on one item,
    # so it has no content features at all.
    assert 6 not in artifacts["item_to_index"]
    assert set(artifacts["item_to_index"]) == {1, 2, 3, 4, 5}
    rows = artifacts["normalized_item_matrix"]
    assert np.allclose(np.asarray(rows.multiply(rows).sum(axis=1)).ravel(), 1.0)


def test_1_history_counts_and_strength_use_train_period_only(known):
    _, artifacts = known
    assert artifacts["user_history_count"] == {100: 2, 200: 2, 300: 2}
    strength = artifacts["user_item_strength"].set_index(["visitorid", "itemid"])["weight"]
    assert strength[(100, 1)] == 2   # two views
    assert strength[(100, 2)] == 4   # view + add-to-cart
    assert strength[(300, 4)] == 10  # two purchases
    assert 400 not in artifacts["user_history_count"]


# 2. Settings in src/config.py -------------------------------------------

def test_2_retailrocket_settings_match_the_original_code():
    config = get_config("retailrocket")
    assert config.events_path == DATA_DIR / "events.csv"
    assert config.item_properties_paths == (
        DATA_DIR / "item_properties_part1.csv", DATA_DIR / "item_properties_part2.csv")
    assert config.artifact_dir == ARTIFACT_DIR
    assert (config.train_end, config.reranker_history_end, config.reranker_label_end) == (
        "2015-09-01", "2015-08-01", "2015-09-01")
    assert config.interaction_weights == {"view": 1, "addtocart": 3, "transaction": 5}
    assert (config.min_feature_items, config.content_k, config.session_gap_minutes) == (5, 20, 30)
    assert (config.min_session_items, config.max_session_items) == (2, 20)
    assert (config.covisitation_top_k, config.reranker_users_per_segment) == (100, 1000)


def test_2_store_is_picked_by_name_or_environment(monkeypatch):
    monkeypatch.delenv("MOTIVE_STORE", raising=False)
    assert get_config().name == "retailrocket"
    monkeypatch.setenv("MOTIVE_STORE", "mock")
    assert get_config().name == "mock"
    assert get_config("retailrocket").name == "retailrocket"
    with pytest.raises(KeyError):
        get_config("nope")


def test_2_no_script_hard_codes_the_2015_split_or_events_path():
    from pathlib import Path

    scripts = Path(__file__).resolve().parents[1] / "scripts"
    for name in ["build_artifacts.py", "build_reranker_covisitation.py",
                 "build_reranker_dataset.py", "train_reranker.py"]:
        text = (scripts / name).read_text()
        assert "2015-" not in text, name
        assert '"events.csv"' not in text, name


# 3. Rebuild from the mock data ------------------------------------------

def test_3_mock_artifacts_rebuild_exactly_from_mock_data():
    config = get_config("mock")
    rebuilt = build_artifacts(config, verbose=False)
    committed = load_artifacts(config.artifact_dir)

    assert (rebuilt["item_ids"] == committed["item_ids"]).all()
    assert rebuilt["item_to_index"] == committed["item_to_index"]
    assert (rebuilt["normalized_item_matrix"] != committed["normalized_item_matrix"]).nnz == 0
    pd.testing.assert_series_equal(rebuilt["weighted_popularity"], committed["weighted_popularity"])
    assert rebuilt["user_history_count"] == committed["user_history_count"]
    pd.testing.assert_frame_equal(rebuilt["user_item_strength"], committed["user_item_strength"])
    assert rebuilt["content_neighbors"].keys() == committed["content_neighbors"].keys()
    for key, neighbours in committed["content_neighbors"].items():
        pd.testing.assert_frame_equal(rebuilt["content_neighbors"][key], neighbours)
    with open(config.covisitation_path, "rb") as f:
        assert rebuilt["reranker_covisitation"] == pickle.load(f)


def test_3_mock_artifacts_cover_the_catalog():
    config = get_config("mock")
    artifacts = load_artifacts(config.artifact_dir)
    catalog = set(pd.read_csv(DATA_DIR / "mock" / "products.csv")["itemid"])
    assert set(artifacts["item_to_index"]) == catalog
    assert {key[0] for key in artifacts["content_neighbors"]} == catalog
    assert set(artifacts["weighted_popularity"].index) <= catalog


# 4. Retrained reranker, compared with the Retailrocket model ------------

def test_4_mock_reranker_is_trained_and_compared():
    from src.reranker import TreeReranker

    config = get_config("mock")
    reranker = TreeReranker(model_path=config.tree_model_path)
    retailrocket = TreeReranker()
    assert reranker.feature_columns == retailrocket.feature_columns

    comparison = json.loads((config.artifact_dir / "reranker_comparison.json").read_text())
    assert comparison["store"] == "mock"
    for model in ["baseline", "retrained_tree", "compared_tree"]:
        assert 0 <= comparison[model]["ndcg@10"] <= 1
    # Trained on the store's own data, it ranks that store's shoppers better.
    assert comparison["retrained_tree"]["ndcg@10"] > comparison["compared_tree"]["ndcg@10"]


# 5. Known data gives the expected neighbours and popularity order -------

def test_5_known_store_neighbours(known):
    config, _ = known
    artifacts = load_artifacts(config.artifact_dir)
    content = ContentRecommender(
        normalized_item_matrix=artifacts["normalized_item_matrix"],
        item_ids=artifacts["item_ids"],
        item_to_index=artifacts["item_to_index"],
        content_neighbors=artifacts["content_neighbors"],
    )
    neighbours = content.get_similar_items(1, k=3)
    assert list(neighbours["itemid"][:2]) == [2, 3]  # identical tokens first
    assert neighbours["similarity"].iloc[0] == pytest.approx(1.0)
    assert list(content.get_similar_items(4, k=1)["itemid"]) == [5]


def test_5_known_store_popularity_order(known):
    config, _ = known
    artifacts = load_artifacts(config.artifact_dir)
    popularity = PopularityRecommender(weighted_popularity=artifacts["weighted_popularity"])
    top = popularity.recommend(k=5)
    assert list(top["itemid"]) == [4, 5, 2, 1, 3]
    assert list(artifacts["weighted_popularity"]) == [10, 5, 4, 3, 1]


def test_5_known_store_covisitation(known):
    _, artifacts = known
    covisitation = artifacts["reranker_covisitation"]
    assert covisitation[1] == [(2, 1.0)]
    assert covisitation[2] == [(1, 1.0)]
    assert 5 not in covisitation.get(1, [])  # different sessions


def test_3_ties_are_broken_by_item_id():
    from scripts.build_artifacts import top_k_indices

    scores = np.array([0.5, 0.9, 0.5, 0.5, 0.1])
    item_ids = np.array([40, 10, 30, 20, 50])
    assert top_k_indices(scores, item_ids, 3).tolist() == [1, 3, 2]  # 0.9, then items 20, 30

    train = pd.DataFrame({"itemid": [9, 3, 5, 5], "event": ["view", "view", "view", "view"]})
    from scripts.build_artifacts import build_weighted_popularity

    assert build_weighted_popularity(train, {"view": 1}).index.tolist() == [5, 3, 9]


def test_3_items_with_equal_timestamps_keep_file_order():
    from scripts.build_artifacts import build_content

    # Many rows share one timestamp, as in the mock catalog. Their order must
    # come from the file, not from the CPU's sort routine.
    items = [907, 3, 512, 88, 41, 700, 15, 260]
    props = pd.DataFrame(
        [(T0, i, "features", "shared") for i in items],
        columns=["timestamp", "itemid", "property", "value"],
    )
    assert build_content(props, min_feature_items=2).item_ids.tolist() == items
