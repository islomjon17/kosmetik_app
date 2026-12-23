import json
import logging
import re
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from urllib.parse import urlparse

from django.conf import settings

from apps.core.enums import CHANNEL_LABELS, ChannelStatus, ModuleStatus, PRICE_CHANNEL_ORDER
from apps.pipeline.services.fetcher import (
    FetchedPage,
    domain_of,
    extract_telegram_posts,
    fetch_page,
    telegram_canonical_url,
    telegram_preview_url,
)
from apps.pipeline.services.llm_client import LLMError, chat_json, llm_configured
from apps.pipeline.services.normalize import (
    dedupe_by_url,
    expand_queries,
    extract_prices,
    extract_volume,
    international_regions,
    looks_like_bundle,
    parse_price_number,
    price_appears_in_text,
    regional_queries,
    tokenize,
    volumes_match,
)
from apps.pipeline.services.prompts.texts import EXTRACT_OFFERS_SYSTEM, MATCH_OFFER_SYSTEM
from apps.pipeline.services.schemas import ExtractedOffers, OfferMatch, SearchResult
from apps.pipeline.services.search_providers import SearchError, get_search
from apps.pipeline.services.verification import (
    channel_url_matches,
    verify_currency_price,
    verify_price,
    verify_url,
)

logger = logging.getLogger("apps.pipeline")

FOREIGN_BLOCK = (
    "amazon.",
    "ebay.",
    "aliexpress.",
    "wildberries.",
    "ozon.",
    "iherb.",
    "sephora.",
    "ulta.",
    "sweetcare.",
    "lookfantastic.",
    "niceonesa.",
    "market.yandex.",
    "ubuy.",
)
PRICE_SIGNAL_RE = re.compile(
    r"(?:\d[\d\s\u00a0.,]{2,}\s*(?:so['’`]?m|som|sum|сум|uzs|ming|\$|usd|₽|руб)|(?:narx|narxi|цена|price|стоимость|скидк)\D{0,15}\d{3,})",
    re.IGNORECASE,
)


def run_pricing(
    product: dict,
    pages_out: dict[str, FetchedPage],
    seen_urls: set[str],
    seed_urls: list[str] | None = None,
    *,
    deadline: float | None = None,
) -> dict:
    channels_by_name: dict[str, dict] = {}
    pool = ThreadPoolExecutor(max_workers=5)
    channel_deadline = deadline or (time.monotonic() + 50)
    futures = {
        pool.submit(_run_channel, channel, product, pages_out, seen_urls, seed_urls or [], channel_deadline): channel
        for channel in PRICE_CHANNEL_ORDER
    }
    intl_future = pool.submit(_run_international, product, pages_out, seen_urls, channel_deadline)
    international_offers: list[dict] = []
    skip_logs: list[dict] = []
    try:
        wait_timeout = max(5.0, channel_deadline - time.monotonic() + 4.0)
        for future in as_completed(list(futures) + [intl_future], timeout=wait_timeout):
            if future is intl_future:
                try:
                    international_offers, skip_logs = future.result()
                except Exception:
                    logger.exception("International pricing failed")
                    skip_logs = [{"reason": "international_failed"}]
                continue
            channel = futures[future]
            try:
                channels_by_name[channel] = future.result()
            except Exception as exc:
                logger.exception("Channel %s failed", channel)
                label = CHANNEL_LABELS[channel]
                channels_by_name[channel] = _channel_result(
                    channel,
                    ChannelStatus.FAILED,
                    None,
                    f"Tekshirib bo‘lmadi: {label} manbalarini yuklashda xatolik yuz berdi.",
                )
    except TimeoutError:
        for future, channel in futures.items():
            if channel not in channels_by_name:
                label = CHANNEL_LABELS[channel]
                channels_by_name[channel] = _channel_result(
                    channel,
                    ChannelStatus.FAILED,
                    None,
                    f"Tekshirib bo‘lmadi: {label} manbalarini yuklashda xatolik yuz berdi.",
                )
        if not intl_future.done():
            skip_logs.append({"reason": "international_timeout"})
        elif not international_offers and not skip_logs:
            try:
                international_offers, skip_logs = intl_future.result(timeout=0)
            except Exception:
                skip_logs = [{"reason": "international_timeout"}]
    finally:
        pool.shutdown(wait=False, cancel_futures=True)

    channels = [channels_by_name[ch] for ch in PRICE_CHANNEL_ORDER]
    found_offers = []
    any_failed = False
    any_search_ok = False
    for result in channels:
        if result["status"] == ChannelStatus.FOUND and result["offer"]:
            found_offers.append(result)
            any_search_ok = True
        elif result["status"] == ChannelStatus.NOT_FOUND:
            any_search_ok = True
        elif result["status"] == ChannelStatus.FAILED:
            any_failed = True

    best = None
    if found_offers:
        cheapest = min(found_offers, key=lambda c: c["offer"]["price"])
        best = {
            "channel": cheapest["channel"],
            "price": cheapest["offer"]["price"],
            "currency": "UZS",
            "seller_name": cheapest["offer"]["seller_name"],
            "url": cheapest["offer"]["url"],
        }

    if len(found_offers) == 4:
        status = ModuleStatus.FOUND
        message = ""
    elif found_offers:
        status = ModuleStatus.PARTIAL
        message = f"4 ta kanaldan {len(found_offers)} tasida tasdiqlangan taklif topildi."
    elif any_failed and not any_search_ok:
        status = ModuleStatus.FAILED
        message = "Narx manbalarini tekshirib bo‘lmadi."
    else:
        status = ModuleStatus.NOT_FOUND
        message = "4 ta kanalning hech birida tasdiqlangan xarid taklifi topilmadi."

    return {
        "status": status,
        "currency": "UZS",
        "channels": channels,
        "best_overall": best,
        "message": message,
        "international_offers": international_offers,
        "skip_logs": skip_logs,
    }


