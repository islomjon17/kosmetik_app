import jsonschema
import pytest

from apps.pipeline.services.fetcher import FetchedPage
from apps.pipeline.services.ingredients import _clean_ingredient_name, _page_matches_product
from apps.pipeline.services.normalize import regional_queries
from apps.pipeline.services.pricing import _parse_regional_price, _run_international
from apps.pipeline.services.reviews import run_reviews
from apps.pipeline.services.schemas import SearchResult
from apps.pipeline.services.search_providers import SerperProvider, TavilyProvider
from apps.pipeline.services.verification import verify_currency_price, verify_review_quote
from apps.scans.models import InternationalOffer
from tests.helpers import make_terminal_scan
from tests.test_contract import SCHEMA, validate


class _DummyResponse:
    def __init__(self, payload):
        self.status_code = 200
        self._payload = payload

    def json(self):
        return self._payload


class _DummyClient:
    def __init__(self, captured, payload):
        self.captured = captured
        self.payload = payload

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def post(self, url, headers=None, json=None):
        self.captured.append(json)
        return _DummyResponse(self.payload)


def test_serper_passes_ru_and_cn_gl(monkeypatch, settings):
    settings.SERPER_API_KEY = "x"
    captured = []

    def factory(*args, **kwargs):
        return _DummyClient(captured, {"organic": []})

    monkeypatch.setattr("apps.pipeline.services.search_providers.httpx.Client", factory)
    SerperProvider().search("CeraVe состав", lang="ru", num=5, gl="ru")
    SerperProvider().search("CeraVe 成分", lang="zh-cn", num=5, gl="cn")
    assert captured[0]["gl"] == "ru"
    assert captured[0]["hl"] == "ru"
    assert captured[1]["gl"] == "cn"
    assert captured[1]["hl"] == "zh-cn"


def test_tavily_scopes_ru_and_cn_queries(monkeypatch, settings):
    settings.TAVILY_API_KEY = "x"
    captured = []

    def factory(*args, **kwargs):
        return _DummyClient(captured, {"results": []})

    monkeypatch.setattr("apps.pipeline.services.search_providers.httpx.Client", factory)
    TavilyProvider().search("Bioaqua крем", lang="ru", gl="ru")
    TavilyProvider().search("Bioaqua 成分", lang="zh-cn", gl="cn")
    assert "site:.ru" in captured[0]["query"]
    assert "site:.cn" in captured[1]["query"]


def test_regional_queries_use_chinese_visible_text(settings):
    settings.SEARCH_REGIONS = ["uz", "ru", "cn"]
    settings.INTERNATIONAL_SEARCH_MAX_QUERIES = 4
    product = {
        "brand": "Bioaqua",
        "name": "Rice Serum",
        "visible_text": "泊泉雅大米精华",
    }
    queries = regional_queries(product, "ingredients")
    assert any(item["gl"] == "ru" and item["hl"] == "ru" for item in queries)
    assert any(item["gl"] == "cn" and "泊泉雅" in item["query"] for item in queries)


def test_regional_queries_respect_enabled_regions(settings):
    settings.SEARCH_REGIONS = ["uz"]
    assert regional_queries({"brand": "CeraVe", "name": "Cleanser"}, "pricing") == []


def test_rub_and_cny_price_verification():
    assert verify_currency_price(1290, "RUB", "Цена 1 290 ₽") is True
    assert verify_currency_price(1290, "RUB", "Цена 1290 руб") is True
    assert verify_currency_price(1290, "RUB", "Цена 1290 сум") is False
    assert verify_currency_price(129, "CNY", "售价 ¥129") is True
    assert verify_currency_price(129, "CNY", "售价 129元") is True
    assert verify_currency_price(129, "CNY", '{"price": 129, "priceCurrency": "CNY"}') is True
    assert verify_currency_price(129, "CNY", "售价 129 сум") is False
    assert _parse_regional_price("Цена 1 290 ₽", "ru") == (1290.0, "RUB")
    assert _parse_regional_price("价格 129元", "cn") == (129.0, "CNY")


