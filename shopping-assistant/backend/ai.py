"""Shopping-agent orchestration and natural-language intent compatibility layer.

The richer deterministic parser lives in ``advanced_intent``.  This module
retains the original ``interpret_intent`` contract so existing callers and
teammate-owned API code continue to receive the familiar keyword and price
fields while gaining the additional structured shopping plan.
"""
from __future__ import annotations

from typing import Any

try:
    from .advanced_intent import analyze_shopping_request, explain_plan
except ImportError:  # supports running this file directly from backend/
    from advanced_intent import analyze_shopping_request, explain_plan


def interpret_intent(query: str, categories: list[str] | None = None) -> dict[str, Any]:
    """Interpret a request and preserve the legacy search-filter keys."""
    plan = analyze_shopping_request(query, categories or [])
    return {
        **plan,
        "keywords": plan.get("keywords") or (query or "").strip(),
        "min_price": plan.get("min_price"),
        "max_price": plan.get("max_price"),
        "category": plan.get("category"),
        "explanation": explain_plan(plan),
    }


class ShoppingAgent:
    """Orchestrate intent extraction, profile retrieval, search, and ranking."""

    def __init__(self, search_fn, profile_fn, rank_fn):
        self.search_fn = search_fn
        self.profile_fn = profile_fn
        self.rank_fn = rank_fn

    def run(self, query: str, user_id: int, categories: list[str], limit: int = 12):
        intent = interpret_intent(query, categories)
        profile = self.profile_fn(user_id)
        effective_limit = min(max(int(intent.get("requested_count") or limit), 1), limit)
        results = self.search_fn(
            q=intent["keywords"],
            min_price=intent["min_price"],
            max_price=intent["max_price"],
            category=intent["category"],
            limit=effective_limit,
        )
        products = self.rank_fn(results.get("results", []), profile)
        return {
            "query": query,
            "interpretation": intent["explanation"],
            "applied": {k: intent[k] for k in ("keywords", "min_price", "max_price", "category")},
            "intent": intent,
            "personalized": bool(profile),
            "agents": [
                {"name": "Intent Agent", "status": "complete", "task": "Parsed product intent, constraints, preferences, and exclusions."},
                {"name": "Profile Agent", "status": "complete", "task": "Loaded saved shopping preferences."},
                {"name": "Product Research Agent", "status": "complete", "task": "Searched the product catalog using the interpreted request."},
                {"name": "Ranking Agent", "status": "complete", "task": "Applied explainable recommendation signals."},
            ],
            "results": products,
        }