def _is_non_offer_subpage(channel: str, url: str) -> bool:
    path = (urlparse(url).path or "").lower().rstrip("/")
    if channel == "uzum_market":
        return path.endswith("/reviews") or "/product/" not in path
    if channel == "instagram":
        return path.startswith("/popular") or path.startswith("/explore") or path.startswith("/tags")
    return False


def _run_channel(
    channel: str,
    product: dict,
    pages_out,
    seen_urls,
    seed_urls: list[str],
    deadline: float | None = None,
) -> dict:
    label = CHANNEL_LABELS[channel]
    queries = _queries(channel, product)
    results = [
        SearchResult(title=url, url=url, snippet="", source="lens")
        for url in seed_urls
        if url.startswith("http") and channel_url_matches(channel, url)
    ]
    search_error = False
    try:
        search = get_search()
        for query in queries:
            if deadline and time.monotonic() >= deadline:
                break
            try:
                results.extend(search.search(query, num=8))
            except SearchError:
                search_error = True
    except SearchError:
        search_error = True

    results = dedupe_by_url(results, lambda item: item.url)
    if not results and search_error:
        return _channel_result(
            channel,
            ChannelStatus.FAILED,
            None,
            f"Tekshirib bo‘lmadi: {label} manbalarini yuklashda xatolik yuz berdi.",
        )

    candidates = []
    fetch_attempts = 0
    fetch_ok = 0
    blocked = 0
    for item in results:
        if deadline and time.monotonic() >= deadline:
            break
        if fetch_attempts >= 6:
            break
        if len([c for c in candidates if c["in_stock"] is not False]) >= 2:
            break
        url = item.url
        seen_urls.add(url)
        if not channel_url_matches(channel, url):
            continue
        if _is_non_offer_subpage(channel, url):
            continue
        if channel == "independent_store" and not _looks_uzbek_store(url, item.title + " " + item.snippet):
            continue
        fetch_attempts += 1
        fetch_url = telegram_preview_url(url) if channel == "telegram" else url
        page = fetch_page(fetch_url)
        pages_out[page.final_url or url] = page
        if page.final_url:
            seen_urls.add(page.final_url)
        if page.error == "blocked":
            blocked += 1
            continue
        if not page.ok:
            continue
        fetch_ok += 1
        offers = _extract_offers(channel, product, page, seen_urls)
        for offer in offers:
            verified = _verify_offer(channel, product, offer, page, seen_urls)
            if verified:
                candidates.append(verified)

    if candidates:
        in_stock = [c for c in candidates if c["in_stock"] is not False]
        pool = in_stock or candidates
        best = min(pool, key=lambda c: c["price"])
        return _channel_result(channel, ChannelStatus.FOUND, best, "")

    if fetch_attempts and fetch_ok == 0 and blocked < fetch_attempts:
        return _channel_result(
            channel,
            ChannelStatus.FAILED,
            None,
            f"Tekshirib bo‘lmadi: {label} manbalarini yuklashda xatolik yuz berdi.",
        )
    return _channel_result(
        channel,
        ChannelStatus.NOT_FOUND,
        None,
        f"Topilmadi: bu mahsulot bo‘yicha {label}da tasdiqlangan xarid taklifi topilmadi.",
    )


