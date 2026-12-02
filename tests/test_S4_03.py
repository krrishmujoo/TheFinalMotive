"""S4-03 Final-evaluation-retailrocket: held-out evaluation of the full system."""

import json
import math
import pickle

import pandas as pd
import pytest

from scripts.build_reranker_covisitation import load_events
from src.config import PROJECT_ROOT, get_config
from src.evaluation import (
    METRICS,
    POPULATIONS,
    SEGMENTS,
    build_populations,
    check_untouched,
    evaluate,
    ranking_metrics,
    sample_users,
    split_events,
    summarize,
    weighted_summary,
    wilson_interval,
    _FasterContent,
)
from src.recommender import Recommender

DAY = 86_400_000
SEP_01 = 1_441_065_600_000  # 2015-09-01 00:00 UTC
RESULTS = PROJECT_ROOT / "docs" / "evaluation" / "retailrocket_heldout.json"
WRITEUP = PROJECT_ROOT / "docs" / "evaluation" / "FINAL_EVALUATION_RETAILROCKET.md"


def events(rows):
    return pd.DataFrame(rows, columns=["timestamp", "visitorid", "event", "itemid"])


@pytest.fixture(scope="module")
def mock():
    config = get_config("mock")
    all_events = load_events(config)
    before, after = split_events(all_events, config.train_end)
    with open(config.covisitation_path, "rb") as f:
        covisitation = pickle.load(f)
    return config, Recommender(config), before, after, covisitation


# ------------------------------------------------------------------
# AC1: the full system is rerun on the untouched held-out period
# ------------------------------------------------------------------

def test_S4_03_split_puts_the_first_september_millisecond_in_the_held_out_period():
    frame = events([
        (SEP_01 - 1, 1, "view", 10),
        (SEP_01, 1, "view", 11),
        (SEP_01 + DAY, 2, "transaction", 12),
    ])
    before, after = split_events(frame, "2015-09-01")
    assert before["itemid"].tolist() == [10]
    assert after["itemid"].tolist() == [11, 12]


def test_S4_03_populations_define_relevant_items():
    after = events([
        (SEP_01, 1, "view", 10),
        (SEP_01, 1, "addtocart", 11),
        (SEP_01, 2, "view", 20),
        (SEP_01, 3, "transaction", 30),
    ])
    history = {1: {10}, 2: {20}}
    populations = build_populations(after, history)
    assert populations["all_held_out_items"] == {1: {10, 11}, 2: {20}, 3: {30}}
    # Already-seen items are dropped; shopper 2 has nothing new and is left out.
    assert populations["new_items"] == {1: {11}, 3: {30}}
    assert populations["cart_or_purchase"] == {1: {11}, 3: {30}}
    assert set(POPULATIONS) == set(populations)


def test_S4_03_ranking_metrics_by_hand():
    # Relevant items at ranks 2 and 4 of 10; 3 relevant items in all.
    ranked = [1, 7, 2, 8, 3, 4, 5, 6, 9, 10]
    m = ranking_metrics(ranked, {7, 8, 99}, k=10)
    assert m["hit_rate"] == 1.0
    assert m["precision"] == pytest.approx(0.2)
    assert m["recall"] == pytest.approx(2 / 3)
    assert m["mrr"] == pytest.approx(0.5)
    dcg = 1 / math.log2(3) + 1 / math.log2(5)
    ideal = 1 + 1 / math.log2(3) + 1 / math.log2(4)
    assert m["ndcg"] == pytest.approx(dcg / ideal)

    miss = ranking_metrics(ranked, {99}, k=10)
    assert miss == {"hit_rate": 0.0, "precision": 0.0, "recall": 0.0, "mrr": 0.0, "ndcg": 0.0}
    # Only the top k count.
    assert ranking_metrics(ranked, {10}, k=5)["hit_rate"] == 0.0


def test_S4_03_intervals_and_weighted_estimate():
    low, high = wilson_interval(5, 10)
    assert low < 0.5 < high and 0 <= low and high <= 1
    assert wilson_interval(0, 0) == [None, None]

    rows = [{m: v for m in METRICS} for v in (0.0, 1.0, 1.0, 0.0)]
    summary = summarize(rows)
    assert summary["users"] == 4
    assert summary["hit_rate"]["mean"] == 0.5

    by_segment = {
        "a": {"users": 2, **{m: {"mean": 0.0, "se": 0.0} for m in METRICS}},
        "b": {"users": 2, **{m: {"mean": 1.0, "se": 0.0} for m in METRICS}},
    }
    weighted = weighted_summary(by_segment, {"a": 300, "b": 100})
    assert weighted["users_in_population"] == 400
    assert weighted["hit_rate"]["mean"] == pytest.approx(0.25)


def test_S4_03_sampling_is_seeded_and_covers_small_groups():
    users = range(1000)
    assert sample_users(users, 50, 42) == sample_users(reversed(users), 50, 42)
    assert len(sample_users(users, 50, 42)) == 50
    assert sample_users([3, 1, 2], 50, 42) == [1, 2, 3]
    assert sample_users([3, 1, 2], None, 42) == [1, 2, 3]


