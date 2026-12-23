import logging
import re
import time

from django.conf import settings

from apps.core.enums import ModuleStatus
from apps.pipeline.services.fetcher import FetchedPage, domain_of, fetch_page
from apps.pipeline.services.llm_client import LLMError, chat_json, llm_configured
from apps.pipeline.services.normalize import (
    core_name,
    dedupe_by_url,
    expand_queries,
    normalize_text,
    regional_queries,
    tokenize,
)
from apps.pipeline.services.prompts.texts import EXPLAIN_INGREDIENTS_SYSTEM, EXTRACT_INGREDIENTS_SYSTEM
from apps.pipeline.services.schemas import ExtractedIngredients, IngredientExplanation, SearchResult
from apps.pipeline.services.search_providers import SearchError, get_search
from apps.pipeline.services.verification import verify_ingredient, verify_url

logger = logging.getLogger("apps.pipeline")

INCI_SPLIT_RE = re.compile(r"(?:[,;](?![^(]*\))|[\n•])+")
PREFERRED_HOSTS = (
    "incidecoder.com",
    "inkeedecoder.com",
    "cosdna.com",
    "openbeautyfacts.org",
    "skinsort.com",
    "skincarisma.com",
    "paulaschoice.com",
    "sephora.com",
    "ulta.com",
    "goldapple.ru",
    "letu.ru",
    "rivegauche.ru",
    "randewoo.ru",
    "kosmetista.ru",
    "makeupstore.ru",
    "bevol.cn",
)


def run_ingredients(
    product: dict,
    pages_out: dict[str, FetchedPage],
    seen_urls: set[str],
    seed_urls: list[str] | None = None,
    *,
    deadline: float | None = None,
) -> dict:
    brand = product["brand"]
    name = product["name"]
    variant = product.get("variant") or ""
    short = core_name(name)
    queries = expand_queries(
        product,
        [
            "site:incidecoder.com",
            "ingredients INCI",
            "состав",
            "site:cosdna.com",
            "site:skinsort.com",
            "tarkibi",
        ],
    )

    results = []
    for url in _priority_seed_urls(seed_urls or [], brand):
        results.append(SearchResult(title=url, url=url, snippet="", source="lens"))
    results.extend(_openbeautyfacts_results(brand, short, product.get("barcode")))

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
    except SearchError:
        search_failed = True

    if not results and search_failed:
        return _empty(ModuleStatus.FAILED, "Tekshirib bo‘lmadi: tarkib manbalarini qidirib bo‘lmadi.")

    unique = _rank_urls(results, seen_urls)
    extracted_lists: list[tuple[list[str], str, FetchedPage]] = []
    fetch_failures = 0
    fetch_failures += _collect_ingredient_pages(
        unique, brand, name, variant, pages_out, seen_urls, extracted_lists, deadline
    )

    if not extracted_lists:
        extra = []
        try:
            search = get_search()
            for item in regional_queries(product, "ingredients"):
                if deadline and time.monotonic() >= deadline:
                    break
                try:
                    extra.extend(search.search(item["query"], lang=item["hl"], num=5, gl=item["gl"]))
                except SearchError:
                    search_failed = True
        except SearchError:
            search_failed = True
        if extra:
            unique_extra = _rank_urls(extra, seen_urls)
            fetch_failures += _collect_ingredient_pages(
                unique_extra, brand, name, variant, pages_out, seen_urls, extracted_lists, deadline
            )
            unique = unique + unique_extra

    if not extracted_lists:
        if fetch_failures and not unique:
            return _empty(ModuleStatus.FAILED, "Tekshirib bo‘lmadi: tarkib sahifalarini yuklab bo‘lmadi.")
        if fetch_failures == len(unique) and unique:
            return _empty(ModuleStatus.FAILED, "Tekshirib bo‘lmadi: tarkib sahifalarini yuklab bo‘lmadi.")
        return _empty(ModuleStatus.NOT_FOUND, "Mahsulot tarkibi ishonchli manbalardan topilmadi.")

    chosen_ings, full_inci, chosen_page = extracted_lists[0]
    message = ""
    if len(extracted_lists) > 1:
        other = extracted_lists[1][0]
        if _jaccard(chosen_ings, other) < 0.5:
            message = "Manbalar o‘rtasida farq bor."

    explained_items, summary, explain_partial = _explain(chosen_ings, chosen_page)
    items = []
    for idx, inci in enumerate(chosen_ings, start=1):
        extra = next((x for x in explained_items if x["inci_name"].lower() == inci.lower()), None)
        items.append(
            {
                "position": idx,
                "inci_name": inci,
                "name_uz": extra.get("name_uz") if extra else None,
                "function": extra.get("function") if extra else None,
                "benefits": extra.get("benefits") if extra else None,
                "possible_negative_effects": extra.get("possible_negative_effects") if extra else None,
                "source_urls": [chosen_page.final_url or chosen_page.url],
            }
        )

    status = ModuleStatus.FOUND
    if explain_partial or message:
        status = ModuleStatus.PARTIAL
    sources = [
        {
            "title": chosen_page.title or domain_of(chosen_page.final_url or chosen_page.url),
            "url": chosen_page.final_url or chosen_page.url,
            "domain": domain_of(chosen_page.final_url or chosen_page.url),
        }
    ]
    ok, _reason = verify_url(sources[0]["url"], seen_urls, live_check=False)
    if not ok:
        return _empty(ModuleStatus.FAILED, "Tekshirib bo‘lmadi: tarkib manbasi tasdiqlanmadi.")
    return {
        "status": status,
        "summary": summary,
        "full_inci_text": full_inci,
        "items": items,
        "sources": sources,
        "message": message,
        "pages": pages_out,
    }