def _queries(channel: str, product: dict) -> list[str]:
    if channel == "uzum_market":
        return expand_queries(product, ["site:uzum.uz", "site:uzum.uz narx", "site:uzum.uz цена"])
    if channel == "telegram":
        return expand_queries(product, ["site:t.me narxi", "site:t.me цена", "site:t.me"])
    if channel == "instagram":
        return expand_queries(product, ["site:instagram.com narxi", "site:instagram.com цена", "site:instagram.com"])
    return expand_queries(
        product,
        ["narxi UZS", "купить Ташкент", "цена сум", "so'm"],
    )


def _looks_uzbek_store(url: str, text: str) -> bool:
    host = domain_of(url)
    if any(bad in host for bad in FOREIGN_BLOCK):
        return False
    if host.endswith(".uz"):
        return True
    hay = (text or "").lower()
    return any(token in hay for token in ("toshkent", "ташкент", "uzbekistan", "узбекистан", "so'm", "so‘m", "сум", "uzs"))


def _has_price_signal(page: FetchedPage) -> bool:
    if page.json_ld or page.microdata:
        return True
    if page.open_graph.get("product:price:amount") or page.open_graph.get("og:price:amount"):
        return True
    return bool(PRICE_SIGNAL_RE.search(page.text or ""))


def _dedupe_page_offers(offers: list[dict]) -> list[dict]:
    seen: set[tuple] = set()
    unique: list[dict] = []
    for offer in offers:
        price = offer.get("price") or 0
        key = (round(float(price)), (offer.get("currency") or "UZS").upper(), (offer.get("seller_name") or "").strip().lower())
        if key in seen:
            continue
        seen.add(key)
        unique.append(offer)
    return unique


def _extract_offers(channel: str, product: dict, page: FetchedPage, seen_urls: set[str]) -> list[dict]:
    if channel == "telegram":
        tg_offers = _telegram_post_offers(product, page, seen_urls)
        if tg_offers:
            return _dedupe_page_offers(tg_offers)

    offers = _json_ld_offers(page)
    offers.extend(_structured_offers(page))
    offers.extend(_heuristic_offers(page))
    if llm_configured() and _has_price_signal(page) and not (channel == "uzum_market" and offers):
        try:
            parsed = chat_json(
                system=EXTRACT_OFFERS_SYSTEM,
                user=(
                    f"Mahsulot: {product['brand']} {product['name']} {product.get('variant') or ''}\n"
                    f"Kanal: {channel}\n"
                    f"Sahifa URL: {page.final_url or page.url}\n"
                    f'Sahifa matni:\n"""{page.text[: settings.LLM_MAX_PAGE_CHARS]}"""'
                ),
                schema=ExtractedOffers,
            )
            offers.extend([o.model_dump() for o in parsed.offers])
        except LLMError as exc:
            logger.info("Offer LLM extract failed: %s", exc)
    return _dedupe_page_offers(offers)


