"""Tests for request-specific scoring, exclusions, and result summaries."""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "backend"))

from recommendations import (
    rank_products_for_request,
    score_product_for_request,
    summarize_recommendations,
)


def product(**updates):
    base = {
        "id": 1,
        "title": "Trail Running Shoes",
        "description": "Lightweight waterproof shoes with cushioned soles for running",
        "category": "footwear",
        "brand": "Nike",
        "price": 100.0,
        "rating": 4.5,
        "retailer": "Example Store",
        "personalization_score": 0,
    }
    base.update(updates)
    return base


def intent(**updates):
    base = {
        "keywords": "running shoes",
        "min_price": None,
        "max_price": 150,
        "required_attributes": [],
        "preferred_attributes": [],
        "excluded_attributes": [],
        "preferred_brands": [],
        "excluded_brands": [],
        "use_cases": [],
        "priorities": [],
    }
    base.update(updates)
    return base


def test_product_receives_request_score():
    result = score_product_for_request(product(), intent())
    assert isinstance(result["request_score"], float)
    assert result["request_match"] is True


def test_product_is_not_mutated():
    original = product()
    score_product_for_request(original, intent())
    assert "request_score" not in original


def test_preferred_brand_adds_score():
    result = score_product_for_request(product(), intent(preferred_brands=["Nike"]))
    assert "Matches one of your requested brands" in result["request_reasons"]


def test_non_preferred_brand_does_not_get_brand_bonus():
    result = score_product_for_request(product(brand="Adidas"), intent(preferred_brands=["Nike"]))
    assert "Matches one of your requested brands" not in result["request_reasons"]


def test_excluded_brand_is_flagged():
    result = score_product_for_request(product(brand="Nike"), intent(excluded_brands=["Nike"]))
    assert result["excluded_by_request"] is True
    assert result["request_match"] is False


def test_preferred_attribute_adds_explanation():
    result = score_product_for_request(product(), intent(preferred_attributes=["waterproof"]))
    assert "Matches preferred feature: waterproof" in result["request_reasons"]


def test_required_attribute_matches_synonym():
    item = product(description="Rain-resistant shell for wet weather")
    result = score_product_for_request(item, intent(required_attributes=["waterproof"]))
    assert result["missing_required_attributes"] == []
    assert result["request_match"] is True


def test_required_attribute_missing_is_reported():
    item = product(description="Everyday shoe with a flexible sole")
    result = score_product_for_request(item, intent(required_attributes=["waterproof"]))
    assert result["missing_required_attributes"] == ["waterproof"]
    assert result["request_match"] is False


def test_multiple_required_attributes_are_checked():
    item = product(description="Waterproof hiking boot")
    result = score_product_for_request(
        item, intent(required_attributes=["waterproof", "breathable", "durable"])
    )
    assert result["missing_required_attributes"] == ["breathable", "durable"]


def test_excluded_attribute_is_flagged():
    item = product(description="Lightweight waterproof shoes")
    result = score_product_for_request(item, intent(excluded_attributes=["waterproof"]))
    assert result["excluded_by_request"] is True


def test_price_within_maximum_gets_reason():
    result = score_product_for_request(product(price=90), intent(max_price=100))
    assert "Within your maximum budget" in result["request_reasons"]


def test_price_above_maximum_is_penalized():
    result = score_product_for_request(product(price=150), intent(max_price=100))
    assert "Above your requested maximum price" in result["request_reasons"]
    assert result["request_score"] < score_product_for_request(product(price=80), intent(max_price=100))["request_score"]


def test_price_below_minimum_is_penalized():
    result = score_product_for_request(product(price=30), intent(min_price=50))
    assert "Below the requested minimum price" in result["request_reasons"]


def test_price_inside_range_is_scored():
    result = score_product_for_request(product(price=75), intent(min_price=50, max_price=100))
    assert "Within your requested price range" in result["request_reasons"]


def test_missing_price_does_not_crash():
    result = score_product_for_request(product(price=None), intent(max_price=100))
    assert isinstance(result["request_score"], float)


def test_invalid_price_does_not_crash():
    result = score_product_for_request(product(price="unknown"), intent(max_price=100))
    assert isinstance(result["request_score"], float)


def test_running_use_case_matches_description():
    result = score_product_for_request(product(), intent(use_cases=["running"]))
    assert "Relevant to your running use case" in result["request_reasons"]


def test_hiking_use_case_can_match_trail_listing():
    result = score_product_for_request(product(title="Trail boot", description="Boot for outdoor trek"), intent(use_cases=["hiking"]))
    assert "Relevant to your hiking use case" in result["request_reasons"]


def test_unrelated_use_case_adds_no_reason():
    result = score_product_for_request(product(), intent(use_cases=["photography"]))
    assert not any("photography" in reason for reason in result["request_reasons"])


def test_rating_is_used_as_a_quality_signal():
    high = score_product_for_request(product(rating=5), intent())
    low = score_product_for_request(product(rating=2), intent())
    assert high["request_score"] > low["request_score"]


def test_invalid_rating_is_safe():
    result = score_product_for_request(product(rating="not rated"), intent())
    assert isinstance(result["request_score"], float)


def test_durability_priority_adds_adjustment():
    regular = score_product_for_request(product(rating=4.5), intent())
    prioritized = score_product_for_request(product(rating=4.5), intent(priorities=["durability"]))
    assert prioritized["request_score"] >= regular["request_score"]


def test_comfort_priority_uses_attribute_fit():
    regular = score_product_for_request(product(), intent(preferred_attributes=["cushioning"]))
    prioritized = score_product_for_request(
        product(), intent(preferred_attributes=["cushioning"], priorities=["comfort"])
    )
    assert prioritized["request_score"] >= regular["request_score"]


