from apps.pipeline.services.fetcher import telegram_canonical_url, telegram_preview_url
from apps.pipeline.services.normalize import expand_queries, normalize_result_url, query_variants
from apps.pipeline.services.pricing import _queries
from apps.pipeline.services.verification import verify_ingredient, verify_review_quote


def test_telegram_preview_rewrite_keeps_post_id():
    original = "https://t.me/beauty_shop/42"
    assert telegram_preview_url(original) == "https://t.me/s/beauty_shop/42"
    assert telegram_canonical_url("https://t.me/s/beauty_shop/42") == original


def test_query_variants_include_short_and_russian_forms():
    variants = query_variants("CeraVe", "Hydrating Cleanser", "236 ml")
    assert variants[0] == "CeraVe Hydrating Cleanser 236 ml"
    assert "CeraVe Hydrating Cleanser" in variants
    assert any("крем" in item or "умывания" in item or "cerave" in item for item in variants[1:])


def test_expand_queries_respects_module_limit(settings):
    settings.SEARCH_MAX_QUERIES_PER_MODULE = 6
    queries = expand_queries(
        {"brand": "CeraVe", "name": "Hydrating Cleanser", "variant": "236 ml"},
        ["review", "отзыв", "sharh", "site:reddit.com", "site:uzum.uz", "site:t.me", "site:makeup.uz"],
    )
    assert len(queries) == 6
    assert any("236 ml" in query for query in queries)
    assert any("236 ml" not in query for query in queries)


def test_pricing_fallback_queries_cover_channels():
    product = {"brand": "CeraVe", "name": "Hydrating Cleanser", "variant": "236 ml"}
    telegram = _queries("telegram", product)
    uzum = _queries("uzum_market", product)
    independent = _queries("independent_store", product)
    assert any("site:t.me" in query for query in telegram)
    assert any("site:uzum.uz" in query for query in uzum)
    assert any("narxi" in query or "цена" in query or "UZS" in query for query in independent)
    assert len(telegram) <= 6


def test_url_normalization_dedupes_tracking_params():
    a = normalize_result_url("https://www.uzum.uz/product/1/?utm_source=lens")
    b = normalize_result_url("https://uzum.uz/product/1")
    assert a == b


def test_anti_hallucination_invariants_still_hold():
    assert verify_ingredient("Retinol", "Aqua, Glycerin") is False
    assert verify_review_quote("Bu krem juda zo‘r", "Boshqa matn") is False
