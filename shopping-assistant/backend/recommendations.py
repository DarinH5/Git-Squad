"""Request-aware product ranking and recommendation explanations.

Profile personalization answers "what does this shopper usually like?" while
this module answers "which of these products best satisfies this request?".
Keeping the two signals separate makes recommendation behavior inspectable and
prevents a saved preference from silently overriding an explicit request.
"""
from __future__ import annotations

import re
from typing import Any, Iterable


ATTRIBUTE_SYNONYMS = {
    "waterproof": ("waterproof", "water-resistant", "water resistant", "rainproof", "rain-resistant", "rain resistant"),
    "lightweight": ("lightweight", "ultralight", "light weight", "lightweight"),
    "durable": ("durable", "long-lasting", "long lasting", "reinforced", "rugged"),
    "portable": ("portable", "compact", "travel-size", "travel size"),
    "wireless": ("wireless", "bluetooth", "cordless"),
    "noise-cancelling": ("noise-cancelling", "noise cancelling", "active noise reduction"),
    "insulated": ("insulated", "thermal", "temperature-retaining"),
    "breathable": ("breathable", "ventilated", "mesh upper"),
    "cushioning": ("cushioning", "cushioned", "shock absorption", "padded sole"),
    "comfortable": ("comfortable", "comfort", "ergonomic", "padded"),
    "rechargeable": ("rechargeable", "recharge", "built-in battery"),
    "adjustable": ("adjustable", "custom fit", "customizable"),
    "washable": ("washable", "machine washable", "easy to clean"),
    "vegan": ("vegan", "cruelty-free", "no animal products"),
    "organic": ("organic", "certified organic"),
    "recycled": ("recycled", "recycled materials", "reclaimed materials"),
    "sustainable": ("sustainable", "eco-friendly", "environmentally friendly"),
    "quiet": ("quiet", "silent", "low-noise"),
    "non-slip": ("non-slip", "slip-resistant", "grip", "traction"),
    "shockproof": ("shockproof", "shock-resistant", "impact-resistant"),
}

USE_CASE_SYNONYMS = {
    "running": ("running", "runner", "jogging", "run"),
    "hiking": ("hiking", "hiker", "trail", "outdoor trek"),
    "travel": ("travel", "traveling", "travelling", "carry-on", "luggage"),
    "work": ("work", "office", "professional", "business"),
    "school": ("school", "college", "campus", "student"),
    "gaming": ("gaming", "gamer", "esports", "video game"),
    "photography": ("photography", "photographer", "camera"),
    "everyday use": ("everyday", "daily use", "day-to-day"),
    "camping": ("camping", "camper", "outdoors", "tent"),
    "commuting": ("commuting", "commuter", "transit", "commute"),
}

PRIORITY_WEIGHTS = {
    "price": 1.5,
    "quality": 1.4,
    "durability": 1.4,
    "comfort": 1.3,
    "brand": 1.2,
    "rating": 1.0,
}


def _text(product: dict[str, Any]) -> str:
    """Combine searchable product fields into normalized text."""
    fields = ("title", "description", "category", "brand", "retailer")
    return " ".join(str(product.get(field) or "") for field in fields).casefold()


def _contains_any(text: str, phrases: Iterable[str]) -> bool:
    for phrase in phrases:
        phrase = phrase.casefold().strip()
        if phrase and re.search(r"(?<!\w)" + re.escape(phrase) + r"(?!\w)", text):
            return True
    return False


def _attribute_phrases(attribute: str) -> tuple[str, ...]:
    return ATTRIBUTE_SYNONYMS.get(attribute.casefold(), (attribute.casefold(),))


def _brand_matches(product: dict[str, Any], brands: Iterable[str]) -> bool:
    brand = str(product.get("brand") or "").casefold()
    return any(brand == item.casefold() or item.casefold() in brand for item in brands)


def _price_score(product: dict[str, Any], intent: dict[str, Any]) -> tuple[float, list[str]]:
    price = product.get("price")
    low, high = intent.get("min_price"), intent.get("max_price")
    if price is None or (low is None and high is None):
        return 0.0, []
    try:
        amount = float(price)
    except (TypeError, ValueError):
        return 0.0, []
    if low is not None and amount < low:
        return -18.0, ["Below the requested minimum price"]
    if high is not None and amount > high:
        return -30.0, ["Above your requested maximum price"]
    if low is not None and high is not None:
        span = max(high - low, 1.0)
        position = (amount - low) / span
        # A modest preference for the lower half of a valid range; never let
        # price dominate explicit product fit or quality signals.
        return 8.0 * (1.0 - position), ["Within your requested price range"]
    if high is not None:
        return max(0.0, 10.0 * (1.0 - amount / max(high, 1.0))), ["Within your maximum budget"]
    return 2.0, ["Meets your minimum price requirement"]


