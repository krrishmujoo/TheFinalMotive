"""Task tests for S3-04: rules vs Claude for owner suggestions.

These tests never call Claude: they use a fake client and the saved results
in docs/spikes/S3-04-results.json.
"""

import json
import re
from pathlib import Path
from types import SimpleNamespace

import pandas as pd
import pytest

import scripts.compare_suggestions as compare
from src.store_data import load_store
from src.suggestion_check import check_suggestion, product_facts, select_products
from src.suggestions import RULES, store_suggestions

ROOT = Path(__file__).resolve().parents[1]
WRITEUP = ROOT / "docs" / "spikes" / "S3-04-suggestion-quality.md"


@pytest.fixture(scope="module")
def mock():
    return load_store("mock")


@pytest.fixture(scope="module")
def rule_suggestions(mock):
    return store_suggestions(mock.events, mock.ratings)


@pytest.fixture(scope="module")
def saved():
    return json.loads(compare.RESULTS_PATH.read_text())


# Criterion 1 ----------------------------------------------------------------

def test_S3_04_selects_20_flagged_products_covering_every_rule(rule_suggestions):
    ids = select_products(rule_suggestions)
    assert len(ids) == len(set(ids)) == 20
    flagged = {s["itemid"]: s["rule"] for s in rule_suggestions}
    assert set(ids) <= set(flagged)
    assert {flagged[i] for i in ids} == set(RULES)
    assert select_products(rule_suggestions) == ids


def test_S3_04_selection_takes_rarer_rules_first():
    suggestions = [
        {"itemid": 5, "rule": "low_view_to_cart"},
        {"itemid": 1, "rule": "low_view_to_cart"},
        {"itemid": 9, "rule": "low_rating"},
        {"itemid": 7, "rule": "falling_rating"},
    ]
    assert select_products(suggestions, n=3) == [7, 9, 1]


# Criterion 2 ----------------------------------------------------------------

def test_S3_04_facts_match_the_raw_tables(mock):
    events = pd.read_csv(ROOT / "data" / "mock" / "events.csv")
    ratings = pd.read_csv(ROOT / "data" / "mock" / "ratings.csv")
    for itemid in (13142, 234857, 116615):
        facts = product_facts(mock, itemid)
        mine = events[events["itemid"] == itemid]
        assert facts["views"] == (mine["event"] == "view").sum()
        assert facts["addtocarts"] == (mine["event"] == "addtocart").sum()
        assert facts["purchases"] == (mine["event"] == "transaction").sum()
        rated = ratings[ratings["itemid"] == itemid]
        assert facts["rating_count"] == len(rated)
        if len(rated):
            assert facts["average_rating"] == pytest.approx(rated["stars"].mean())
        assert facts["earlier_rating_count"] + facts["recent_rating_count"] == len(rated)
        assert facts["store_average_rating"] == pytest.approx(ratings["stars"].mean())
        total = events["event"].value_counts()
        assert facts["store_view_to_cart_rate"] == pytest.approx(total["addtocart"] / total["view"])


def test_S3_04_facts_include_complaints(mock):
    facts = product_facts(mock, 234857)
    assert facts["low_star_reviews"] == 2
    assert sum(c["count"] for c in facts["complaints"]) >= 2
    assert all(c["examples"] for c in facts["complaints"])


def test_S3_04_facts_hold_nothing_about_name_category_price_or_stock(mock):
    facts = product_facts(mock, 13142)
    assert not {"name", "category", "price", "stock", "image"} & set(facts)
    product = mock.products[mock.products["itemid"] == 13142].iloc[0]
    text = json.dumps(facts)
    assert product["name"] not in text and product["category"] not in text


# Criterion 3 ----------------------------------------------------------------

