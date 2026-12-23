import html as html_lib
import json
import logging
import re
from dataclasses import dataclass, field
from urllib.parse import urlparse

import httpx
import trafilatura
from django.conf import settings
from selectolax.lexbor import LexborHTMLParser as HTMLParser

logger = logging.getLogger("apps.pipeline")

MAX_PAGE_BYTES = 5 * 1024 * 1024
ZERO_WIDTH_RE = re.compile(r"[\u200b\u200c\u200d\ufeff]")
BLOCKED_MARKERS = (
    "captcha",
    "cf-challenge",
    "just a moment",
    "checking device",
    "antibot challenge",
    "ddos-guard",
    "attention required",
    "enable javascript",
    "verify you are human",
    "access denied",
    "login required",
    "sign in to continue",
    "log in to instagram",
    "you must log in",
    "подтвердите, что вы не робот",
    "я не робот",
    "请完成安全验证",
    "滑动验证",
)


@dataclass
class FetchedPage:
    url: str
    final_url: str
    status: int
    text: str
    html: str = ""
    title: str = ""
    json_ld: list[dict] = field(default_factory=list)
    open_graph: dict = field(default_factory=dict)
    microdata: list[dict] = field(default_factory=list)
    ok: bool = False
    error: str = ""


def _clean_invisible(text: str) -> str:
    if not text:
        return ""
    return ZERO_WIDTH_RE.sub("", html_lib.unescape(text))


def browser_headers() -> dict[str, str]:
    return {
        "User-Agent": settings.SCRAPER_USER_AGENT
        or "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36",
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
        "Accept-Language": "uz,ru;q=0.9,en;q=0.8",
    }


def telegram_preview_url(url: str) -> str:
    parsed = urlparse(url)
    host = (parsed.netloc or "").lower()
    if host.startswith("www."):
        host = host[4:]
    if host not in {"t.me", "telegram.me"}:
        return url
    parts = [part for part in parsed.path.split("/") if part]
    if not parts or parts[0] == "s":
        return url if parts else url
    return f"https://t.me/s/{'/'.join(parts)}"


def telegram_canonical_url(url: str) -> str:
    parsed = urlparse(url)
    host = (parsed.netloc or "").lower()
    if host.startswith("www."):
        host = host[4:]
    if host not in {"t.me", "telegram.me"}:
        return url
    parts = [part for part in parsed.path.split("/") if part]
    if parts and parts[0] == "s":
        parts = parts[1:]
    if not parts:
        return url
    return f"https://t.me/{'/'.join(parts)}"


def extract_telegram_posts(html: str) -> list[dict]:
    tree = HTMLParser(html)
    title_node = tree.css_first(".tgme_channel_info_header_title")
    channel_name = _clean_invisible(title_node.text(strip=True)) if title_node else ""
    posts: list[dict] = []
    for wrap in tree.css(".tgme_widget_message_wrap"):
        msg = wrap.css_first(".tgme_widget_message")
        data_post = msg.attributes.get("data-post") if msg else None
        text_node = wrap.css_first(".tgme_widget_message_text")
        if not text_node:
            continue
        text = _clean_invisible(text_node.text(separator=" ", strip=True))
        if not text:
            continue
        post_url = f"https://t.me/{data_post}" if data_post else ""
        posts.append(
            {
                "post_url": post_url,
                "channel_name": channel_name,
                "text": text,
            }
        )
    return posts


def _extract_inci_blocks(html: str) -> str:
    tree = HTMLParser(html)
    snippets: list[str] = []
    for selector in ("#ingredlist-short", "#ingredlist-all", ".ingred-list", "[data-ingredients]"):
        for node in tree.css(selector):
            raw = _clean_invisible(node.text(separator=" ", strip=True))
            raw = re.sub(r"\s*\[\s*(?:more|less)\s*\]\s*", " ", raw, flags=re.IGNORECASE)
            raw = re.sub(r"\s*,\s*", ", ", re.sub(r"\s+", " ", raw)).strip(" ,")
            if raw and len(raw) > 15 and raw not in snippets:
                snippets.append(raw)
    if not snippets:
        return ""
    return "Ingredients: " + "\n".join(snippets)