def test_S4_03_untouched_checks_pass_on_the_mock_store(mock):
    config, recommender, before, after, covisitation = mock
    checks = check_untouched(recommender, before, after, config, covisitation)
    assert set(checks) == {
        "split_dates_in_order", "split_is_clean",
        "shopper_history_from_pre_split_events", "popularity_from_pre_split_events",
        "covisitation_from_pre_history_end_events",
    }
    assert all(c["passed"] for c in checks.values()), checks


def test_S4_03_untouched_check_catches_held_out_events_in_the_artifacts(mock):
    config, recommender, before, after, covisitation = mock
    # Pretend the artifacts were built with the held-out period included.
    leaked_before = pd.concat([before, after.assign(datetime=before["datetime"].max())])
    checks = check_untouched(recommender, leaked_before, after.iloc[0:0], config, covisitation)
    assert not checks["shopper_history_from_pre_split_events"]["passed"]
    assert not checks["popularity_from_pre_split_events"]["passed"]

    # A co-visitation link to an item never seen before the history end fails.
    bad_map = {**covisitation, 999_999_999: [(888_888_888, 1.0)]}
    checks = check_untouched(recommender, before, after, config, bad_map)
    assert not checks["covisitation_from_pre_history_end_events"]["passed"]


def test_S4_03_full_system_runs_on_the_held_out_period(mock):
    config, recommender, before, after, _ = mock
    report = evaluate(recommender, before, after, k=10, max_users_per_segment=15, seed=7)

    assert report["held_out_events"] == len(after)
    assert report["held_out_shoppers"] == after["visitorid"].nunique()
    assert set(report["results"]) == set(POPULATIONS)

    everything = report["results"]["all_held_out_items"]
    sizes = everything["segment_sizes"]
    assert sum(sizes.values()) == after["visitorid"].nunique()
    # New shoppers are all scored; known segments are sampled.
    assert everything["system"]["new_user"]["users"] == sizes["new_user"]
    for segment in ("low_history", "established"):
        assert everything["system"][segment]["users"] == min(15, sizes[segment])
    # New shoppers get the popularity list, so system and baseline agree.
    assert everything["system"]["new_user"]["hit_rate"] == everything["popularity_baseline"]["new_user"]["hit_rate"]
    # On this store the trained system beats popularity for known shoppers.
    assert (everything["system"]["established"]["ndcg"]["mean"]
            > everything["popularity_baseline"]["established"]["ndcg"]["mean"])

    # Conditional metrics only cover shoppers whose pool held a relevant item.
    for segment, retrieval in everything["retrieval"].items():
        coverage = retrieval["candidate_pool_coverage"]
        assert retrieval["system_when_covered"]["users"] == coverage["covered"] <= coverage["users"]

    # The same seed gives the same numbers.
    again = evaluate(recommender, before, after, k=10, max_users_per_segment=15, seed=7)
    again.pop("seconds"), report.pop("seconds")
    assert again == report


def test_S4_03_evaluation_does_not_change_the_recommender(mock):
    _, recommender, before, after, _ = mock
    generate = recommender.candidate_generator.generate
    matrix = recommender.content_model.normalized_item_matrix
    evaluate(recommender, before, after, max_users_per_segment=2)
    assert recommender.candidate_generator.generate == generate
    assert recommender.content_model.normalized_item_matrix is matrix


def test_S4_03_faster_content_lookup_gives_identical_recommendations(mock):
    config, _, _, after, _ = mock
    shoppers = sorted(after["visitorid"].unique())[:25]
    plain, fast = Recommender(config), Recommender(config)
    with _FasterContent(fast):
        for visitor in shoppers:
            a, b = plain.recommend(visitor, k=10), fast.recommend(visitor, k=10)
            assert a["itemid"].tolist() == b["itemid"].tolist()
            assert (a["score"].to_numpy() == b["score"].to_numpy()).all()


# ------------------------------------------------------------------
# AC2: metrics are written up, each with the population it applies to
# ------------------------------------------------------------------

@pytest.fixture(scope="module")
def results():
    if not RESULTS.exists():
        pytest.skip("Retailrocket results not generated yet")
    return json.loads(RESULTS.read_text())


def test_S4_03_results_are_from_september_with_artifacts_untouched(results):
    assert results["store"] == "retailrocket"
    assert results["split"] == "2015-09-01"
    assert results["held_out_from"].startswith("2015-09-01")
    assert all(c["passed"] for c in results["untouched_checks"].values())


def test_S4_03_every_result_names_its_population_and_size(results):
    for name, block in results["results"].items():
        assert block["population"] == POPULATIONS[name]
        for system in ("system", "popularity_baseline"):
            for segment in SEGMENTS:
                assert block[system][segment]["users"] > 0
                assert block[system][segment]["users_in_segment"] >= block[system][segment]["users"]
            assert block[system]["all_shoppers_weighted"]["users_in_population"] == sum(
                block["segment_sizes"].values())
    for metric in METRICS:
        assert metric in results["metric_definitions"]


def test_S4_03_writeup_quotes_the_generated_numbers(results):
    text = WRITEUP.read_text()
    everything = results["results"]["all_held_out_items"]
    for system in ("system", "popularity_baseline"):
        for segment in (*SEGMENTS, "all_shoppers_weighted"):
            hit = everything[system][segment]["hit_rate"]["mean"]
            assert f"{hit:.4f}" in text, (system, segment)
    for heading in ("Population", "new_user", "low_history", "established"):
        assert heading in text
