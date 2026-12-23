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
    looks_like_bundle,
    parse_price_number,
    price_appears_in_text,
    tokenize,
    volumes_match,
)
from apps.pipeline.services.prompts.texts import EXTRACT_OFFERS_SYSTEM, MATCH_OFFER_SYSTEM
from apps.pipeline.services.schemas import ExtractedOffers, OfferMatch, SearchResult
from apps.pipeline.services.search_providers import SearchError, get_search
from apps.pipeline.services.verification import channel_url_matches, verify_price, verify_url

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
    pool = ThreadPoolExecutor(max_workers=4)
    channel_deadline = deadline or (time.monotonic() + 50)
    futures = {
        pool.submit(_run_channel, channel, product, pages_out, seen_urls, seed_urls or [], channel_deadline): channel
        for channel in PRICE_CHANNEL_ORDER
    }
    try:
        wait_timeout = max(5.0, channel_deadline - time.monotonic() + 4.0)
        for future in as_completed(futures, timeout=wait_timeout):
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