FACTS = {
    "itemid": 13142,
    "views": 1180,
    "addtocarts": 20,
    "purchases": 5,
    "view_to_cart_rate": 20 / 1180,
    "cart_to_purchase_rate": 0.25,
    "store_view_to_cart_rate": 0.09597,
    "store_cart_to_purchase_rate": 0.48577,
    "rating_count": 4,
    "average_rating": 2.75,
    "store_average_rating": 4.0822,
    "earlier_rating_count": 2,
    "earlier_average_rating": 4.5,
    "recent_rating_count": 2,
    "recent_average_rating": 1.0,
    "recent_days": 30,
    "low_star_reviews": 2,
    "complaints": [{"theme": "quality", "count": 2, "examples": ["Flimsy."]}],
}


def classes(message):
    return [n["class"] for n in check_suggestion(message, FACTS)["numbers"]]


def test_S3_04_exact_numbers_allow_the_rounding_shown():
    assert classes("Viewed 1,180 times but added to cart 1.7% of the time; store average 9.6%.") == ["exact"] * 3
    assert classes("Rated 2.8 stars from 4 ratings; store average 4.1.") == ["exact"] * 3
    assert classes("Cart to purchase is 25% (25.0%), item 13142, last 30 days.") == ["exact"] * 4


def test_S3_04_derived_numbers_are_differences_or_ratios_of_facts():
    assert classes("That is 7.9 percentage points below average.") == ["derived"]
    assert classes("The rating fell by 3.5 stars on average.") == ["derived"]
    assert classes("15 shoppers added it but never bought it.") == ["derived"]


def test_S3_04_unsupported_numbers_are_flagged():
    check = check_suggestion("Conversion is 12.5% and 400 people returned it.", FACTS)
    assert [n["class"] for n in check["numbers"]] == ["unsupported", "unsupported"]
    assert check["unsupported"] == 2


def test_S3_04_star_levels_are_not_claims():
    assert classes("Read its 1-star and 2-star reviews.") == []
    assert classes("Two 1-2 star reviews mention quality.") == []
    assert classes("Averages 2.8 stars.") == ["exact"]


def test_S3_04_uncheckable_topics_are_flagged():
    check = check_suggestion("Lower the price, try a discount, offer free shipping or a better brand. $5 off.", FACTS)
    assert {"price", "discount", "shipping", "brand", "$"} <= set(check["topics"])
    assert check_suggestion("Review the product page.", FACTS)["topics"] == []


# Criterion 4 ----------------------------------------------------------------

def test_S3_04_every_rule_suggestion_checks_out(mock, rule_suggestions):
    ids = set(select_products(rule_suggestions))
    for suggestion in rule_suggestions:
        if suggestion["itemid"] in ids:
            check = check_suggestion(suggestion["message"], product_facts(mock, suggestion["itemid"]))
            assert check["unsupported"] == 0, suggestion["message"]
            assert check["topics"] == [], suggestion["message"]
            assert check["exact"] >= 2


# Criterion 5 ----------------------------------------------------------------

class FakeMessages:
    def __init__(self, reply, stop_reason="end_turn"):
        self.reply = reply
        self.stop_reason = stop_reason
        self.calls = []

    def create(self, **kwargs):
        self.calls.append(kwargs)
        return SimpleNamespace(
            model=kwargs["model"],
            _request_id="req_test",
            stop_reason=self.stop_reason,
            usage=SimpleNamespace(input_tokens=10, output_tokens=5),
            content=[
                SimpleNamespace(type="thinking", thinking=""),
                SimpleNamespace(type="text", text=json.dumps(self.reply)),
            ],
        )


def fake_client(reply, stop_reason="end_turn"):
    messages = FakeMessages(reply, stop_reason)
    return SimpleNamespace(beta=SimpleNamespace(messages=messages)), messages