def _collect_ingredient_pages(
    unique,
    brand: str,
    name: str,
    variant: str,
    pages_out: dict[str, FetchedPage],
    seen_urls: set[str],
    extracted_lists: list[tuple[list[str], str, FetchedPage]],
    deadline: float | None,
) -> int:
    fetch_failures = 0
    for idx, item in enumerate(unique[:7]):
        if deadline and time.monotonic() >= deadline:
            break
        if len(extracted_lists) >= 2:
            break
        if len(extracted_lists) == 1 and _is_preferred(extracted_lists[0][2].final_url or extracted_lists[0][2].url) and idx >= 3:
            break
        page = fetch_page(item.url)
        pages_out[page.final_url or item.url] = page
        seen_urls.add(item.url)
        if page.final_url:
            seen_urls.add(page.final_url)
        if not page.ok:
            fetch_failures += 1
            continue
        if not _page_matches_product(brand, name, page):
            continue
        ingredients, full_text = _extract_from_page(brand, name, variant, page)
        cleaned = [item for item in (_clean_ingredient_name(ing) for ing in ingredients) if item]
        verified = [ing for ing in cleaned if verify_ingredient(ing, page.text + " " + page.html)]
        if cleaned and len(verified) < max(1, int(len(cleaned) * 0.7)):
            continue
        if len(verified) >= 3:
            extracted_lists.append((verified, full_text or ", ".join(verified), page))
    return fetch_failures


def _is_preferred(url: str) -> bool:
    host = domain_of(url)
    return any(h in host for h in PREFERRED_HOSTS)


INGREDIENT_JUNK_RE = re.compile(
    r"(\||---|成分名称|安全风险|使用目的|本产品|本商品|孕妇慎用|主要功效|保湿成分|抗氧化成分|舒缓成分|风险成分|参考价格|"
    r"\b(warnings?|pharmacist|description|efficacy|specifications?|moisturiz\w*|improves?|restores?|supports?|soothes?|reduces?|contains|treat|cure|skin)\b)",
    re.IGNORECASE,
)


def _clean_ingredient_name(raw: str) -> str | None:
    text = (raw or "").strip(" .;:-")
    if "|" in text:
        cells = [cell.strip() for cell in text.strip("|").split("|")]
        text = next((cell for cell in cells if cell and not set(cell) <= {"-"}), "")
    if not text or INGREDIENT_JUNK_RE.search(text):
        return None
    if ":" in text or text.endswith("."):
        return None
    if re.search(r"\b(ingredient name|what it does|what-it-does)\b", text, re.IGNORECASE):
        return None
    if re.fullmatch(r"\d+\s*种", text):
        return None
    if len(text) > 90 or len(text.split()) > 6:
        return None
    if not re.search(r"[\u4e00-\u9fff]", text) and len(text) < 2:
        return None
    return text


