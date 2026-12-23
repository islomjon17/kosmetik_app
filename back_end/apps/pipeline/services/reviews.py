import logging
import time

from django.conf import settings

from apps.core.enums import ModuleStatus
from apps.pipeline.services.fetcher import FetchedPage, domain_of, extract_telegram_posts, fetch_page
from apps.pipeline.services.llm_client import LLMError, chat_json, llm_configured
from apps.pipeline.services.normalize import (
    dedupe_by_url,
    expand_queries,
    quote_in_source,
    region_from_url,
    regional_queries,
    similarity,
)
from apps.pipeline.services.prompts.texts import EXTRACT_REVIEWS_SYSTEM, SUMMARIZE_REVIEWS_SYSTEM
from apps.pipeline.services.schemas import ExtractedReviews, ReviewSummary, SearchResult
from apps.pipeline.services.search_providers import SearchError, get_search
from apps.pipeline.services.verification import verify_author, verify_review_quote, verify_url

logger = logging.getLogger("apps.pipeline")

PREFERRED_REVIEW_HOSTS = (
    "irecommend.ru",
    "otzovik.com",
    "kosmetista.ru",
    "goldapple.ru",
    "makeupalley.com",
    "sephora.com",
    "ulta.com",
    "iherb.com",
    "bevol.cn",
    "zhihu.com",
    "ozon.ru",
    "wildberries.ru",
    "jd.com",
    "tmall.com",
    "xiaohongshu.com",
)
SECONDARY_REVIEW_HOSTS = (
    "uzum.uz",
    "makeup.uz",
    "blogspot.com",
)
TERTIARY_REVIEW_HOSTS = (
    "t.me",
    "telegram.me",
    "instagram.com",
)
UNUSABLE_REVIEW_HOSTS = ("reddit.com", "ozon.uz", "wildberries.uz", "market.yandex.uz")


def _review_rank(url: str) -> int:
    host = domain_of(url)
    if any(bad in host for bad in UNUSABLE_REVIEW_HOSTS):
        return 4
    if any(good in host for good in PREFERRED_REVIEW_HOSTS):
        return 0
    if any(sec in host for sec in SECONDARY_REVIEW_HOSTS):
        return 1
    if any(ter in host for ter in TERTIARY_REVIEW_HOSTS):
        return 3
    return 2


