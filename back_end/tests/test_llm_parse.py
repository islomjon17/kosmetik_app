from apps.pipeline.services.llm_client import _parse_and_validate
from apps.pipeline.services.schemas import IdentificationResult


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
    parsed = _parse_and_validate(raw, IdentificationResult)
    assert parsed is not None
    assert parsed.brand == "Dior"
    assert parsed.visible_text == "Miss Dior PARFUM"
    assert parsed.category == "other"


def test_parse_maps_fragrance_category_to_other():
    raw = '{"is_cosmetic": true, "brand": "Dior", "name": "Miss Dior", "category": "Fragrance", "confidence": 0.99, "visible_text": "Miss Dior PARFUM"}'
    parsed = _parse_and_validate(raw, IdentificationResult)
    assert parsed is not None
    assert parsed.category == "other"