def _ingredients_from_cn_table(text: str) -> list[str]:
    names: list[str] = []
    for line in (text or "").splitlines():
        if not line.strip().startswith("|"):
            continue
        cleaned = _clean_ingredient_name(line)
        if cleaned and cleaned not in names:
            names.append(cleaned)
    return names if len(names) >= 3 else []


def _page_matches_product(brand: str, name: str, page: FetchedPage) -> bool:
    hay = f"{page.title or ''} {page.text or ''}"
    hay_l = hay.lower()
    hay_tokens = tokenize(hay)
    brand_l = (brand or "").strip().lower()
    brand_tokens = tokenize(brand)
    brand_hit = bool(brand_l and brand_l in hay_l) or bool(brand_tokens and (brand_tokens & hay_tokens))
    if not brand_hit:
        return False
    generic = {"moist", "essence", "lotion", "cream", "serum", "toner", "gel", "anti", "oxidant", "care", "skin"}
    name_tokens = [tok for tok in tokenize(core_name(name)) if tok not in brand_tokens and len(tok) > 3]
    distinctive = [tok for tok in name_tokens if tok not in generic]
    check = distinctive or name_tokens
    if not check:
        return True
    return any(tok in hay_tokens or tok in hay_l for tok in check)


def _title_matches(brand: str, name: str, title: str) -> bool:
    have = tokenize(title)
    if not have:
        return False
    brand_tokens = tokenize(brand)
    if brand_tokens and not (brand_tokens & have):
        return False
    name_tokens = tokenize(core_name(name))
    if not name_tokens:
        return False
    matched = len(name_tokens & have)
    return matched >= len(name_tokens) or (len(name_tokens) >= 4 and matched >= len(name_tokens) - 1)


def _extract_from_page(brand: str, name: str, variant: str, page: FetchedPage) -> tuple[list[str], str]:
    heuristic = _heuristic_inci(page.text)
    table_ings = _ingredients_from_cn_table(page.text)
    if len(table_ings) > len(heuristic):
        heuristic = table_ings
    page_url = page.final_url or page.url
    if _is_preferred(page_url) and len(heuristic) >= 5 and _title_matches(brand, name, page.title):
        return heuristic, ", ".join(heuristic)
    if llm_configured():
        try:
            parsed = chat_json(
                system=EXTRACT_INGREDIENTS_SYSTEM,
                user=(
                    f"Mahsulot: {brand} {name} {variant}\n"
                    f"Sahifa URL: {page_url}\n"
                    f'Sahifa matni:\n"""{page.text[: settings.LLM_MAX_PAGE_CHARS]}"""'
                ),
                schema=ExtractedIngredients,
            )
            if parsed.found and parsed.ingredients:
                cleaned = [
                    re.sub(r"^(?:[A-Z0-9]{4,}\s+)?ingredients?\s*[:\-]\s*", "", ing, flags=re.IGNORECASE).strip()
                    for ing in parsed.ingredients
                ]
                return [x for x in cleaned if x], parsed.full_inci_text
        except LLMError as exc:
            logger.info("Ingredient LLM extract failed: %s", exc)
    return heuristic, ", ".join(heuristic)


def _heuristic_inci(text: str) -> list[str]:
    if not text:
        return []
    lowered = text.lower()
    markers = ["ingredients:", "ingredient list", "inci:", "состав:", "tarkibi:", "成分:", "成分："]
    start = -1
    for marker in markers:
        idx = lowered.find(marker)
        if idx != -1:
            start = idx + len(marker)
            break
    chunk = text[start : start + 2500] if start != -1 else ""
    if not chunk:
        return []
    first_block = chunk.split("\n\n", 1)[0]
    first_block = re.sub(r"^(?:[A-Z0-9]+\s+)?ingredients?\s*[:\-]\s*", "", first_block, flags=re.IGNORECASE)
    parts = [p.strip(" .;:-") for p in INCI_SPLIT_RE.split(first_block)]
    cleaned = []
    for part in parts:
        part = re.sub(r"^(?:[A-Z0-9]{4,}\s+)?ingredients?\s*[:\-]\s*", "", part, flags=re.IGNORECASE).strip(" .;:-")
        part = _clean_ingredient_name(part)
        if part:
            cleaned.append(part)
        if len(cleaned) >= 80:
            break
    return cleaned if len(cleaned) >= 3 else []