def _telegram_post_offers(product: dict, page: FetchedPage, seen_urls: set[str]) -> list[dict]:
    posts = extract_telegram_posts(page.html)
    if not posts:
        return []
    brand_tokens = tokenize(product.get("brand") or "")
    name_tokens = tokenize(product.get("name") or "")
    found: list[dict] = []
    for post in posts:
        post_text = post["text"]
        post_tokens = tokenize(post_text)
        if brand_tokens and not (brand_tokens & post_tokens):
            continue
        if name_tokens and len(name_tokens & post_tokens) == 0:
            continue
        prices = extract_prices(post_text)
        if not prices:
            continue
        post_url = post.get("post_url") or telegram_canonical_url(page.url)
        seen_urls.add(post_url)
        seller = post.get("channel_name") or _seller_from_url("telegram", post_url)
        found.append(
            {
                "product_title": post_text.splitlines()[0][:200],
                "price": prices[0],
                "currency": "UZS",
                "seller_name": seller,
                "in_stock": None,
                "variant_text": post_text[:300],
                "override_url": post_url,
            }
        )
    if found or not llm_configured() or not _has_price_signal(page):
        return found
    return []


def _parse_availability(raw_val) -> bool | None:
    if not raw_val:
        return None
    low = str(raw_val).lower()
    if "outofstock" in low or "out of stock" in low or "soldout" in low:
        return False
    if "instock" in low or "in stock" in low:
        return True
    return None


def _json_ld_offers(page: FetchedPage) -> list[dict]:
    found = []
    for block in page.json_ld:
        types = block.get("@type")
        type_list = types if isinstance(types, list) else [types]
        if not any(t in {"Product", "Offer", "AggregateOffer"} for t in type_list if t):
            offers = block.get("offers")
        else:
            offers = block.get("offers") or block
        if isinstance(offers, dict):
            offers = [offers]
        if not isinstance(offers, list):
            continue
        title = block.get("name") or page.title
        for offer in offers:
            if not isinstance(offer, dict):
                continue
            price = parse_price_number(str(offer.get("price") or offer.get("lowPrice") or ""))
            currency = (offer.get("priceCurrency") or "UZS").upper()
            seller = offer.get("seller")
            if isinstance(seller, dict):
                seller = seller.get("name")
            in_stock = _parse_availability(offer.get("availability"))
            if price:
                found.append(
                    {
                        "product_title": title or "",
                        "price": price,
                        "currency": currency if currency in {"UZS", "USD", "RUB"} else "other",
                        "seller_name": seller,
                        "in_stock": in_stock,
                        "variant_text": title or "",
                    }
                )
    return found


def _structured_offers(page: FetchedPage) -> list[dict]:
    found = []
    og_price = (
        page.open_graph.get("product:price:amount")
        or page.open_graph.get("og:price:amount")
        or ""
    )
    og_currency = (
        page.open_graph.get("product:price:currency")
        or page.open_graph.get("og:price:currency")
        or "UZS"
    ).upper()
    parsed = parse_price_number(str(og_price))
    if parsed:
        found.append(
            {
                "product_title": page.open_graph.get("og:title") or page.title or "",
                "price": parsed,
                "currency": og_currency if og_currency in {"UZS", "USD", "RUB"} else "other",
                "seller_name": page.open_graph.get("og:site_name"),
                "in_stock": _parse_availability(page.open_graph.get("product:availability")),
                "variant_text": page.title or "",
            }
        )
    for item in page.microdata:
        price = parse_price_number(str(item.get("price") or ""))
        if not price:
            continue
        currency = (item.get("priceCurrency") or "UZS").upper()
        found.append(
            {
                "product_title": item.get("name") or page.title or "",
                "price": price,
                "currency": currency if currency in {"UZS", "USD", "RUB"} else "other",
                "seller_name": item.get("seller") or item.get("brand"),
                "in_stock": _parse_availability(item.get("availability")),
                "variant_text": item.get("name") or "",
            }
        )
    return found


