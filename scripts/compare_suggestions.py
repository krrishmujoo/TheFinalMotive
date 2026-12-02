"""Suggestion-quality spike (S3-04): rule-written vs Claude-written suggestions.

    python -m scripts.compare_suggestions            # calls Claude, writes the results
    python -m scripts.compare_suggestions --recheck  # re-checks the saved results, no Claude

The Claude key is read only from ANTHROPIC_API_KEY. Every Claude reply is
saved to docs/spikes/S3-04-results.json with its token usage, so the checks
can be repeated without calling Claude again.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

from src.store_data import load_store
from src.suggestion_check import check_suggestion, product_facts, select_products
from src.suggestions import RULES, store_suggestions

ROOT = Path(__file__).resolve().parents[1]
RESULTS_PATH = ROOT / "docs" / "spikes" / "S3-04-results.json"

MODEL = "claude-opus-5-5"
EFFORT = "medium"
# Claude Opus 5.5 list prices, US dollars per million tokens.
PRICE_PER_MTOK = {"input": 4.00, "output": 20.00}

PATTERNS = list(RULES) + ["other"]

SYSTEM_PROMPT = """You write suggestions for an online store owner about one product.

You are given that product's facts as JSON: its views, add-to-carts and purchases, its conversion rates and the store's average rates, its ratings (overall, earlier, and in the last few days) with the store's average rating, and the complaint themes found in its low-star reviews with example review texts.

Write at most 3 suggestions, only for real weaknesses that the facts show. If nothing is weak, return no suggestions.