def run_reviews(
    product: dict,
    pages_out: dict[str, FetchedPage],
    seen_urls: set[str],
    seed_urls: list[str] | None = None,
    *,
    deadline: float | None = None,
) -> dict:
    brand = product["brand"]
    name = product["name"]
    queries = expand_queries(
        product,
        [
            "site:irecommend.ru",
            "site:otzovik.com",
            "review -site:reddit.com",
            "отзыв",
            "site:t.me",
            "sharh",
            "site:uzum.uz",
            "site:sephora.com",
            "site:makeup.uz",
        ],
    )
    results = [
        SearchResult(title=url, url=url, snippet="", source="lens")
        for url in (seed_urls or [])
        if url.startswith("http")
    ]
    search_failed = False
    try:
        search = get_search()
        for query in queries:
            if deadline and time.monotonic() >= deadline:
                break
            try:
                results.extend(search.search(query, num=6))
            except SearchError:
                search_failed = True
        for item in regional_queries(product, "reviews"):
            if deadline and time.monotonic() >= deadline:
                break
            try:
                results.extend(search.search(item["query"], lang=item["hl"], num=5, gl=item["gl"]))
            except SearchError:
                search_failed = True
    except SearchError:
        search_failed = True

    if not results and search_failed:
        return _empty(ModuleStatus.FAILED, "Tekshirib bo‘lmadi: sharh manbalarini qidirib bo‘lmadi.")

    collected: list[dict] = []
    sources = []
    fetched_ok = 0
    skip_logs: list[dict] = []
    unique_urls = dedupe_by_url(results, lambda item: item.url)
    unique_urls = [item for item in unique_urls if _review_rank(item.url) < 4]
    unique_urls.sort(
        key=lambda item: (
            _review_rank(item.url),
            1 if ("irecommend.ru/catalog/" in item.url) else 0,
        )
    )
    for item in unique_urls:
        seen_urls.add(item.url)

    domain_counts: dict[str, int] = {}
    for item in unique_urls[:14]:
        if deadline and time.monotonic() >= deadline:
            break
        if fetched_ok >= 6:
            break
        if len([r for r in collected if r["sentiment"] == "positive"]) >= 3 and len(
            [r for r in collected if r["sentiment"] == "negative"]
        ) >= 3:
            break
        if _review_rank(item.url) >= 3 and (len(collected) >= 2):
            continue
        host = domain_of(item.url)
        if domain_counts.get(host, 0) >= 2:
            continue
        domain_counts[host] = domain_counts.get(host, 0) + 1
        page = fetch_page(item.url)
        pages_out[page.final_url or item.url] = page
        if page.final_url:
            seen_urls.add(page.final_url)
        if page.error == "blocked" or page.status in {401, 403, 429}:
            skip_logs.append({"url": item.url, "reason": "blocked_or_login", "region": region_from_url(item.url)})
            continue
        if not page.ok or len(page.text.strip()) < 100:
            continue
        if deadline and time.monotonic() >= deadline:
            break
        fetched_ok += 1
        if deadline and deadline - time.monotonic() < 8:
            break
        extracted = _extract_reviews(brand, name, page)
        page_text = f"{page.text}\n{page.html}"
        tg_posts = extract_telegram_posts(page.html) if domain_of(page.final_url or page.url) in {"t.me", "telegram.me"} else []
        kept_any = False
        for review in extracted:
            if not review.get("product_match", True):
                continue
            text = (review.get("text") or "").strip()
            if len(text) <= 15 or _emoji_only(text):
                continue
            if not verify_review_quote(text, page_text):
                continue
            author = verify_author(review.get("author"), page_text)
            source_url = page.final_url or page.url
            if tg_posts:
                for post in tg_posts:
                    if post.get("post_url") and quote_in_source(text, post["text"]):
                        source_url = post["post_url"]
                        seen_urls.add(source_url)
                        if not author and post.get("channel_name"):
                            author = verify_author(post["channel_name"], page_text)
                        break
            ok, _ = verify_url(source_url, seen_urls, live_check=False)
            if not ok:
                continue
            collected.append(
                {
                    "text": text,
                    "text_uz": "",
                    "language": review.get("language") or "",
                    "author": author,
                    "rating": review.get("rating"),
                    "review_date": review.get("date") or "",
                    "sentiment": review.get("sentiment") or "neutral",
                    "source_url": source_url,
                    "source_name": domain_of(source_url),
                    "source_region": region_from_url(source_url),
                    "quote_verified": True,
                }
            )
            kept_any = True
        if kept_any:
            sources.append(
                {
                    "title": page.title or item.title or domain_of(page.final_url or page.url),
                    "url": page.final_url or page.url,
                    "domain": domain_of(page.final_url or page.url),
                }
            )

    collected = _dedup(collected)
    positive_all = [r for r in collected if r["sentiment"] == "positive"]
    negative_all = [r for r in collected if r["sentiment"] == "negative"]
    positive = sorted(positive_all, key=lambda r: len(r["text"]), reverse=True)[:3]
    negative = sorted(negative_all, key=lambda r: len(r["text"]), reverse=True)[:3]

    if not positive and not negative:
        if fetched_ok == 0 and unique_urls:
            empty = _empty(ModuleStatus.FAILED, "Tekshirib bo‘lmadi: sharh sahifalarini yuklab bo‘lmadi.")
            empty["skip_logs"] = skip_logs
            return empty
        empty = _empty(ModuleStatus.NOT_FOUND, "Bu mahsulot bo‘yicha ochiq manbalarda sharhlar topilmadi.")
        empty["skip_logs"] = skip_logs
        return empty

    summary = ""
    if llm_configured() and not (deadline and deadline - time.monotonic() < 8):
        try:
            parsed = chat_json(
                system=SUMMARIZE_REVIEWS_SYSTEM,
                user=_summary_input(positive, negative),
                schema=ReviewSummary,
            )
            summary = parsed.summary
        except LLMError:
            summary = ""

    status = ModuleStatus.FOUND if len(positive) == 3 and len(negative) == 3 else ModuleStatus.PARTIAL
    message = _count_message(len(positive), len(negative))
    return {
        "status": status,
        "summary": summary,
        "positive": positive,
        "negative": negative,
        "positive_found_count": len(positive),
        "negative_found_count": len(negative),
        "sources": sources,
        "message": message,
        "skip_logs": skip_logs,
    }