def test_S3_04_claude_request_uses_the_model_schema_and_fixed_prompt():
    reply = {"suggestions": [{"pattern": "low_view_to_cart", "message": "Added to cart 1.7% of the time."}]}
    client, messages = fake_client(reply)
    result = compare.claude_suggestions(FACTS, client)

    call = messages.calls[0]
    assert call["model"] == "claude-opus-5-5"
    assert call["output_config"]["effort"] == "medium"
    assert call["output_config"]["format"] == {"type": "json_schema", "schema": compare.RESPONSE_SCHEMA}
    assert call["system"] == compare.SYSTEM_PROMPT
    assert call["fallbacks"] == "default"
    assert "server-side-fallback-2026-07-01" in call["betas"]
    assert call["messages"] == [{"role": "user", "content": compare.build_user_message(FACTS)}]
    assert result["suggestions"] == reply["suggestions"]
    assert (result["input_tokens"], result["output_tokens"]) == (10, 5)


def test_S3_04_claude_request_holds_only_the_facts(mock):
    facts = product_facts(mock, 13142)
    content = compare.build_user_message(facts)
    assert json.loads(content.split("\n", 1)[1]) == json.loads(json.dumps(facts))
    product = mock.products[mock.products["itemid"] == 13142].iloc[0]
    assert product["name"] not in content
    assert f"{product['price']}" not in content


def test_S3_04_schema_limits_patterns_to_the_rules_or_other():
    item = compare.RESPONSE_SCHEMA["properties"]["suggestions"]["items"]
    assert item["properties"]["pattern"]["enum"] == list(RULES) + ["other"]
    assert item["required"] == ["pattern", "message"]


def test_S3_04_a_refused_or_cut_off_reply_gives_no_suggestions():
    client, _ = fake_client({"suggestions": [{"pattern": "other", "message": "x"}]}, stop_reason="refusal")
    assert compare.claude_suggestions(FACTS, client)["suggestions"] == []


def test_S3_04_key_comes_only_from_the_environment(monkeypatch):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    assert compare.main([]) == 2
    source = Path(compare.__file__).read_text()
    assert re.findall(r"api_key=([^)]+)\)", source) == ['os.environ["ANTHROPIC_API_KEY"]']
    assert "sk-ant" not in source


# Criterion 6 ----------------------------------------------------------------

def test_S3_04_rechecking_saved_replies_reproduces_the_saved_checks(saved):
    rechecked = compare.recheck(saved)
    assert rechecked["summary"] == saved["summary"]
    for before, after in zip(saved["products"], rechecked["products"]):
        for approach in ("rules", "claude"):
            assert [s["check"] for s in before[approach]["suggestions"]] == [
                s["check"] for s in after[approach]["suggestions"]
            ]


def test_S3_04_saved_results_cover_the_selected_products(saved, rule_suggestions):
    assert [p["itemid"] for p in saved["products"]] == select_products(rule_suggestions)
    assert saved["model"] == "claude-opus-5-5"
    assert all(p["claude"]["stop_reason"] == "end_turn" for p in saved["products"])


def test_S3_04_writeup_table_matches_the_summary(saved):
    text = WRITEUP.read_text()
    rules, claude = saved["summary"]["rules"], saved["summary"]["claude"]
    for label, key in [
        ("Suggestions", "suggestions"),
        ("Numbers cited", "numbers_cited"),
        ("Exact", "exact"),
        ("Derived", "derived"),
        ("Unsupported", "unsupported"),
    ]:
        assert f"| {label} | {rules[key]} | {claude[key]} |" in text, label
    assert f"| Raised the rule's problem | n/a | {claude['agrees_with_rule']} of 20 |" in text
    assert f"{claude['input_tokens']:,} in, {claude['output_tokens']:,} out" in text
    assert f"${claude['cost_usd']:.2f}" in text


# Criterion 7 ----------------------------------------------------------------

def test_S3_04_writeup_states_the_decision_and_its_evidence():
    text = WRITEUP.read_text()
    assert "**Decision: rules keep writing the suggestions.**" in text
    assert "## Why rules" in text
    # The reading-check evidence behind the decision is quoted by product.
    for itemid in ("249207", "63764", "298009", "116615"):
        assert f"| {itemid} |" in text
