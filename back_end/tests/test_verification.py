from apps.pipeline.services.normalize import looks_like_bundle, parse_price_number, volumes_match
from apps.pipeline.services.reviews import _count_message, _dedup
from apps.pipeline.services.verification import (
    channel_url_matches,
    is_http_url,
    verify_author,
    verify_ingredient,
    verify_price,
    verify_review_quote,
    verify_url,
)


def test_ingredient_not_in_source_is_rejected():
    assert verify_ingredient("Unobtainium", "Aqua, Glycerin, Niacinamide") is False
    assert verify_ingredient("Glycerin", "Aqua, Glycerin, Niacinamide") is True


def test_review_quote_must_exist_in_source():
    source = "I love this cream. It feels light on the skin."
    assert verify_review_quote("It feels light on the skin.", source) is True
    assert verify_review_quote("This product cured my acne overnight.", source) is False


def test_unseen_url_rejected():
    ok, reason = verify_url("https://incidecoder.com/products/x", {"https://other.com"}, live_check=False)
    assert ok is False
    assert reason == "url_not_seen"


def test_placeholder_url_rejected():
    assert is_http_url("https://example.com/product") is False
    assert is_http_url("javascript:alert(1)") is False


def test_missing_author_becomes_null():
    assert verify_author("Ghost Writer", "Nice product, thanks") is None
    assert verify_author("Ali", "Ali wrote: Nice product") == "Ali"


def test_price_must_exist_in_source():
    assert verify_price(145000, "Narxi 145 000 so'm") is True
    assert verify_price(999999, "Narxi 145 000 so'm") is False


def test_variant_mismatch_volume():
    assert volumes_match("236 ml", "CeraVe Hydrating Cleanser 473 ml") is False
    assert volumes_match("236 ml", "CeraVe Hydrating Cleanser 236 ml") is True


def test_bundle_rejected():
    assert looks_like_bundle("CeraVe набор 2 шт") is True


def test_channel_url_rules():
    assert channel_url_matches("uzum_market", "https://t.me/shop/12") is False
    assert channel_url_matches("uzum_market", "https://uzum.uz/uz/product/abc") is True
    assert channel_url_matches("telegram", "https://t.me/shop/12") is True


def test_partial_review_message():
    assert "faqat 1 tasi" in _count_message(3, 1)


def test_review_limit_and_dedup():
    reviews = [
        {"text": "Great product for dry skin"},
        {"text": "Great product for dry skin"},
        {"text": "Very moisturizing formula"},
    ]
    assert len(_dedup(reviews)) == 2


def test_price_parse_formats():
    assert parse_price_number("145 000 so‘m") == 145000
    assert parse_price_number("145.000 сум") == 145000
    assert parse_price_number("145000 UZS") == 145000