def _heuristic_offers(page: FetchedPage) -> list[dict]:
    prices = extract_prices(page.text)
    if not prices:
        return []
    url = page.final_url or page.url
    seller = (page.open_graph.get("og:site_name") or "").strip()
    if not seller:
        title = (page.title or "").strip()
        if title and len(title) <= 45:
            seller = title
        elif title and " - " in title and len(title.rsplit(" - ", 1)[-1].strip()) <= 35:
            seller = title.rsplit(" - ", 1)[-1].strip()
        else:
            seller = domain_of(url)
    return [
        {
            "product_title": page.title or "",
            "price": prices[0],
            "currency": "UZS",
            "seller_name": seller,
            "in_stock": None,
            "variant_text": page.title or "",
        }
    ]


def _verify_offer(channel: str, product: dict, offer: dict, page: FetchedPage, seen_urls: set[str]) -> dict | None:
    url = offer.get("override_url") or page.final_url or page.url
    if channel == "telegram":
        url = telegram_canonical_url(url)
    if not channel_url_matches(channel, url) and not channel_url_matches(channel, page.url):
        return None
    price = float(offer.get("price") or 0)
    currency = (offer.get("currency") or "UZS").upper()
    original_price = price
    original_currency = currency
    uzs = _to_uzs(price, currency)
    if uzs is None or uzs < 5000:
        return None
    seller = (offer.get("seller_name") or "").strip()
    if not seller:
        if channel == "uzum_market" and "uzum" in f"{url} {page.title} {page.text}".lower():
            seller = "Uzum Market"
        else:
            return None
    title = offer.get("product_title") or page.title or ""
    offer_variant = f"{title} {offer.get('variant_text') or ''}".strip()
    if looks_like_bundle(offer_variant) and not looks_like_bundle(
        f"{product.get('name')} {product.get('variant') or ''}"
    ):
        return None
    if extract_volume(offer_variant):
        if not volumes_match(product.get("variant"), offer_variant):
            return None
    elif not volumes_match(product.get("variant"), page.text[:400]):
        return None
    page_blob = (
        f"{page.text}\n{page.html}\n{json.dumps(page.json_ld, ensure_ascii=False)}\n"
        f"{json.dumps(page.open_graph, ensure_ascii=False)}\n{json.dumps(page.microdata, ensure_ascii=False)}"
    )
    if not verify_price(original_price, page_blob) and not verify_price(uzs, page_blob):
        return None
    if seller.lower() not in page_blob.lower() and seller not in {page.title, "Uzum Market"}:
        host_seller = _seller_from_url(channel, url)
        if host_seller and host_seller.lower() in (seller.lower(), url.lower()):
            seller = seller or host_seller
        elif seller.lower() not in url.lower() and seller.lower() not in (page.title or "").lower():
            return None
    ok, _ = verify_url(url, seen_urls, live_check=False)
    if not ok:
        seen_urls.add(url)
        ok, _ = verify_url(url, seen_urls, live_check=False)
        if not ok:
            return None
    if not _product_tokens_match(product, title + " " + page.title):
        if not _llm_match(product, title, offer.get("variant_text") or ""):
            return None
    elif llm_configured():
        if not _llm_match(product, title, offer.get("variant_text") or "", fallback=True):
            return None
    final_url = url if channel_url_matches(channel, url) else telegram_canonical_url(page.url)
    return {
        "price": uzs,
        "currency": "UZS",
        "original_price": original_price,
        "original_currency": original_currency,
        "seller_name": seller,
        "product_title": title,
        "matched_variant": product.get("variant") or "",
        "url": final_url,
        "in_stock": offer.get("in_stock"),
        "checked_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
    }


def _product_tokens_match(product: dict, text: str) -> bool:
    needed = tokenize(f"{product.get('brand', '')} {product.get('name', '')}")
    hay = tokenize(text)
    if not needed:
        return False
    overlap = needed & hay
    return len(overlap) >= max(1, min(2, len(needed)))