def test_ingredient_junk_and_wrong_product_are_rejected():
    assert _clean_ingredient_name("| 水 | 1 |  |  | 溶剂 |") == "水"
    assert _clean_ingredient_name("主要功效成分：9种") is None
    assert _clean_ingredient_name("| 成分名称 | 安全风险 | 活性成分 | 致痘风险 | 使用目的 |") is None
    assert _clean_ingredient_name("Camellia Extract") == "Camellia Extract"
    assert _clean_ingredient_name("Deeply Moisturizes And Cares For Damaged Skin") is None
    assert _clean_ingredient_name("Product Description") is None
    assert _clean_ingredient_name("Glycerin") == "Glycerin"
    page = FetchedPage(
        url="https://m.bevol.cn/product/wrong.html",
        final_url="https://m.bevol.cn/product/wrong.html",
        status=200,
        text="活泉补水精华拍拍乳\n| 水 | 1 |  |  | 溶剂 |",
        title="活泉补水精华拍拍乳",
        ok=True,
    )
    assert _page_matches_product("BIOAQUA", "Camellias Anti-Oxidant Moist Essence Lotion", page) is False
    page.title = "BIOAQUA Camellias Essence"
    page.text = "BIOAQUA Camellias lotion ingredients"
    assert _page_matches_product("BIOAQUA", "Camellias Anti-Oxidant Moist Essence Lotion", page) is True
    page.title = "BIOAQUA Niacinamide Moisturizing Essence"
    page.text = "BIOAQUA niacinamide moisturizing essence ingredients Aqua Glycerin"
    assert _page_matches_product("BIOAQUA", "Camellias Anti-Oxidant Moist Essence Lotion", page) is False
    assert _clean_ingredient_name("Ingredient name") is None
    assert _clean_ingredient_name("what-it-does") is None


def test_review_gate_keeps_original_page_text():
    original = "Крем хорошо увлажняет кожу и не щиплет."
    translated = "Krem terini yaxshi namlaydi va achitmaydi."
    assert verify_review_quote(original, original) is True
    assert verify_review_quote(translated, original) is False


def test_reviews_reject_translated_quote(monkeypatch, settings):
    settings.SEARCH_REGIONS = ["uz", "ru", "cn"]
    original = "Крем хорошо увлажняет кожу и не щиплет после умывания."
    page = FetchedPage(
        url="https://irecommend.ru/content/cerave",
        final_url="https://irecommend.ru/content/cerave",
        status=200,
        text=original + " Автор: Мария. CeraVe Hydrating Cleanser отзыв покупателя.",
        html=original,
        title="CeraVe отзыв",
        ok=True,
    )

    class FakeSearch:
        def search(self, query, *, lang="en", num=10, gl=None):
            return [SearchResult(title="review", url=page.url, snippet="", source="serper")]

    monkeypatch.setattr("apps.pipeline.services.reviews.get_search", lambda: FakeSearch())
    monkeypatch.setattr("apps.pipeline.services.reviews.fetch_page", lambda url: page)
    monkeypatch.setattr(
        "apps.pipeline.services.reviews._extract_reviews",
        lambda brand, name, fetched: [
            {
                "text": "Krem terini yaxshi namlaydi va achitmaydi.",
                "author": "Мария",
                "sentiment": "positive",
                "product_match": True,
            }
        ],
    )
    result = run_reviews(
        {"brand": "CeraVe", "name": "Hydrating Cleanser", "variant": "236 ml"},
        {},
        set(),
    )
    assert result["positive"] == []
    assert result["status"] in {"not_found", "failed"}


def test_international_bot_block_is_skipped(monkeypatch, settings):
    settings.SEARCH_REGIONS = ["uz", "ru", "cn"]
    blocked = FetchedPage(
        url="https://www.ozon.ru/product/cerave",
        final_url="https://www.ozon.ru/product/cerave",
        status=403,
        text="captcha",
        title="Ozon",
        ok=False,
        error="blocked",
    )

    class FakeSearch:
        def search(self, query, *, lang="en", num=10, gl=None):
            return [SearchResult(title="Ozon", url=blocked.url, snippet="", source="serper")]

    monkeypatch.setattr("apps.pipeline.services.pricing.get_search", lambda: FakeSearch())
    monkeypatch.setattr("apps.pipeline.services.pricing.fetch_page", lambda url: blocked)
    offers, skip_logs = _run_international(
        {"brand": "CeraVe", "name": "Hydrating Cleanser", "variant": "236 ml"},
        {},
        set(),
        None,
    )
    assert offers == []
    assert any(item.get("reason") == "blocked_or_login" for item in skip_logs)


@pytest.mark.django_db
def test_international_offers_are_optional_in_api(api_client):
    scan = make_terminal_scan(status="partial", ident_status="identified")
    InternationalOffer.objects.create(
        scan=scan,
        region="ru",
        marketplace="goldapple.ru",
        seller_name="Золотое Яблоко",
        price=1290,
        currency="RUB",
        price_uzs=None,
        url="https://goldapple.ru/cerave-hydrating-cleanser",
    )
    response = api_client.get(f"/api/v1/scans/{scan.id}/")
    data = response.json()
    validate(data)
    jsonschema.Draft202012Validator(SCHEMA).validate(data)
    assert [c["channel"] for c in data["pricing"]["channels"]] == [
        "telegram",
        "instagram",
        "uzum_market",
        "independent_store",
    ]
    offer = data["pricing"]["international_offers"][0]
    assert offer["region"] == "ru"
    assert offer["currency"] == "RUB"
    assert offer["price_uzs"] is None
    assert data["reviews"]["positive"][0]["source_region"] == "global"
