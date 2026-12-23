import json
import logging

from apps.pipeline.services import llm_client
from apps.pipeline.services.prompts.texts import EXPLAIN_INGREDIENTS_SYSTEM, EXTRACT_INGREDIENTS_SYSTEM
from apps.pipeline.services.schemas import (
    ExtractedOffers,
    ExtractedReviews,
    IdentificationResult,
    IngredientExplanation,
)


def test_parse_accepts_gemini_extra_fields_and_list_visible_text():
    raw = """
    {
      "brand": "Dior",
      "name": "Miss Dior Parfum",
      "category": "other",
      "variant": null,
      "volume": null,
      "shade": null,
      "barcode": null,
      "is_cosmetic": true,
      "confidence": 0.98,
      "visible_text": ["Miss Dior", "PARFUM"],
      "candidates": []
    }
    """
    parsed = llm_client._parse_and_validate(raw, IdentificationResult)
    assert parsed is not None
    assert parsed.brand == "Dior"
    assert parsed.visible_text == "Miss Dior PARFUM"
    assert parsed.category == "other"


def test_parse_maps_fragrance_category_to_other():
    raw = '{"is_cosmetic": true, "brand": "Dior", "name": "Miss Dior", "category": "Fragrance", "confidence": 0.99, "visible_text": "Miss Dior PARFUM"}'
    parsed = llm_client._parse_and_validate(raw, IdentificationResult)
    assert parsed is not None
    assert parsed.category == "other"


def test_strict_ignores_extra_normalizes_enums_and_null_lists():
    expl = IngredientExplanation.model_validate(
        {
            "summary": "  Sodda izoh. ",
            "extra_comment": "model explanation",
            "items": None,
        }
    )
    assert expl.items == []
    assert expl.summary == "Sodda izoh."

    offers = ExtractedOffers.model_validate(
        {
            "note": "extra",
            "offers": [
                {
                    "product_title": "CeraVe Cleanser",
                    "price": 185000,
                    "currency": " uzs ",
                    "debug_score": 0.9,
                }
            ],
        }
    )
    assert len(offers.offers) == 1
    assert offers.offers[0].currency == "UZS"

    reviews = ExtractedReviews.model_validate(
        {
            "reviews": [
                {
                    "text": "Zo‘r krem ekan.",
                    "language": " UZ ",
                    "sentiment": " Positive ",
                    "product_match": True,
                }
            ]
        }
    )
    assert reviews.reviews[0].language == "uz"
    assert reviews.reviews[0].sentiment == "positive"


def test_parse_strips_fences_and_prose_extracting_braces():
    raw = (
        "Mana so‘ralgan JSON javob:\n"
        "```json\n"
        '{"summary": "Namlantiradi", "items": [{"inci_name": "Glycerin", "name_uz": "Glitserin", '
        '"function": "Humektant", "benefits": "Namlash", "possible_negative_effects": null}], "extra": 1}\n'
        "```\n"
        "Izoh tugadi."
    )
    parsed = llm_client._parse_and_validate(raw, IngredientExplanation)
    assert parsed is not None
    assert parsed.items[0].inci_name == "Glycerin"


def test_parse_logs_field_error_and_300_char_preview_without_key(caplog, settings):
    settings.LLM_API_KEY = "AIza-secret-should-never-appear"
    long_bad = '{"summary": "ok", "items": [{"name_uz": "no inci_name"}]}' + ("x" * 350)
    with caplog.at_level(logging.WARNING, logger="apps.pipeline"):
        parsed = llm_client._parse_and_validate(long_bad, IngredientExplanation)
    assert parsed is None
    assert caplog.records
    msg = caplog.records[-1].message
    assert "inci_name" in msg
    assert "raw[:300]=" in msg
    assert len(long_bad[:300]) == 300
    assert "AIza-secret" not in msg


def test_chat_json_sets_max_tokens_4096_and_sends_validation_error_on_retry(monkeypatch, settings):
    settings.LLM_API_KEY = "test-key"
    settings.LLM_MODEL = "gemini-3.5-flash-lite"
    captured_payloads = []
    responses = [
        {
            "choices": [
                {
                    "message": {
                        "content": '{"summary": "ok", "items": [{"name_uz": "Glitserin"}]}'
                    }
                }
            ]
        },
        {
            "choices": [
                {
                    "message": {
                        "content": json.dumps(
                            {
                                "summary": "ok",
                                "items": [
                                    {
                                        "inci_name": "Glycerin",
                                        "name_uz": "Glitserin",
                                        "function": "Namlantiruvchi",
                                        "benefits": "Yumshatadi",
                                        "possible_negative_effects": None,
                                    }
                                ],
                            }
                        )
                    }
                }
            ]
        },
    ]

    def fake_post(payload, *, is_vision=False):
        captured_payloads.append(payload)
        return responses.pop(0)

    monkeypatch.setattr(llm_client, "_post", fake_post)
    result = llm_client.chat_json(
        system="Extract",
        user="Glycerin",
        schema=IngredientExplanation,
    )
    assert result.items[0].inci_name == "Glycerin"
    assert len(captured_payloads) == 2
    assert captured_payloads[0]["max_tokens"] >= 4096
    assert captured_payloads[1]["max_tokens"] >= 4096
    retry_user = captured_payloads[1]["messages"][1]["content"]
    assert "inci_name" in retry_user
    assert "faqat shu xatolarni tuzatib toza json qaytar" in retry_user.lower()


def test_ingredient_prompts_include_concrete_json_template():
    assert '"ingredients": ["Aqua", "Glycerin"]' in EXTRACT_INGREDIENTS_SYSTEM
    assert '"inci_name": "Glycerin"' in EXPLAIN_INGREDIENTS_SYSTEM
    assert '"summary":' in EXPLAIN_INGREDIENTS_SYSTEM
    assert '"items":' in EXPLAIN_INGREDIENTS_SYSTEM
