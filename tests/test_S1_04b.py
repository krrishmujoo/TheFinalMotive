"""Task tests for S1-04b: rule-based parsing, parser evaluation and intent ranking."""

import pandas as pd
import pytest

from src.intent import UserIntent
from src.intent_ranking import IntentRankingAdjuster
from src.llm.evaluation import evaluate_intent_parser
from src.llm.rule_based_provider import RuleBasedProvider
from tests.fixtures.intent_final_holdout import INTENT_FINAL_HOLDOUT


@pytest.fixture
def parser():
    return RuleBasedProvider()


def _candidates():
    return pd.DataFrame(
        {
            "itemid": [1, 2, 3],
            "max_content_similarity": [0.9, 0.5, 0.1],
            "history_support_count": [2, 1, 0],
            "popularity_score": [100.0, 50.0, 10.0],
        }
    )


# Criterion 1
def test_S1_04b_parses_popularity_brand_and_price(parser):
    intent = parser.parse_intent("Show me popular Nike shoes under $50")

    assert intent.popularity_preference == "popular"
    assert intent.requested_brand == "Nike"
    assert intent.max_price == 50.0
    assert intent.unverifiable_constraints == ["requested_brand", "max_price"]
    assert intent.supported_preferences == ["popularity_preference"]


# Criterion 2
def test_S1_04b_detects_familiar_and_exploratory(parser):
    familiar = parser.parse_intent("something similar to what I usually buy")
    exploratory = parser.parse_intent("something new")

    assert familiar.exploration_preference == "familiar"
    assert exploratory.exploration_preference == "exploratory"
    assert familiar.supported_preferences == ["exploration_preference"]


def test_S1_04b_niche_wins_over_popular(parser):
    intent = parser.parse_intent("niche stuff, not the popular things")

    assert intent.popularity_preference == "niche"


def test_S1_04b_reads_price_range_and_travel(parser):
    intent = parser.parse_intent("between $20 and $40 for travel")

    assert intent.min_price == 20.0
    assert intent.max_price == 40.0
    assert intent.use_case == "travel"
    assert set(intent.unverifiable_constraints) == {"min_price", "max_price", "use_case"}
    assert intent.supported_preferences == []


# Criterion 3
def test_S1_04b_unrecognised_request_gives_empty_intent(parser):
    intent = parser.parse_intent("hello there")

    assert intent == UserIntent(supported_preferences=[], unverifiable_constraints=[])


# Criterion 4
def test_S1_04b_rule_parser_needs_no_api_key(monkeypatch):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)

    intent = RuleBasedProvider().parse_intent("most popular")

    assert intent.popularity_preference == "popular"


# Criterion 5
class _FailsOnSecond:
    def __init__(self):
        self.calls = 0

    def parse_intent(self, text):
        self.calls += 1
        if self.calls == 2:
            raise ValueError("bad reply")
        return UserIntent(popularity_preference="popular")


def test_S1_04b_evaluation_reports_accuracy_and_survives_failures():
    cases = [
        {"text": "a", "expected": {"popularity_preference": "popular"}},
        {"text": "b", "expected": {"popularity_preference": "popular", "requested_brand": None}},
        {"text": "c", "expected": {"popularity_preference": "niche"}},
    ]

    result = evaluate_intent_parser(_FailsOnSecond(), cases)

    assert len(result["cases"]) == 3
    assert result["cases"][0]["success"] is True
    assert result["cases"][0]["field_accuracy"] == 1.0
    assert result["cases"][1]["success"] is False
    assert result["cases"][1]["field_accuracy"] == 0.0
    assert result["cases"][2]["success"] is True
    assert result["cases"][2]["field_accuracy"] == 0.0
    assert result["total_correct_fields"] == 1
    assert result["total_expected_fields"] == 4
    assert result["overall_field_accuracy"] == 0.25


# Criterion 6
def test_S1_04b_final_holdout_shape():
    assert len(INTENT_FINAL_HOLDOUT) == 10
    assert sum(len(case["expected"]) for case in INTENT_FINAL_HOLDOUT) == 26


def test_S1_04b_rule_parser_holdout_score(parser):
    result = evaluate_intent_parser(parser, INTENT_FINAL_HOLDOUT)

    assert result["total_expected_fields"] == 26
    assert result["total_correct_fields"] == 12


# Criterion 7
@pytest.mark.parametrize(
    "intent",
    [
        None,
        UserIntent(),
        UserIntent(exploration_preference="balanced", popularity_preference="neutral"),
    ],
)
def test_S1_04b_no_or_neutral_intent_gives_zero_adjustment(intent):
    result = IntentRankingAdjuster().adjust(_candidates(), intent)

    assert (result["intent_adjustment"] == 0.0).all()


# Criterion 8
def test_S1_04b_popular_and_niche_adjustment():
    adjuster = IntentRankingAdjuster()

    popular = adjuster.adjust(_candidates(), UserIntent(popularity_preference="popular"))
    niche = adjuster.adjust(_candidates(), UserIntent(popularity_preference="niche"))

    assert popular["intent_adjustment"].tolist() == pytest.approx([1.0, 0.5, 0.1])
    assert niche["intent_adjustment"].tolist() == pytest.approx([0.0, 0.5, 0.9])


# Criterion 9
def test_S1_04b_familiar_and_exploratory_adjustment():
    adjuster = IntentRankingAdjuster()

    familiar = adjuster.adjust(_candidates(), UserIntent(exploration_preference="familiar"))
    exploratory = adjuster.adjust(_candidates(), UserIntent(exploration_preference="exploratory"))

    assert familiar["intent_adjustment"].tolist() == pytest.approx([1.1, 0.6, 0.1])
    assert exploratory["intent_adjustment"].tolist() == pytest.approx([0.1, 0.5, 0.9])


# Criterion 10
def test_S1_04b_empty_input_and_input_unchanged():
    adjuster = IntentRankingAdjuster()
    empty = _candidates().iloc[0:0]

    assert adjuster.adjust(empty, UserIntent(popularity_preference="popular")).empty

    candidates = _candidates()
    before = candidates.copy()
    adjuster.adjust(candidates, UserIntent(popularity_preference="popular"))

    pd.testing.assert_frame_equal(candidates, before)
    assert "intent_adjustment" not in candidates.columns