def _llm_match(product: dict, title: str, variant_text: str, fallback: bool = False) -> bool:
    if not llm_configured():
        return fallback or _product_tokens_match(product, title)
    try:
        parsed = chat_json(
            system=MATCH_OFFER_SYSTEM,
            user=(
                f"So‘ralgan: {product.get('brand')} {product.get('name')} {product.get('variant') or ''}\n"
                f"Taklif: {title}\nVariant: {variant_text}"
            ),
            schema=OfferMatch,
        )
        return parsed.match == "exact"
    except LLMError:
        return fallback


def _to_uzs(price: float, currency: str) -> float | None:
    currency = (currency or "UZS").upper()
    if currency == "UZS":
        return float(price)
    if currency == "USD":
        rate = settings.USD_TO_UZS_RATE
        if not rate:
            return None
        try:
            return float(price) * float(rate)
        except ValueError:
            return None
    return None


def _seller_from_url(channel: str, url: str) -> str:
    host = domain_of(url)
    if channel == "telegram" and "t.me/" in url:
        return url.split("t.me/", 1)[-1].split("/")[0]
    if channel == "instagram":
        return host
    return host


def _channel_result(channel: str, status: str, offer: dict | None, message: str) -> dict:
    return {
        "channel": channel,
        "channel_label": CHANNEL_LABELS[channel],
        "status": status,
        "offer": offer,
        "message": message,
    }


RU_MARKET_HOSTS = (
    "goldapple.ru",
    "letu.ru",
    "rivegauche.ru",
    "randewoo.ru",
    "ozon.ru",
    "wildberries.ru",
    "market.yandex.ru",
)
CN_MARKET_HOSTS = ("jd.com", "tmall.com", "taobao.com", "vip.com")
RUB_PRICE_RE = re.compile(
    r"(?:(?P<a>\d{1,3}(?:[ \u00a0]\d{3})+|\d+)(?:[.,]\d{1,2})?\s*(?:₽|руб(?:\.|лей|ля|ль)?)|(?:₽|руб)\s*(?P<b>\d{1,3}(?:[ \u00a0]\d{3})+|\d+))",
    re.IGNORECASE,
)
CNY_PRICE_RE = re.compile(
    r"(?:(?:¥|￥|CNY|RMB)\s*(?P<a>\d+(?:[.,]\d{1,2})?)|(?P<b>\d+(?:[.,]\d{1,2})?)\s*(?:元|¥|￥))",
    re.IGNORECASE,
)


BOT_PAGE_MARKERS = (
    "captcha",
    "are you a robot",
    "verify you are human",
    "подтвердите, что вы не робот",
    "я не робот",
    "请完成安全验证",
    "滑动验证",
    "login required",
    "sign in to continue",
)


def _is_blocked_page(page: FetchedPage) -> bool:
    if page.error == "blocked" or page.status in {401, 403, 429}:
        return True
    blob = f"{page.title or ''} {page.text[:800] or ''}".lower()
    return any(marker in blob for marker in BOT_PAGE_MARKERS) and len((page.text or "").strip()) < 1200


def _host_matches(url: str, hosts: tuple[str, ...]) -> bool:
    host = domain_of(url)
    return any(host == item or host.endswith("." + item) for item in hosts)


def _international_region_for_url(url: str) -> str | None:
    if _host_matches(url, RU_MARKET_HOSTS):
        return "ru"
    if _host_matches(url, CN_MARKET_HOSTS) or domain_of(url).endswith(".cn"):
        return "cn"
    return None


def _parse_regional_price(text: str, region: str) -> tuple[float, str] | None:
    pattern = RUB_PRICE_RE if region == "ru" else CNY_PRICE_RE
    currency = "RUB" if region == "ru" else "CNY"
    match = pattern.search(text or "")
    if not match:
        return None
    raw = match.group("a") or match.group("b") or ""
    value = parse_price_number(raw)
    if not value:
        return None
    return value, currency