def _visible_text(html: str, url: str = "") -> str:
    host = domain_of(url) if url else ""
    if host in {"t.me", "telegram.me"}:
        posts = extract_telegram_posts(html)
        if posts:
            lines = []
            if posts[0]["channel_name"]:
                lines.append(f"Kanal: {posts[0]['channel_name']}")
            for post in posts:
                prefix = f"[{post['post_url']}] " if post["post_url"] else ""
                lines.append(prefix + post["text"])
            return "\n\n".join(lines)

    inci_prefix = _extract_inci_blocks(html)
    extracted = _clean_invisible(trafilatura.extract(html, include_comments=True, include_tables=True) or "")
    if not extracted.strip():
        tree = HTMLParser(html)
        if tree.body:
            extracted = _clean_invisible(tree.body.text(separator=" ", strip=True))
        elif tree:
            extracted = _clean_invisible(tree.text(separator=" ", strip=True))
    if inci_prefix:
        return f"{inci_prefix}\n\n{extracted}".strip()
    return extracted


def _json_ld(html: str) -> list[dict]:
    tree = HTMLParser(html)
    items: list[dict] = []
    for node in tree.css('script[type="application/ld+json"]'):
        raw = node.text() or ""
        try:
            data = json.loads(raw)
        except json.JSONDecodeError:
            continue
        if isinstance(data, list):
            items.extend([x for x in data if isinstance(x, dict)])
        elif isinstance(data, dict):
            items.append(data)
            graph = data.get("@graph")
            if isinstance(graph, list):
                items.extend([x for x in graph if isinstance(x, dict)])
    return items


def _open_graph(html: str) -> dict:
    tree = HTMLParser(html)
    data: dict[str, str] = {}
    for node in tree.css("meta"):
        key = node.attributes.get("property") or node.attributes.get("name") or ""
        content = node.attributes.get("content") or ""
        if key.startswith("og:") or key.startswith("product:") or key.startswith("twitter:"):
            if content:
                data[key] = content
    return data


def _microdata(html: str) -> list[dict]:
    tree = HTMLParser(html)
    items: list[dict] = []
    for node in tree.css("[itemscope]"):
        item: dict[str, str] = {}
        itemtype = node.attributes.get("itemtype") or ""
        if itemtype:
            item["itemtype"] = itemtype
        for prop in node.css("[itemprop]"):
            name = prop.attributes.get("itemprop") or ""
            value = prop.attributes.get("content") or (prop.text() or "").strip()
            if name and value and name not in item:
                item[name] = value[:500]
        if item:
            items.append(item)
    return items


def _title(html: str) -> str:
    tree = HTMLParser(html)
    node = tree.css_first("title")
    title = (node.text() or "").strip() if node else ""
    if title:
        return title
    og = _open_graph(html)
    return og.get("og:title") or ""


def _page_from_html(url: str, final_url: str, status: int, html: str) -> FetchedPage:
    html = html[:MAX_PAGE_BYTES]
    text = _visible_text(html, final_url or url)
    og = _open_graph(html)
    for og_key in ("og:title", "og:description"):
        val = _clean_invisible(og.get(og_key) or "")
        if val and val not in text:
            text = f"{text}\n{val}".strip()
    title = _clean_invisible(_title(html))
    json_ld = _json_ld(html)
    microdata = _microdata(html)
    lowered = f"{title} {text[:800] or html[:2000]}".lower()
    blocked = (status in {403, 429}) or (
        any(marker in lowered for marker in BLOCKED_MARKERS) and len(text.strip()) < 800
    )
    has_structured_offer = bool(json_ld or microdata or og.get("product:price:amount") or og.get("og:price:amount"))
    empty_shell = (not blocked) and (len(text.strip()) < 80) and not has_structured_offer
    ok = 200 <= status < 400 and not blocked and not empty_shell and bool(text.strip() or has_structured_offer)
    error = "blocked" if blocked else ("empty_shell" if empty_shell else "")
    return FetchedPage(
        url=url,
        final_url=final_url,
        status=status,
        text=text[: settings.LLM_MAX_PAGE_CHARS * 2],
        html=html,
        title=title,
        json_ld=json_ld,
        open_graph=og,
        microdata=microdata,
        ok=ok,
        error=error,
    )


