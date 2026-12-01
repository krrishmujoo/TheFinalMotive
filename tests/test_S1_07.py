"""Task tests for S1-07: the contract between a store and Motive."""

from pathlib import Path

import pytest

from src.snippet_contract import (
    EVENT_COLUMNS,
    GUEST_COOKIE,
    GUEST_ID_MIN,
    ITEM_ATTRIBUTE,
    PLACEHOLDER_DIV,
    SCRIPT_TAG,
    SnippetRecommendation,
    TRACK_FUNCTION,
    VISITOR_ATTRIBUTE,
    build_snippet_response,
    event_to_row,
    new_guest_id,
    parse_event,
    resolve_visitorid,
)

CONTRACT = (Path(__file__).resolve().parents[1] / "docs" / "SNIPPET_CONTRACT.md").read_text()

VALID_VIEW = {"timestamp": 1442004589439, "visitorid": 257597, "event": "view", "itemid": 355908}


def event(**changes):
    payload = dict(VALID_VIEW)
    payload.update(changes)
    return {k: v for k, v in payload.items() if v is not ...}


# Criterion 1
def test_S1_07_contract_shows_the_only_integration_points():
    assert SCRIPT_TAG in CONTRACT
    assert PLACEHOLDER_DIV in CONTRACT
    assert TRACK_FUNCTION in CONTRACT
    assert ITEM_ATTRIBUTE in CONTRACT
    assert "The store's own code never calls the backend." in CONTRACT


# Criterion 1
def test_S1_07_placeholder_is_empty():
    assert PLACEHOLDER_DIV.endswith("></div>")


# Criterion 2
def test_S1_07_logged_in_id_on_page_wins():
    assert VISITOR_ATTRIBUTE in CONTRACT and GUEST_COOKIE in CONTRACT
    assert resolve_visitorid("257597", "12345678") == (257597, False)


# Criterion 2
def test_S1_07_guest_cookie_is_reused():
    assert resolve_visitorid(None, "12345678") == (12345678, False)
    assert resolve_visitorid("not-a-number", "12345678") == (12345678, False)


# Criterion 2
@pytest.mark.parametrize("cookie", [None, "", "abc", "-5", "42", "1.5"])
def test_S1_07_new_guest_id_when_cookie_missing_or_invalid(cookie):
    visitorid, store_in_cookie = resolve_visitorid(None, cookie, lambda: 10_000_007)
    assert (visitorid, store_in_cookie) == (10_000_007, True)


# Criterion 2
def test_S1_07_generated_guest_ids_are_above_retailrocket_ids():
    ids = [new_guest_id() for _ in range(200)]
    assert all(i >= GUEST_ID_MIN for i in ids)
    assert len(set(ids)) == len(ids)


# Criterion 3
@pytest.mark.parametrize(
    "payload",
    [
        VALID_VIEW,
        event(event="addtocart"),
        event(event="transaction"),
        event(event="transaction", transactionid=4000),
    ],
)
def test_S1_07_valid_events_are_accepted(payload):
    parsed = parse_event(payload)
    assert parsed.event == payload["event"]
    assert parsed.itemid == payload["itemid"]


# Criterion 3
@pytest.mark.parametrize(
    "payload",
    [
        event(timestamp=...),
        event(visitorid=...),
        event(event=...),
        event(itemid=...),
        event(price=19.99),
        event(event="purchase"),
        event(event="add-to-cart"),
        event(itemid="355908"),
        event(visitorid=2575.97),
        event(itemid=True),
        event(itemid=-1),
        event(timestamp=1442004589),
        event(transactionid=4000),
        event(event="addtocart", transactionid=4000),
        "not an object",
    ],
)
def test_S1_07_nonstandard_events_are_rejected(payload):
    with pytest.raises(ValueError):
        parse_event(payload)


# Criterion 4
def test_S1_07_event_row_has_the_pipeline_columns():
    assert EVENT_COLUMNS == ("timestamp", "visitorid", "event", "itemid", "transactionid")
    row = event_to_row(parse_event(event(event="transaction", transactionid=4000)))
    assert tuple(row) == EVENT_COLUMNS
    assert row == {
        "timestamp": 1442004589439,
        "visitorid": 257597,
        "event": "transaction",
        "itemid": 355908,
        "transactionid": 4000,
    }
    assert event_to_row(parse_event(VALID_VIEW))["transactionid"] is None


# A response in the shape POST /recommend/intelligent returns.
API_RESPONSE = {
    "user_id": 257597,
    "query": "something different this time",
    "segment": "established",
    "parsed_intent": {"novelty_preference": "high"},
    "recommendations": [
        {"itemid": 355908, "reranker_score": 0.91, "final_score": 1.0, "base_rank": 2, "final_rank": 1},
        {"itemid": 111111, "reranker_score": 0.85, "final_score": 0.8, "base_rank": 1, "final_rank": 2},
        {"itemid": 248676, "reranker_score": 0.40, "final_score": 0.3, "base_rank": 3, "final_rank": 3},
    ],
    "evidence": [{"itemid": 355908}, {"itemid": 248676}],
    "explanations": [
        {
            "itemid": 355908,
            "explanation": "Item 355908 is most similar to item 461686 from your history "
            "with a catalog-property similarity of 0.82.",
        },
        {
            "itemid": 248676,
            "explanation": "Item 248676 was viewed in the same sessions as item 461686.",
        },
    ],
    "unverifiable_constraints": ["requested_brand"],
}


# Criterion 5
def test_S1_07_snippet_response_has_ranked_explained_items():
    response = build_snippet_response(API_RESPONSE)
    assert response.visitorid == 257597
    assert response.segment == "established"
    assert [(r.itemid, r.rank) for r in response.recommendations] == [(355908, 1), (248676, 2)]
    assert response.recommendations[0].explanation == API_RESPONSE["explanations"][0]["explanation"]
    assert response.recommendations[1].explanation == API_RESPONSE["explanations"][1]["explanation"]


# Criterion 5
def test_S1_07_items_without_explanation_are_left_out():
    response = build_snippet_response(API_RESPONSE)
    assert 111111 not in [r.itemid for r in response.recommendations]

    blank = dict(API_RESPONSE, explanations=[{"itemid": 355908, "explanation": "  "}])
    assert build_snippet_response(blank).recommendations == []


# Criterion 5
def test_S1_07_snippet_response_has_no_other_fields():
    data = build_snippet_response(API_RESPONSE).model_dump()
    assert set(data) == {"visitorid", "segment", "recommendations"}
    for item in data["recommendations"]:
        assert set(item) == {"itemid", "rank", "explanation"}
    with pytest.raises(ValueError):
        SnippetRecommendation(itemid=1, rank=1, explanation="x", price=9.99)