Rules:
- Use only the facts given. Every number you write must be one of the given values.
- Write rates as percentages with one decimal (0.0823 is 8.2%) and ratings with one decimal.
- Each suggestion is one or two sentences: the pattern, with its numbers next to the store average, then one concrete thing the owner can check or change.
- Never mention price, cost, discounts, brand, shipping, delivery, competitors, or anything else the facts do not contain.
- Set "pattern" to low_view_to_cart, low_cart_to_purchase, low_rating or falling_rating when the suggestion is about that, and to other otherwise."""

RESPONSE_SCHEMA = {
    "type": "object",
    "properties": {
        "suggestions": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "pattern": {"type": "string", "enum": PATTERNS},
                    "message": {"type": "string"},
                },
                "required": ["pattern", "message"],
                "additionalProperties": False,
            },
        }
    },
    "required": ["suggestions"],
    "additionalProperties": False,
}


def build_user_message(facts: dict) -> str:
    return "Product facts:\n" + json.dumps(facts, indent=2, sort_keys=True)


def claude_suggestions(facts: dict, client) -> dict:
    """One Claude request for one product. Returns the suggestions and usage."""
    response = client.beta.messages.create(
        model=MODEL,
        max_tokens=16000,
        betas=["server-side-fallback-2026-07-01"],
        fallbacks="default",
        output_config={
            "effort": EFFORT,
            "format": {"type": "json_schema", "schema": RESPONSE_SCHEMA},
        },
        system=SYSTEM_PROMPT,
        messages=[{"role": "user", "content": build_user_message(facts)}],
    )

    result = {
        "model": response.model,
        "request_id": getattr(response, "_request_id", None),
        "stop_reason": response.stop_reason,
        "input_tokens": response.usage.input_tokens,
        "output_tokens": response.usage.output_tokens,
        "suggestions": [],
    }
    if response.stop_reason != "end_turn":
        # Refused or cut off: record it rather than guess at a partial reply.
        return result

    text = next(block.text for block in response.content if block.type == "text")
    result["suggestions"] = [
        {"pattern": s["pattern"], "message": s["message"]}
        for s in json.loads(text)["suggestions"]
    ]
    return result


def _checked(suggestions: list[dict], facts: dict) -> list[dict]:
    return [{**s, "check": check_suggestion(s["message"], facts)} for s in suggestions]


def summarize(products: list[dict]) -> dict:
    summary = {}
    for approach in ("rules", "claude"):
        suggestions = [s for p in products for s in p[approach]["suggestions"]]
        numbers = sum(len(s["check"]["numbers"]) for s in suggestions)
        exact = sum(s["check"]["exact"] for s in suggestions)
        derived = sum(s["check"]["derived"] for s in suggestions)
        unsupported = sum(s["check"]["unsupported"] for s in suggestions)
        summary[approach] = {
            "products": len(products),
            "suggestions": len(suggestions),
            "numbers_cited": numbers,
            "exact": exact,
            "derived": derived,
            "unsupported": unsupported,
            "suggestions_with_unsupported_number": sum(1 for s in suggestions if s["check"]["unsupported"]),
            "suggestions_with_uncheckable_topic": sum(1 for s in suggestions if s["check"]["topics"]),
            "products_with_no_suggestion": sum(1 for p in products if not p[approach]["suggestions"]),
        }

    agree = sum(
        1
        for p in products
        if set(p["rule_names"]) <= {s["pattern"] for s in p["claude"]["suggestions"]}
    )
    summary["claude"]["agrees_with_rule"] = agree
    summary["claude"]["other_patterns"] = sum(
        1 for p in products for s in p["claude"]["suggestions"] if s["pattern"] == "other"
    )
    input_tokens = sum(p["claude"].get("input_tokens", 0) for p in products)
    output_tokens = sum(p["claude"].get("output_tokens", 0) for p in products)
    summary["claude"]["input_tokens"] = input_tokens
    summary["claude"]["output_tokens"] = output_tokens
    summary["claude"]["cost_usd"] = round(
        input_tokens / 1e6 * PRICE_PER_MTOK["input"] + output_tokens / 1e6 * PRICE_PER_MTOK["output"], 4
    )
    summary["claude"]["not_end_turn"] = sum(
        1 for p in products if p["claude"].get("stop_reason") not in (None, "end_turn")
    )
    return summary


def run(client) -> dict:
    data = load_store("mock")
    rule_suggestions = store_suggestions(data.events, data.ratings)
    products = []
    for itemid in select_products(rule_suggestions):
        facts = product_facts(data, itemid)
        rules = [
            {"pattern": s["rule"], "message": s["message"]}
            for s in rule_suggestions
            if s["itemid"] == itemid
        ]
        claude = claude_suggestions(facts, client)
        products.append({
            "itemid": itemid,
            "rule_names": [s["pattern"] for s in rules],
            "facts": facts,
            "rules": {"suggestions": _checked(rules, facts)},
            "claude": {**claude, "suggestions": _checked(claude["suggestions"], facts)},
        })
        print(f"{itemid}: {len(rules)} rule, {len(claude['suggestions'])} Claude suggestion(s)", file=sys.stderr)

    return {
        "model": MODEL,
        "effort": EFFORT,
        "system_prompt": SYSTEM_PROMPT,
        "products": products,
        "summary": summarize(products),
    }


def recheck(results: dict) -> dict:
    """Re-run the checker over the saved suggestions and rebuild the summary."""
    products = []
    for p in results["products"]:
        products.append({
            **p,
            "rules": {"suggestions": _checked(
                [{"pattern": s["pattern"], "message": s["message"]} for s in p["rules"]["suggestions"]],
                p["facts"],
            )},
            "claude": {**p["claude"], "suggestions": _checked(
                [{"pattern": s["pattern"], "message": s["message"]} for s in p["claude"]["suggestions"]],
                p["facts"],
            )},
        })
    return {**results, "products": products, "summary": summarize(products)}


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--recheck", action="store_true", help="re-check the saved results only")
    args = parser.parse_args(argv)

    if args.recheck:
        saved = json.loads(RESULTS_PATH.read_text())
        rechecked = recheck(saved)
        print(json.dumps(rechecked["summary"], indent=2))
        return 0 if rechecked["summary"] == saved["summary"] else 1

    if not os.getenv("ANTHROPIC_API_KEY"):
        print("ANTHROPIC_API_KEY is not set.", file=sys.stderr)
        return 2

    import anthropic

    results = run(anthropic.Anthropic(api_key=os.environ["ANTHROPIC_API_KEY"]))
    RESULTS_PATH.parent.mkdir(parents=True, exist_ok=True)
    RESULTS_PATH.write_text(json.dumps(results, indent=2) + "\n")
    print(json.dumps(results["summary"], indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
