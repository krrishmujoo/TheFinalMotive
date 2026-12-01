"""Task tests for S1-04: turn a Claude reply into a validated UserIntent."""

import json
from types import SimpleNamespace

import pytest

from src.intent import UserIntent
from src.llm.anthropic_provider import AnthropicProvider
from src.llm.base import LLMProvider
from src.llm.parsing import parse_intent_response
from src.llm.prompts import INTENT_SYSTEM_PROMPT
from src.llm.validation import validate_intent_payload


UNVERIFIABLE_FIELDS = [
    "requested_brand",
    "min_price",
    "max_price",
    "use_case",
    "priority_features",
    "avoid_features",
]


# Criterion 1
def test_S1_04_parses_bare_json_reply():
    intent = parse_intent_response('{"popularity_preference": "niche"}')

    assert isinstance(intent, UserIntent)
    assert intent.popularity_preference == "niche"
    assert "popularity_preference" in intent.supported_preferences
    assert intent.unverifiable_constraints == []


# Criterion 2
def test_S1_04_fenced_reply_matches_bare_json():
    bare = '{"exploration_preference": "exploratory", "popularity_preference": "niche"}'
    fenced = "```json\n" + bare + "\n```"

    assert parse_intent_response(fenced) == parse_intent_response(bare)


# Criterion 3
def test_S1_04_rejects_non_json_reply():
    with pytest.raises(ValueError):
        parse_intent_response("sure, here you go")


def test_S1_04_rejects_json_array_reply():
    with pytest.raises(ValueError):
        parse_intent_response("[1, 2]")


def test_S1_04_rejects_non_string_reply():
    with pytest.raises(TypeError):
        parse_intent_response(None)


# Criterion 4
@pytest.mark.parametrize(
    "payload",
    [
        {"exploration_preference": "random"},
        {"popularity_preference": "random"},
    ],
)
def test_S1_04_rejects_preference_outside_allowed_set(payload):
    with pytest.raises(ValueError):
        validate_intent_payload(payload)


def test_S1_04_accepts_every_allowed_preference_value():
    for exploration in ["familiar", "balanced", "exploratory", None]:
        for popularity in ["popular", "neutral", "niche", None]:
            intent = validate_intent_payload(
                {
                    "exploration_preference": exploration,
                    "popularity_preference": popularity,
                }
            )
            assert intent.exploration_preference == exploration
            assert intent.popularity_preference == popularity


# Criterion 5
@pytest.mark.parametrize(
    "payload",
    [
        {"min_price": -1},
        {"max_price": -5},
        {"min_price": 100, "max_price": 20},
    ],
)
def test_S1_04_rejects_invalid_price_range(payload):
    with pytest.raises(ValueError):
        validate_intent_payload(payload)


# Criterion 6
def test_S1_04_flags_unverifiable_constraints_even_if_reply_omits_them():
    payload = {
        "popularity_preference": "popular",
        "requested_brand": "Nike",
        "min_price": 10,
        "max_price": 50,
        "use_case": "running",
        "priority_features": ["lightweight"],
        "avoid_features": ["bulky"],
        "supported_preferences": ["popularity_preference"],
        "unverifiable_constraints": [],
    }

    intent = validate_intent_payload(payload)

    assert sorted(intent.unverifiable_constraints) == sorted(UNVERIFIABLE_FIELDS)
    for field in UNVERIFIABLE_FIELDS:
        assert field not in intent.supported_preferences
    assert intent.supported_preferences == ["popularity_preference"]


def test_S1_04_rejects_brand_marked_as_supported():
    with pytest.raises(ValueError):
        validate_intent_payload(
            {
                "requested_brand": "Nike",
                "supported_preferences": ["requested_brand"],
            }
        )


# Criterion 7
def test_S1_04_provider_requires_env_key(monkeypatch):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)

    with pytest.raises(RuntimeError, match="ANTHROPIC_API_KEY is not set."):
        AnthropicProvider()


def test_S1_04_provider_uses_env_key(monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test-key-not-real")

    provider = AnthropicProvider()

    assert provider.api_key == "test-key-not-real"


# Criterion 8
class _FakeMessages:
    def __init__(self, content):
        self.content = content
        self.calls = []

    def create(self, **kwargs):
        self.calls.append(kwargs)
        return SimpleNamespace(content=self.content)


def _provider_with_fake_reply(monkeypatch, content):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test-key-not-real")
    provider = AnthropicProvider()
    fake = _FakeMessages(content)
    provider.client = SimpleNamespace(messages=fake)
    return provider, fake


def test_S1_04_parse_intent_returns_validated_intent_from_claude(monkeypatch):
    reply = json.dumps(
        {
            "exploration_preference": "exploratory",
            "popularity_preference": None,
            "requested_brand": "Nike",
        }
    )
    provider, fake = _provider_with_fake_reply(
        monkeypatch,
        [SimpleNamespace(type="text", text=reply)],
    )

    intent = provider.parse_intent("something new, maybe Nike")

    assert intent.exploration_preference == "exploratory"
    assert intent.requested_brand == "Nike"
    assert "requested_brand" in intent.unverifiable_constraints
    assert "requested_brand" not in intent.supported_preferences

    assert len(fake.calls) == 1
    call = fake.calls[0]
    assert call["system"] == INTENT_SYSTEM_PROMPT
    assert "something new, maybe Nike" in call["messages"][0]["content"]


def test_S1_04_parse_intent_raises_when_reply_has_no_text(monkeypatch):
    provider, _ = _provider_with_fake_reply(
        monkeypatch,
        [SimpleNamespace(type="tool_use")],
    )

    with pytest.raises(RuntimeError):
        provider.parse_intent("anything")


# Criterion 9
def test_S1_04_llm_provider_is_abstract():
    with pytest.raises(TypeError):
        LLMProvider()