def _extract_reviews(brand: str, name: str, page: FetchedPage) -> list[dict]:
    extracted: list[dict] = []
    extracted.extend(_json_ld_reviews(page))
    if llm_configured():
        try:
            parsed = chat_json(
                system=EXTRACT_REVIEWS_SYSTEM,
                user=(
                    f"Mahsulot: {brand} {name}\n"
                    f"Sahifa URL: {page.final_url or page.url}\n"
                    f'Sahifa matni:\n"""{page.text[: settings.LLM_MAX_PAGE_CHARS]}"""'
                ),
                schema=ExtractedReviews,
            )
            extracted.extend([r.model_dump() for r in parsed.reviews])
        except LLMError as exc:
            logger.info("Review LLM extract failed: %s", exc)
    return extracted


def _json_ld_reviews(page: FetchedPage) -> list[dict]:
    items = []
    for block in page.json_ld:
        types = block.get("@type")
        type_list = types if isinstance(types, list) else [types]
        reviews = block.get("review") or block.get("reviews") or []
        if "Review" in type_list:
            reviews = [block]
        if isinstance(reviews, dict):
            reviews = [reviews]
        if not isinstance(reviews, list):
            continue
        for rev in reviews:
            if not isinstance(rev, dict):
                continue
            text = rev.get("reviewBody") or rev.get("description") or ""
            author = rev.get("author")
            if isinstance(author, dict):
                author = author.get("name")
            rating = None
            rating_obj = rev.get("reviewRating") or {}
            if isinstance(rating_obj, dict) and rating_obj.get("ratingValue") is not None:
                try:
                    rating = float(rating_obj["ratingValue"])
                except (TypeError, ValueError):
                    rating = None
            sentiment = "neutral"
            if rating is not None:
                sentiment = "positive" if rating >= 4 else "negative" if rating <= 2 else "neutral"
            items.append(
                {
                    "text": text,
                    "author": author,
                    "rating": rating,
                    "date": rev.get("datePublished") or "",
                    "language": "other",
                    "sentiment": sentiment,
                    "product_match": True,
                }
            )
    return items


def _dedup(reviews: list[dict]) -> list[dict]:
    kept: list[dict] = []
    for review in reviews:
        if any(similarity(review["text"], other["text"]) >= 0.9 for other in kept):
            continue
        kept.append(review)
    return kept


def _emoji_only(text: str) -> bool:
    stripped = "".join(ch for ch in text if ch.isalnum())
    return len(stripped) == 0


def _summary_input(positive: list[dict], negative: list[dict]) -> str:
    lines = ["Ijobiy sharhlar:"]
    lines.extend(f"- {r['text']}" for r in positive)
    lines.append("Salbiy sharhlar:")
    lines.extend(f"- {r['text']}" for r in negative)
    return "\n".join(lines)


def _count_message(pos: int, neg: int) -> str:
    parts = []
    if pos < 3:
        if pos == 0:
            parts.append("Ijobiy sharhlar topilmadi.")
        else:
            parts.append(f"Ijobiy sharhlardan faqat {pos} tasi topildi.")
    if neg < 3:
        if neg == 0:
            parts.append("Salbiy sharhlar topilmadi.")
        else:
            parts.append(f"Salbiy sharhlardan faqat {neg} tasi topildi.")
    return " ".join(parts)


def _empty(status: str, message: str) -> dict:
    return {
        "status": status,
        "summary": "",
        "positive": [],
        "negative": [],
        "positive_found_count": 0,
        "negative_found_count": 0,
        "sources": [],
        "message": message,
        "skip_logs": [],
    }
