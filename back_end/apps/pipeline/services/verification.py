import re
from urllib.parse import urlparse

import httpx
from django.conf import settings

from apps.pipeline.services.fetcher import domain_of
from apps.pipeline.services.normalize import price_appears_in_text, quote_in_source

PLACEHOLDER_HOSTS = {"example.com", "localhost", "127.0.0.1", "example.org"}
CHANNEL_HOSTS = {
    "telegram": ("t.me", "telegram.me"),
    "instagram": ("instagram.com",),
    "uzum_market": ("uzum.uz",),
}


def is_http_url(url: str) -> bool:
    try:
        parsed = urlparse(url)
    except Exception:
        return False
    if parsed.scheme not in {"http", "https"}:
        return False
    host = (parsed.netloc or "").lower()
    if not host or host.split(":")[0] in PLACEHOLDER_HOSTS:
        return False
    if url.strip() in {"#", "javascript:"} or url.lower().startswith("javascript:"):
        return False
    return True


def url_was_seen(url: str, seen_urls: set[str]) -> bool:
    if url in seen_urls:
        return True
    stripped = url.rstrip("/")
    return any(item.rstrip("/") == stripped for item in seen_urls)


def check_url_live(url: str) -> tuple[bool, int | None, str]:
    if not is_http_url(url):
        return False, None, "invalid_url"
    try:
        with httpx.Client(
            timeout=settings.HTTP_TIMEOUT_SECONDS,
            follow_redirects=True,
            headers={"User-Agent": settings.SCRAPER_USER_AGENT},
        ) as client:
            try:
                response = client.head(url)
                if response.status_code in {405, 403, 400}:
                    response = client.get(url)
            except httpx.HTTPError:
                response = client.get(url)
        code = response.status_code
        if 200 <= code < 400:
            return True, code, "ok"
        if code in {403, 405, 429}:
            return True, code, "accepted_blocked"
        return False, code, "http_error"
    except Exception:
        return False, None, "fetch_error"


def verify_url(url: str, seen_urls: set[str], *, live_check: bool = True) -> tuple[bool, str]:
    if not is_http_url(url):
        return False, "invalid_url"
    if not url_was_seen(url, seen_urls):
        return False, "url_not_seen"
    if not live_check:
        return True, "seen"
    ok, _code, reason = check_url_live(url)
    if ok:
        return True, reason
    if url_was_seen(url, seen_urls) and reason == "fetch_error":
        return True, "seen_unverified_live"
    return False, reason


def verify_ingredient(inci_name: str, source_text: str) -> bool:
    return quote_in_source(inci_name, source_text)


def verify_review_quote(text: str, source_text: str) -> bool:
    return quote_in_source(text, source_text)


def verify_author(author: str | None, source_text: str) -> str | None:
    if not author:
        return None
    if quote_in_source(author, source_text):
        return author
    return None


def verify_price(price: float, source_text: str, json_ld_text: str = "") -> bool:
    return price_appears_in_text(price, source_text) or price_appears_in_text(price, json_ld_text)


RUB_MARK_RE = re.compile(r"(₽|руб(?:\.|лей|ля|ль)?|\brub\b)", re.IGNORECASE)
CNY_MARK_RE = re.compile(r"(¥|￥|元|\bcny\b|\brmb\b)", re.IGNORECASE)


def _currency_number_variants(price: float) -> set[str]:
    target = int(round(price))
    grouped = f"{target:,}"
    return {
        str(target),
        grouped,
        grouped.replace(",", " "),
        grouped.replace(",", "."),
        grouped.replace(",", "\u00a0"),
    }


def verify_currency_price(price: float, currency: str, source_text: str, json_ld_text: str = "") -> bool:
    currency = (currency or "").upper()
    blob = f"{source_text or ''}\n{json_ld_text or ''}"
    if not blob or price <= 0:
        return False
    haystack = blob.replace("\u00a0", " ")
    if currency == "UZS":
        return verify_price(price, source_text, json_ld_text)
    if currency == "USD":
        marker = re.compile(r"(\$|\busd\b)", re.IGNORECASE)
    elif currency == "RUB":
        marker = RUB_MARK_RE
    elif currency == "CNY":
        marker = CNY_MARK_RE
    else:
        return False
    if currency.lower() in haystack.lower() and price_appears_in_text(price, haystack):
        return True
    for variant in _currency_number_variants(price):
        for match in re.finditer(re.escape(variant), haystack):
            window = haystack[max(0, match.start() - 8) : min(len(haystack), match.end() + 10)]
            if marker.search(window):
                return True
    return False


def channel_url_matches(channel: str, url: str) -> bool:
    host = domain_of(url)
    if channel == "independent_store":
        blocked = ("uzum.uz", "t.me", "telegram.me", "instagram.com")
        return not any(host == b or host.endswith("." + b) for b in blocked)
    allowed = CHANNEL_HOSTS.get(channel, ())
    return any(host == item or host.endswith("." + item) for item in allowed)
