"""Shopping-agent orchestration and natural-language intent compatibility layer.

The richer deterministic parser lives in advanced_intent. This module
preserves the original interpret_intent contract while exposing advanced
shopping-request fields to existing callers.
"""
from __future__ import annotations

import re
from typing import Any

try:
    from .advanced_intent import (
        analyze_shopping_request,
        explain_plan,
        ATTRIBUTE_TERMS,
    )
except ImportError:
    from advanced_intent import (
        analyze_shopping_request,
        explain_plan,
        ATTRIBUTE_TERMS,
    )


def interpret_intent(
    query: str,
    categories: list[str] | None = None
) -> dict[str, Any]:
    """Interpret a request and preserve legacy and advanced search fields."""

    query = query or ""
    plan = analyze_shopping_request(query, categories or [])

    # Preserve the advanced parser's result while supplying safe defaults.
    result = dict(plan)

    # Explicitly preserve the intent classification.
    # This also protects older parser implementations that omit this field.
    parsed_intent = result.get("intent")

    if not parsed_intent:
        if re.search(
            r"\b(compare|comparison|differences?|side by side)\b",
            query,
            re.IGNORECASE
        ):
            parsed_intent = "product_comparison"
        elif re.search(r"\b(gift|present)\b", query, re.IGNORECASE):
            parsed_intent = "gift_search"
        elif re.search(
            r"\b(alternatives?|replacement)\b",
            query,
            re.IGNORECASE
        ):
            parsed_intent = "find_alternatives"
        else:
            parsed_intent = "product_search"

    result["intent"] = parsed_intent

    # Preserve attribute lists even if an older parser omits them.
    for field in (
        "required_attributes",
        "preferred_attributes",
        "excluded_attributes",
        "preferred_brands",
        "excluded_brands",
        "use_cases",
        "priorities",
        "clarification_questions",
        "warnings",
    ):
        result.setdefault(field, [])

    # Recover recognizable product attributes if the parser did not
    # provide the preferred-attribute field at all.
    if "preferred_attributes" not in plan:
        excluded = {
            str(value).casefold()
            for value in result["excluded_attributes"]
        }
        required = {
            str(value).casefold()
            for value in result["required_attributes"]
        }

        for attribute in sorted(ATTRIBUTE_TERMS):
            if (
                attribute.casefold() not in excluded
                and attribute.casefold() not in required
                and re.search(
                    r"(?<!\w)" + re.escape(attribute) + r"(?!\w)",
                    query,
                    re.IGNORECASE
                )
            ):
                result["preferred_attributes"].append(attribute)

    result["keywords"] = (
        result.get("keywords") or query.strip()
    )
    result["min_price"] = result.get("min_price")
    result["max_price"] = result.get("max_price")
    result["category"] = result.get("category")
    result["explanation"] = explain_plan(result)

    return result


class ShoppingAgent:
    """Orchestrate intent extraction, profile retrieval, search, and ranking."""

    def __init__(self, search_fn, profile_fn, rank_fn):
        self.search_fn = search_fn
        self.profile_fn = profile_fn
        self.rank_fn = rank_fn

    def run(
        self,
        query: str,
        user_id: int,
        categories: list[str],
        limit: int = 12
    ):
        intent = interpret_intent(query, categories)
        profile = self.profile_fn(user_id)

        effective_limit = min(
            max(int(intent.get("requested_count") or limit), 1),
            limit
        )

        results = self.search_fn(
            q=intent["keywords"],
            min_price=intent["min_price"],
            max_price=intent["max_price"],
            category=intent["category"],
            limit=effective_limit,
        )

        products = self.rank_fn(
            results.get("results", []),
            profile
        )

        return {
            "query": query,
            "interpretation": intent["explanation"],
            "applied": {
                key: intent[key]
                for key in (
                    "keywords",
                    "min_price",
                    "max_price",
                    "category"
                )
            },
            "intent": intent,
            "personalized": bool(profile),
            "agents": [
                {
                    "name": "Intent Agent",
                    "status": "complete",
                    "task": "Parsed product intent, constraints, preferences, and exclusions."
                },
                {
                    "name": "Profile Agent",
                    "status": "complete",
                    "task": "Loaded saved shopping preferences."
                },
                {
                    "name": "Product Research Agent",
                    "status": "complete",
                    "task": "Searched the product catalog using the interpreted request."
                },
                {
                    "name": "Ranking Agent",
                    "status": "complete",
                    "task": "Applied explainable recommendation signals."
                },
            ],
            "results": products,
        }