def _to_optional_uzs(price: float, currency: str) -> float | None:
    rate = ""
    if currency == "RUB":
        rate = settings.RUB_TO_UZS_RATE
    elif currency == "CNY":
        rate = settings.CNY_TO_UZS_RATE
    elif currency == "USD":
        rate = settings.USD_TO_UZS_RATE
    if not rate:
        return None
    try:
        return round(float(price) * float(rate), 2)
    except ValueError:
        return None


def _run_international(product, pages_out, seen_urls, deadline) -> tuple[list[dict], list[dict]]:
    regions = international_regions()
    if not regions:
        return [], []
    results = []
    skip_logs: list[dict] = []
    try:
        search = get_search()
        for item in regional_queries(product, "pricing"):
            if item["region"] not in regions:
                continue
            if deadline and time.monotonic() >= deadline:
                break
            try:
                results.extend(search.search(item["query"], lang=item["hl"], num=5, gl=item["gl"]))
            except SearchError:
                skip_logs.append({"reason": "search_failed", "region": item["region"], "query": item["query"]})
    except SearchError:
        return [], [{"reason": "search_not_configured"}]

    offers: list[dict] = []
    fetched = 0
    for item in dedupe_by_url(results, lambda row: row.url):
        if deadline and time.monotonic() >= deadline:
            break
        if fetched >= 6 or len(offers) >= 4:
            break
        region = _international_region_for_url(item.url)
        if region not in regions:
            continue
        seen_urls.add(item.url)
        fetched += 1
        page = fetch_page(item.url)
        pages_out[page.final_url or item.url] = page
        if page.final_url:
            seen_urls.add(page.final_url)
        if _is_blocked_page(page):
            skip_logs.append({"url": item.url, "reason": "blocked_or_login", "region": region})
            continue
        if not page.ok:
            skip_logs.append({"url": item.url, "reason": page.error or "fetch_failed", "region": region})
            continue
        verified = _verify_international_offer(product, page, seen_urls, region)
        if verified:
            offers.append(verified)
    return offers, skip_logs


def _verify_international_offer(product: dict, page: FetchedPage, seen_urls: set[str], region: str) -> dict | None:
    url = page.final_url or page.url
    blob = (
        f"{page.text}\n{page.html}\n{json.dumps(page.json_ld, ensure_ascii=False)}\n"
        f"{json.dumps(page.open_graph, ensure_ascii=False)}\n{json.dumps(page.microdata, ensure_ascii=False)}"
    )
    parsed = _parse_regional_price(blob, region)
    currency = "RUB" if region == "ru" else "CNY"
    price = None
    for block in page.json_ld:
        offers = block.get("offers") or block
        if isinstance(offers, dict):
            offers = [offers]
        if not isinstance(offers, list):
            continue
        for offer in offers:
            if not isinstance(offer, dict):
                continue
            raw_currency = str(offer.get("priceCurrency") or "").upper()
            raw_price = parse_price_number(str(offer.get("price") or offer.get("lowPrice") or ""))
            if raw_price and raw_currency in {"RUB", "CNY", "USD"}:
                price = raw_price
                currency = raw_currency
                break
        if price:
            break
    if price is None and parsed:
        price, currency = parsed
    if price is None:
        return None
    if not verify_currency_price(price, currency, blob):
        return None
    title = page.title or ""
    if looks_like_bundle(title) and not looks_like_bundle(f"{product.get('name')} {product.get('variant') or ''}"):
        return None
    if not volumes_match(product.get("variant"), title + " " + page.text[:400]):
        return None
    if not _product_tokens_match(product, title + " " + page.text[:500]):
        return None
    marketplace = domain_of(url)
    seller = (page.open_graph.get("og:site_name") or "").strip() or marketplace
    if seller.lower() not in blob.lower() and marketplace not in blob.lower() and seller != marketplace:
        return None
    ok, _ = verify_url(url, seen_urls, live_check=False)
    if not ok:
        return None
    return {
        "region": region,
        "marketplace": marketplace,
        "seller_name": seller,
        "price": price,
        "currency": currency,
        "price_uzs": _to_optional_uzs(price, currency),
        "url": url,
        "product_title": title,
    }