def _download(url: str) -> tuple[int, str, str]:
    last_error: Exception | None = None
    with httpx.Client(
        timeout=settings.HTTP_TIMEOUT_SECONDS,
        follow_redirects=True,
        headers=browser_headers(),
        verify=True,
    ) as client:
        for attempt in range(2):
            try:
                with client.stream("GET", url) as response:
                    ctype = (response.headers.get("content-type") or "").lower()
                    if ctype and not any(t in ctype for t in ("text/", "html", "xml", "json")):
                        return response.status_code, str(response.url), ""
                    length = int(response.headers.get("content-length") or 0)
                    if length > MAX_PAGE_BYTES:
                        return response.status_code, str(response.url), ""
                    chunks: list[bytes] = []
                    size = 0
                    too_large = False
                    for chunk in response.iter_bytes():
                        size += len(chunk)
                        if size > MAX_PAGE_BYTES:
                            too_large = True
                            break
                        chunks.append(chunk)
                    if too_large:
                        return response.status_code, str(response.url), ""
                    html = b"".join(chunks).decode(response.encoding or "utf-8", errors="replace")
                    if response.status_code >= 500 and attempt == 0:
                        continue
                    return response.status_code, str(response.url), html
            except (httpx.TimeoutException, httpx.TransportError, httpx.HTTPError) as exc:
                last_error = exc
                if attempt == 0:
                    continue
                raise
    if last_error:
        raise last_error
    return 0, url, ""


def fetch_page(url: str) -> FetchedPage:
    parsed = urlparse(url)
    if parsed.scheme not in {"http", "https"}:
        return FetchedPage(url=url, final_url=url, status=0, text="", error="invalid_url")
    lower_url = url.lower()
    if lower_url.endswith((".pdf", ".jpg", ".jpeg", ".png", ".webp", ".zip")) or "google.com/goto" in lower_url:
        return FetchedPage(url=url, final_url=url, status=0, text="", error="unsupported_type")
    try:
        status, final_url, html = _download(url)
        if not html:
            page = FetchedPage(
                url=url,
                final_url=final_url,
                status=status,
                text="",
                error="too_large" if status else "empty",
            )
        else:
            page = _page_from_html(url, final_url, status, html)
        if (not page.ok or page.status in {403, 429}) and settings.PLAYWRIGHT_ENABLED:
            rendered = _playwright_fetch(url)
            if rendered:
                return rendered
        return page
    except Exception as exc:
        logger.info("Fetch failed %s: %s", url, exc)
        if settings.PLAYWRIGHT_ENABLED:
            rendered = _playwright_fetch(url)
            if rendered:
                return rendered
        return FetchedPage(url=url, final_url=url, status=0, text="", error=str(exc))


def _playwright_fetch(url: str) -> FetchedPage | None:
    try:
        from playwright.sync_api import sync_playwright
    except Exception:
        return None
    try:
        with sync_playwright() as p:
            browser = p.chromium.launch(headless=True)
            page = browser.new_page(user_agent=browser_headers()["User-Agent"])
            page.goto(url, timeout=settings.HTTP_TIMEOUT_SECONDS * 1000, wait_until="domcontentloaded")
            html = page.content()
            final_url = page.url
            browser.close()
        return _page_from_html(url, final_url, 200, html[:MAX_PAGE_BYTES])
    except Exception as exc:
        logger.info("Playwright fetch failed %s: %s", url, exc)
        return None


def domain_of(url: str) -> str:
    host = urlparse(url).netloc.lower()
    if host.startswith("www."):
        host = host[4:]
    return host
