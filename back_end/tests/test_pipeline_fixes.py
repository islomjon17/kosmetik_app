import json
from pathlib import Path

import jsonschema
import pytest

from apps.pipeline.services.fetcher import _page_from_html
from apps.pipeline.services.identification import _apply_text_scope_hints
from apps.pipeline.services.llm_client import _parse_and_validate
from apps.pipeline.services.normalize import expand_queries, extract_prices, normalize_result_url, normalize_text
from apps.pipeline.services.orchestrator import _apply_identification, _save_ingredients
from apps.pipeline.services.pricing import _is_non_offer_subpage, _parse_availability
from apps.pipeline.services.schemas import ExtractedIngredients, IdentificationResult, IngredientExplanation
from apps.scans.models import ScanRequest
from apps.scans.serializers import ScanDetailSerializer

SCHEMA = json.loads(Path("schemas/scan_response.schema.json").read_text(encoding="utf-8"))


def test_vitamin_c_skincare_not_marked_out_of_scope():
    parsed = IdentificationResult(
        is_cosmetic=True,
        brand="Revolution Skin",
        name="Vitamin C Cream Polisher",
        category="unknown",
        confidence=0.95,
    )
    res = _apply_text_scope_hints("Revolution Skin Vitamin C Cream Polisher", parsed)
    assert res.category == "skincare"


def test_vitamin_supplement_stays_out_of_scope():
    parsed = IdentificationResult(
        is_cosmetic=True,
        brand="Now",
        name="Vitamin Supplement",
        category="unknown",
        confidence=0.9,
    )
    res = _apply_text_scope_hints("Now Vitamin Supplement 100 capsules", parsed)
    assert res.category == "other"


def test_llm_coerces_product_name_and_nulls_for_identification():
    raw = '{"brand": "CeraVe", "product_name": "Hydrating Cleanser", "volume": "236 ml", "visible_text": null, "candidates": null}'
    parsed = _parse_and_validate(raw, IdentificationResult)
    assert parsed is not None
    assert parsed.brand == "CeraVe"
    assert parsed.name == "Hydrating Cleanser"
    assert parsed.variant == "236 ml"
    assert parsed.visible_text == ""
    assert parsed.candidates == []


def test_llm_coerces_list_response_for_ingredient_explanation():
    raw = '[{"inci_name": "Aqua", "function": "Erituvchi", "benefits": "Namlash", "possible_negative_effects": null}]'
    parsed = _parse_and_validate(raw, IngredientExplanation)
    assert parsed is not None
    assert len(parsed.items) == 1
    assert parsed.items[0].inci_name == "Aqua"


def test_llm_coerces_null_full_inci_text():
    raw = '{"found": false, "ingredients": [], "full_inci_text": null}'
    parsed = _parse_and_validate(raw, ExtractedIngredients)
    assert parsed is not None
    assert parsed.found is False
    assert parsed.full_inci_text == ""


def test_fetcher_extracts_incidecoder_short_list_and_cleans_zero_width():
    html = """
    <html><head><title>CeraVe Hydrating Cleanser</title></head><body>
    <div id="ingredlist-short">Aqua/\u200bWater, Glycerin, Cetearyl Alcohol, [more] Niacinamide [less]</div>
    <p>Ingredients explained</p>
    </body></html>
    """
    page = _page_from_html("https://incidecoder.com/products/x", "https://incidecoder.com/products/x", 200, html)
    assert page.ok is True
    assert "Aqua/Water, Glycerin, Cetearyl Alcohol, Niacinamide" in page.text
    assert "\u200b" not in page.text
    assert "aqua/water" in normalize_text("Aqua/\u200bWater")


def test_fetcher_detects_empty_js_shell_and_challenge():
    shell = _page_from_html("https://www.reddit.com/r/x", "https://www.reddit.com/r/x", 200, "<html><title>Reddit</title><body></body></html>")
    assert shell.ok is False
    challenge = _page_from_html(
        "https://goldapple.ru/x",
        "https://goldapple.ru/x",
        200,
        "<html><title>Gold Apple — checking device</title><body>Checking device...</body></html>",
    )
    assert challenge.ok is False
    assert challenge.error == "blocked"


def test_extract_prices_ignores_years_without_currency():
    assert extract_prices("Updated in 2026, 1500 reviews") == []
    assert extract_prices("Narxi 145 000 so'm") == [145000.0]


def test_expand_queries_covers_site_suffixes_within_limit(settings):
    settings.SEARCH_MAX_QUERIES_PER_MODULE = 6
    queries = expand_queries(
        {"brand": "CeraVe", "name": "Hydrating Cleanser", "variant": "236 ml"},
        ["site:incidecoder.com", "ingredients INCI", "состав", "site:cosdna.com", "site:skinsort.com", "tarkibi"],
    )
    assert len(queries) == 6
    assert any("site:cosdna.com" in q for q in queries)
    assert any("site:skinsort.com" in q for q in queries)


def test_parse_availability_handles_schema_org():
    assert _parse_availability("https://schema.org/OutOfStock") is False
    assert _parse_availability("https://schema.org/InStock") is True
    assert _parse_availability(None) is None


def test_normalize_result_url_strips_srsltid():
    a = normalize_result_url("https://uzum.uz/ru/product/test-123?skuId=5&srsltid=AY6E960")
    b = normalize_result_url("https://uzum.uz/ru/product/test-123?skuId=5")
    assert a == b


def test_instagram_popular_rejected_from_pricing():
    assert _is_non_offer_subpage("instagram", "https://www.instagram.com/popular/axis-y/") is True
    assert _is_non_offer_subpage("instagram", "https://www.instagram.com/p/ABC123/") is False


@pytest.mark.django_db
def test_progressive_mid_scan_response_matches_schema():
    scan = ScanRequest.objects.create(input_type="text", query_text="CeraVe Hydrating Cleanser 236 ml")
    _apply_identification(
        scan,
        {
            "status": "identified",
            "brand": "CeraVe",
            "name": "Hydrating Cleanser",
            "category": "skincare",
            "variant": "236 ml",
            "barcode": "",
            "confidence": 0.95,
            "candidates": [],
            "sources": [],
            "message": "",
            "ocr_text": "",
        },
    )
    scan.status = "fetching_data"
    scan.progress = 55
    scan.reviews_status = "running"
    scan.pricing_status = "running"
    scan.save()
    _save_ingredients(
        scan,
        {
            "status": "found",
            "summary": "Tarkib tayyor.",
            "full_inci_text": "Aqua, Glycerin",
            "items": [
                {
                    "position": 1,
                    "inci_name": "Glycerin",
                    "name_uz": "Glitserin",
                    "function": "Namlantiruvchi",
                    "benefits": "Terini yumshatadi",
                    "possible_negative_effects": None,
                    "source_urls": ["https://incidecoder.com/products/cerave"],
                }
            ],
            "sources": [{"title": "INCIDecoder", "url": "https://incidecoder.com/products/cerave", "domain": "incidecoder.com"}],
            "message": "",
        },
    )
    scan.refresh_from_db()
    payload = ScanDetailSerializer().to_representation(scan)
    jsonschema.Draft202012Validator(SCHEMA).validate(payload)
    assert payload["ingredients"]["status"] == "found"
    assert payload["reviews"]["status"] == "running"
    assert payload["pricing"]["status"] == "running"

