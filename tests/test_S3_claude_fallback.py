"""S3 Stores-and-hosting: automatic fallback to the rule-based parser."""

from fastapi.testclient import TestClient

import api.main as api_main
from src.intent import UserIntent

client = TestClient(api_main.app)
REQUEST = {"user_id": 999_999_999, "query": "Show me something popular", "k": 5}


class Broken:
    def __init__(self, *args, **kwargs):
        raise RuntimeError("ANTHROPIC_API_KEY is not set.")


class Down:
    def parse_intent(self, text):
        raise ConnectionError("api.anthropic.com unreachable")


class Works:
    def parse_intent(self, text):
        return UserIntent(popularity_preference="popular")


def test_without_a_claude_key_the_rule_based_parser_answers(monkeypatch):
    monkeypatch.setattr(api_main, "AnthropicProvider", Broken)
    response = client.post("/recommend/intelligent", json=REQUEST)
    assert response.status_code == 200
    body = response.json()
    assert body["intent_parser"] == "rule_based"
    assert body["parsed_intent"]["popularity_preference"] == "popular"
    assert len(body["recommendations"]) > 0


def test_when_claude_fails_mid_request_the_rule_based_parser_answers(monkeypatch):
    monkeypatch.setattr(api_main, "AnthropicProvider", Down)
    response = client.post("/recommend/intelligent", json=REQUEST)
    assert response.status_code == 200
    assert response.json()["intent_parser"] == "rule_based"


def test_claude_is_used_when_it_works(monkeypatch):
    monkeypatch.setattr(api_main, "AnthropicProvider", Works)
    body = client.post("/recommend/intelligent", json=REQUEST).json()
    assert body["intent_parser"] == "claude"