def test_price_priority_is_supported():
    result = score_product_for_request(product(price=60), intent(max_price=100, priorities=["price"]))
    assert isinstance(result["request_score"], float)


def test_reasons_are_returned_as_a_list():
    result = score_product_for_request(product(), intent(preferred_attributes=["waterproof"]))
    assert isinstance(result["request_reasons"], list)


def test_ranker_orders_higher_request_fit_first():
    products = [product(id=1, brand="Other", description="basic shoes", rating=4.0),
                product(id=2, brand="Nike", description="waterproof shoes", rating=4.0)]
    ranked = rank_products_for_request(products, intent(preferred_brands=["Nike"], preferred_attributes=["waterproof"]))
    assert ranked[0]["id"] == 2


def test_ranker_keeps_excluded_items_flagged():
    products = [product(id=1, brand="Nike"), product(id=2, brand="Adidas")]
    ranked = rank_products_for_request(products, intent(excluded_brands=["Nike"]))
    assert len(ranked) == 2
    assert any(item["excluded_by_request"] for item in ranked)


def test_ranker_uses_profile_score_as_tie_breaker():
    products = [product(id=1, personalization_score=1), product(id=2, personalization_score=20)]
    ranked = rank_products_for_request(products, intent())
    assert ranked[0]["id"] == 2


def test_ranker_uses_rating_as_final_tie_breaker():
    products = [product(id=1, rating=3), product(id=2, rating=4)]
    ranked = rank_products_for_request(products, intent())
    assert ranked[0]["id"] == 2


def test_ranker_respects_limit():
    products = [product(id=n) for n in range(10)]
    assert len(rank_products_for_request(products, intent(), limit=3)) == 3


def test_ranker_enforces_safe_limit_lower_bound():
    assert len(rank_products_for_request([product()], intent(), limit=0)) == 1


def test_empty_rank_input_returns_empty_list():
    assert rank_products_for_request([], intent()) == []


def test_summary_counts_matching_products():
    products = [score_product_for_request(product(id=1), intent()),
                score_product_for_request(product(id=2, description="unknown shoe"), intent(required_attributes=["waterproof"]))]
    summary = summarize_recommendations(products)
    assert summary["total"] == 2
    assert summary["matching"] == 1


def test_summary_counts_exclusions():
    products = [score_product_for_request(product(brand="Nike"), intent(excluded_brands=["Nike"]))]
    assert summarize_recommendations(products)["excluded"] == 1


def test_summary_lists_unconfirmed_required_features():
    products = [score_product_for_request(product(description="plain shoes"), intent(required_attributes=["waterproof"]))]
    assert "waterproof" in summarize_recommendations(products)["unconfirmed_required_attributes"]


def test_summary_handles_empty_results():
    summary = summarize_recommendations([])
    assert summary["total"] == 0
    assert "No products" in summary["message"]


def test_summary_reports_full_match():
    summary = summarize_recommendations([score_product_for_request(product(), intent())])
    assert "All returned products" in summary["message"]


def test_summary_reports_partial_match():
    good = score_product_for_request(product(id=1), intent())
    uncertain = score_product_for_request(product(id=2, description="plain shoe"), intent(required_attributes=["waterproof"]))
    assert "Some products" in summarize_recommendations([good, uncertain])["message"]


def test_brand_match_is_case_insensitive():
    result = score_product_for_request(product(brand="NIKE"), intent(preferred_brands=["nike"]))
    assert "Matches one of your requested brands" in result["request_reasons"]


def test_brand_match_does_not_match_partial_unrelated_brand():
    result = score_product_for_request(product(brand="Nikon"), intent(preferred_brands=["Nike"]))
    assert "Matches one of your requested brands" not in result["request_reasons"]


def test_text_matching_is_case_insensitive():
    result = score_product_for_request(product(description="WATERPROOF footwear"), intent(required_attributes=["waterproof"]))
    assert result["request_match"] is True


def test_synonyms_are_used_for_noise_cancellation():
    result = score_product_for_request(product(description="Active noise reduction headphones"), intent(required_attributes=["noise-cancelling"]))
    assert result["request_match"] is True


def test_synonyms_are_used_for_rechargeable():
    result = score_product_for_request(product(description="Built-in battery powered lamp"), intent(required_attributes=["rechargeable"]))
    assert result["request_match"] is True


def test_excluded_attribute_reason_is_specific():
    result = score_product_for_request(product(description="waterproof shoes"), intent(excluded_attributes=["waterproof"]))
    assert "Contains an excluded feature: waterproof" in result["request_reasons"]


def test_missing_required_feature_reason_is_specific():
    result = score_product_for_request(product(description="basic shoe"), intent(required_attributes=["waterproof"]))
    assert any("does not confirm" in reason for reason in result["request_reasons"])


def test_unknown_attribute_uses_literal_matching():
    result = score_product_for_request(product(description="special reflective finish"), intent(required_attributes=["reflective"]))
    assert result["request_match"] is True


def test_product_fields_can_be_missing():
    result = score_product_for_request({"title": "Simple item"}, intent())
    assert "request_score" in result


def test_recommendation_summary_deduplicates_missing_features():
    products = [
        score_product_for_request(product(id=1, description="plain shoe"), intent(required_attributes=["waterproof"])),
        score_product_for_request(product(id=2, description="plain boot"), intent(required_attributes=["waterproof"])),
    ]
    assert summarize_recommendations(products)["unconfirmed_required_attributes"] == ["waterproof"]
