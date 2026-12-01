---
id: US-4-T-1
story: US-4
sprint: 1
assignee: Jaisree David Ravikumar
estimate_hours: 4
---

# Turn a Claude reply into a validated UserIntent

## Description
Serves US-4 (Port-intent): shoppers can steer results with a plain-English request. This slice adds the path that turns Claude's JSON reply into a safe, structured `UserIntent`: the intent schema, the prompt, the reply parser, the validator and the Anthropic provider. Claude only produces the intent; it never picks products.

Out of scope: the rule-based parser, the evaluation helpers, the intent-ranking blend, the intent scripts and fixtures, and the holdout run (all in US-4-T-2). Also out of scope: any change to how the recommender or API uses intent.

## Specs
Files added:
- `src/intent.py`, `src/llm/__init__.py`, `src/llm/base.py`, `src/llm/prompts.py`, `src/llm/parsing.py`, `src/llm/validation.py`, `src/llm/anthropic_provider.py`
- `tests/test_intent.py`, `tests/test_intent_parser.py`, `tests/test_llm_base.py`, `tests/test_llm_parsing.py`, `tests/test_llm_validation.py`, `tests/test_anthropic_provider.py`
- `tests/test_US_4_T_1.py` (task tests)

Behavior the task tests check:
- `src.llm.parsing.parse_intent_response(text)`:
  - `'{"popularity_preference": "niche"}'` returns a `UserIntent` with `popularity_preference == "niche"` and `"popularity_preference"` in `supported_preferences`.
  - The same JSON wrapped in a Markdown fence (```` ```json ... ``` ````) gives the same `UserIntent` as the bare JSON.
  - Text that is not JSON (`"sure, here you go"`) raises `ValueError`. A JSON array (`"[1, 2]"`) raises `ValueError`. A non-string (`None`) raises `TypeError`.
- `src.llm.validation.validate_intent_payload(payload)`:
  - `exploration_preference` must be one of `familiar`, `balanced`, `exploratory` or null, and `popularity_preference` one of `popular`, `neutral`, `niche` or null. Any other value (for example `"random"`) raises `ValueError`.
  - A negative `min_price` or `max_price`, or `min_price > max_price`, raises `ValueError`.
  - Brand, price, use case and feature fields that are present (`requested_brand`, `min_price`, `max_price`, `use_case`, `priority_features`, `avoid_features`) are always listed in `unverifiable_constraints` and never in `supported_preferences`, even when the reply leaves them out of `unverifiable_constraints`.
  - A reply that marks `requested_brand` as a supported preference raises `ValueError`.
- `src.llm.anthropic_provider.AnthropicProvider()`:
  - With `ANTHROPIC_API_KEY` unset, it raises `RuntimeError("ANTHROPIC_API_KEY is not set.")`.
  - With `ANTHROPIC_API_KEY` set, it stores that value as `api_key`, and creating it makes no network call.
  - `parse_intent(text)` sends `text` to `client.messages.create` with the intent system prompt and returns the validated `UserIntent` built from the text blocks of the reply. A reply with no text blocks raises `RuntimeError`.
- `src.llm.base.LLMProvider` is abstract: `LLMProvider()` raises `TypeError`.

## Requirements
- The Anthropic key is read only from the `ANTHROPIC_API_KEY` environment variable. No key, `.env` file or other secret is committed.
- Claude's output is used only as a `UserIntent`; nothing in this slice lets the model choose or name products.
- Task tests make no real network calls: the Anthropic client is replaced with a fake in tests.
- No new runtime dependencies; use the `anthropic` and `pytest` versions in `requirements.txt`.
- Existing tests on `main` keep passing.

## Acceptance criteria
1. `parse_intent_response` turns a bare JSON reply into a `UserIntent` with the requested preference marked as supported.
2. A reply wrapped in a Markdown code fence parses to the same `UserIntent` as the bare JSON.
3. A non-JSON reply and a JSON array raise `ValueError`; a non-string reply raises `TypeError`.
4. An exploration or popularity value outside the allowed set raises `ValueError`.
5. A negative price, or a minimum price above the maximum, raises `ValueError`.
6. Brand, price, use case and feature constraints are always flagged in `unverifiable_constraints` and never accepted as supported preferences.
7. `AnthropicProvider()` raises `RuntimeError` when `ANTHROPIC_API_KEY` is unset and uses the environment value when it is set.
8. `AnthropicProvider.parse_intent` returns the validated `UserIntent` from Claude's text reply, and raises `RuntimeError` when the reply has no text.
9. `LLMProvider` cannot be instantiated directly.
10. `tests/test_intent.py`, `tests/test_intent_parser.py`, `tests/test_llm_base.py`, `tests/test_llm_parsing.py`, `tests/test_llm_validation.py` and `tests/test_anthropic_provider.py` pass.