def _explain(ingredients: list[str], page: FetchedPage) -> tuple[list[dict], str, bool]:
    detailed = ingredients[:25]
    rest = ingredients[25:]
    items: list[dict] = []
    summary = ""
    partial = bool(rest)
    if llm_configured():
        try:
            parsed = chat_json(
                system=EXPLAIN_INGREDIENTS_SYSTEM,
                user=(
                    "Ingredientlar:\n"
                    + "\n".join(detailed)
                    + "\n\nManba izohlari:\n"
                    + page.text[: settings.LLM_MAX_PAGE_CHARS]
                ),
                schema=IngredientExplanation,
            )
            by_norm = {normalize_text(i.inci_name): i for i in parsed.items}
            matched_any = False
            for name in detailed:
                found = by_norm.get(normalize_text(name))
                if found:
                    matched_any = True
                items.append(
                    {
                        "inci_name": name,
                        "name_uz": found.name_uz if found else None,
                        "function": found.function if found else None,
                        "benefits": found.benefits if found else None,
                        "possible_negative_effects": found.possible_negative_effects if found else None,
                    }
                )
                if not found or not found.function:
                    partial = True
            if matched_any:
                summary = parsed.summary
            else:
                items = []
                partial = True
        except LLMError:
            partial = True
    if not items:
        items = [
            {
                "inci_name": name,
                "name_uz": None,
                "function": None,
                "benefits": None,
                "possible_negative_effects": None,
            }
            for name in detailed
        ]
        partial = True
    for name in rest:
        items.append(
            {
                "inci_name": name,
                "name_uz": None,
                "function": None,
                "benefits": None,
                "possible_negative_effects": None,
            }
        )
    return items, summary, partial


def _priority_seed_urls(seed_urls: list[str], brand: str) -> list[str]:
    brand_token = (brand or "").lower().replace(" ", "")
    ranked = []
    for url in seed_urls:
        host = domain_of(url)
        preferred = any(item in host for item in PREFERRED_HOSTS)
        official = bool(brand_token) and brand_token in host.replace("-", "")
        if preferred or official:
            ranked.append(url)
    return ranked


def _openbeautyfacts_results(brand: str, name: str, barcode: str | None) -> list[SearchResult]:
    import httpx

    found: list[SearchResult] = []
    digits = "".join(ch for ch in (barcode or "") if ch.isdigit())
    urls = []
    if len(digits) >= 8:
        urls.append(f"https://world.openbeautyfacts.org/product/{digits}")
    try:
        with httpx.Client(timeout=settings.HTTP_TIMEOUT_SECONDS) as client:
            response = client.get(
                "https://world.openbeautyfacts.org/cgi/search.pl",
                params={
                    "search_terms": f"{brand} {name}".strip(),
                    "search_simple": 1,
                    "action": "process",
                    "json": 1,
                    "page_size": 3,
                },
                headers={"User-Agent": settings.SCRAPER_USER_AGENT},
            )
        if response.status_code == 200:
            for product in (response.json().get("products") or [])[:3]:
                url = product.get("url") or ""
                if url.startswith("http"):
                    urls.append(url)
    except Exception as exc:
        logger.info("Open Beauty Facts search failed: %s", exc)
    for url in urls:
        found.append(SearchResult(title=url, url=url, snippet="", source="openbeautyfacts"))
    return found


def _host_priority(url: str) -> int:
    host = domain_of(url)
    for idx, pref in enumerate(PREFERRED_HOSTS):
        if pref in host:
            return idx
    return len(PREFERRED_HOSTS)


def _rank_urls(results, seen_urls: set[str]):
    unique = dedupe_by_url(results, lambda item: item.url)
    filtered = []
    for item in unique:
        host = domain_of(item.url)
        if ("incidecoder.com" in host or "inkeedecoder.com" in host) and "/products/" not in item.url:
            continue
        seen_urls.add(item.url)
        filtered.append(item)
    filtered.sort(key=lambda r: _host_priority(r.url))
    return filtered


def _jaccard(a: list[str], b: list[str]) -> float:
    sa = {x.lower() for x in a}
    sb = {x.lower() for x in b}
    if not sa or not sb:
        return 0.0
    return len(sa & sb) / len(sa | sb)


def _empty(status: str, message: str) -> dict:
    return {
        "status": status,
        "summary": "",
        "full_inci_text": "",
        "items": [],
        "sources": [],
        "message": message,
    }