def _attribute_score(product_text: str, intent: dict[str, Any]) -> tuple[float, list[str], list[str]]:
    score = 0.0
    reasons: list[str] = []
    missing_required: list[str] = []
    for attribute in intent.get("required_attributes", []):
        if _contains_any(product_text, _attribute_phrases(attribute)):
            score += 12.0
            reasons.append(f"Matches required feature: {attribute}")
        else:
            missing_required.append(attribute)
    for attribute in intent.get("preferred_attributes", []):
        if _contains_any(product_text, _attribute_phrases(attribute)):
            score += 5.0
            reasons.append(f"Matches preferred feature: {attribute}")
    for attribute in intent.get("excluded_attributes", []):
        if _contains_any(product_text, _attribute_phrases(attribute)):
            score -= 40.0
            reasons.append(f"Contains an excluded feature: {attribute}")
    return score, reasons, missing_required


def _use_case_score(product_text: str, intent: dict[str, Any]) -> tuple[float, list[str]]:
    score = 0.0
    reasons: list[str] = []
    for use_case in intent.get("use_cases", []):
        phrases = USE_CASE_SYNONYMS.get(use_case.casefold(), (use_case,))
        if _contains_any(product_text, phrases):
            score += 7.0
            reasons.append(f"Relevant to your {use_case} use case")
    return score, reasons


def _priority_adjustment(intent: dict[str, Any], price_score: float,
                         rating: float, attributes_score: float) -> float:
    """Apply a small, explainable adjustment for explicitly stated priorities."""
    adjustment = 0.0
    for priority in intent.get("priorities", []):
        weight = PRIORITY_WEIGHTS.get(priority.casefold(), 1.0)
        if priority.casefold() == "price":
            adjustment += max(-5.0, min(5.0, price_score)) * (weight - 1.0)
        elif priority.casefold() in ("quality", "durability"):
            adjustment += max(0.0, rating * 1.5) * (weight - 1.0)
        elif priority.casefold() == "comfort":
            adjustment += max(0.0, attributes_score) * 0.08
    return adjustment


def score_product_for_request(product: dict[str, Any], intent: dict[str, Any]) -> dict[str, Any]:
    """Return a copied product enriched with request-fit score and reasons."""
    enriched = dict(product)
    searchable = _text(product)
    score = 0.0
    reasons: list[str] = []

    price_score, price_reasons = _price_score(product, intent)
    score += price_score
    reasons.extend(price_reasons)

    attribute_score, attribute_reasons, missing_required = _attribute_score(searchable, intent)
    score += attribute_score
    reasons.extend(attribute_reasons)
    if missing_required:
        reasons.append("Product listing does not confirm: " + ", ".join(missing_required))
        score -= 8.0 * len(missing_required)

    use_score, use_reasons = _use_case_score(searchable, intent)
    score += use_score
    reasons.extend(use_reasons)

    preferred_brands = intent.get("preferred_brands", [])
    excluded_brands = intent.get("excluded_brands", [])
    if _brand_matches(product, preferred_brands):
        score += 14.0
        reasons.append("Matches one of your requested brands")
    if _brand_matches(product, excluded_brands):
        score -= 100.0
        reasons.append("Brand is explicitly excluded by your request")

    rating = product.get("rating") or 0
    try:
        rating = float(rating)
    except (TypeError, ValueError):
        rating = 0.0
    score += max(0.0, min(5.0, rating)) * 1.5
    if rating:
        reasons.append(f"Customer rating: {rating:.1f}/5")
    score += _priority_adjustment(intent, price_score, rating, attribute_score)

    enriched["request_score"] = round(score, 2)
    enriched["request_reasons"] = reasons
    enriched["missing_required_attributes"] = missing_required
    enriched["excluded_by_request"] = _brand_matches(product, excluded_brands) or any(
        _contains_any(searchable, _attribute_phrases(item))
        for item in intent.get("excluded_attributes", [])
    )
    enriched["request_match"] = not missing_required and not enriched["excluded_by_request"]
    return enriched


def rank_products_for_request(products: list[dict[str, Any]], intent: dict[str, Any],
                              limit: int = 12) -> list[dict[str, Any]]:
    """Rank products by current-request fit, then preserve profile score as tie-breaker.

    Excluded products remain in the response with an explicit flag rather than
    disappearing silently. The frontend can decide whether to hide them or show
    an explanation, and API consumers retain transparency about catalog gaps.
    """
    scored = [score_product_for_request(item, intent) for item in products]
    scored.sort(
        key=lambda item: (
            not item.get("excluded_by_request", False),
            item.get("request_score", 0),
            item.get("personalization_score", 0),
            item.get("rating") or 0,
        ),
        reverse=True,
    )
    return scored[:max(1, min(int(limit), 50))]


def summarize_recommendations(products: list[dict[str, Any]]) -> dict[str, Any]:
    """Summarize result quality and identify when the catalog cannot satisfy intent."""
    total = len(products)
    matched = sum(1 for item in products if item.get("request_match", True))
    excluded = sum(1 for item in products if item.get("excluded_by_request", False))
    missing = sorted({
        attribute
        for item in products
        for attribute in item.get("missing_required_attributes", [])
    })
    if not total:
        message = "No products were found. Try broadening the search or relaxing a constraint."
    elif matched == total:
        message = "All returned products satisfy the request signals available in their listings."
    elif matched:
        message = "Some products do not fully confirm every requested requirement. Review the match explanations."
    else:
        message = "The catalog did not find a confirmed match for every hard requirement."
    return {
        "total": total,
        "matching": matched,
        "excluded": excluded,
        "unconfirmed_required_attributes": missing,
        "message": message,
    }
