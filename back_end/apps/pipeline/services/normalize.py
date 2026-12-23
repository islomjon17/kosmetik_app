import html as html_lib
import re
import unicodedata
from difflib import SequenceMatcher
from urllib.parse import parse_qsl, urlencode, urlparse, urlunparse


VOLUME_RE = re.compile(
    r"(\d+(?:[.,]\d+)?)\s*(ml|milliliter|millilitre|мл|g|gr|gram|г|kg|кг|oz)",
    re.IGNORECASE,
)
NON_ALNUM_RE = re.compile(r"[^a-z0-9]+")
ZERO_WIDTH_RE = re.compile(r"[\u200b\u200c\u200d\ufeff]")
PRICE_RE = re.compile(
    r"(?<!\d)(\d{1,3}(?:[ \u00a0.,]\d{3})+|\d+)(?:[.,](\d{1,2}))?\s*(so['’`]?m|som|sum|сум|uzs|ming|₽|руб|\$|usd)?",
    re.IGNORECASE,
)
PRICE_UNIT_RE = re.compile(r"(so['’`]?m|som|sum|сум|uzs|ming|₽|руб|\$|usd)", re.IGNORECASE)
PRICE_CONTEXT_RE = re.compile(r"(narx|narxi|цена|price|стоимост|скидк|чегирма)", re.IGNORECASE)


def strip_accents(value: str) -> str:
    normalized = unicodedata.normalize("NFKD", value)
    return "".join(ch for ch in normalized if not unicodedata.combining(ch))


def collapse_ws(value: str) -> str:
    return re.sub(r"\s+", " ", (value or "")).strip()


def normalize_text(value: str) -> str:
    value = ZERO_WIDTH_RE.sub("", html_lib.unescape(value or ""))
    value = strip_accents(value).lower()
    value = value.replace("ё", "е")
    return collapse_ws(value)


def slug_token(value: str) -> str:
    value = normalize_text(value)
    value = VOLUME_RE.sub(lambda m: f"{m.group(1).replace(',', '.')}{m.group(2).lower()}", value)
    value = NON_ALNUM_RE.sub(" ", value)
    return collapse_ws(value).replace(" ", "-")


def normalize_volume_token(value: str) -> str:
    if not value:
        return ""

    def repl(match: re.Match) -> str:
        number = match.group(1).replace(",", ".")
        if number.endswith(".0"):
            number = number[:-2]
        unit = match.group(2).lower()
        unit_map = {
            "milliliter": "ml",
            "millilitre": "ml",
            "мл": "ml",
            "gr": "g",
            "gram": "g",
            "г": "g",
            "кг": "kg",
        }
        unit = unit_map.get(unit, unit)
        return f"{number}{unit}"

    return VOLUME_RE.sub(repl, value)


def product_key(brand: str, name: str, variant: str | None = "") -> str:
    variant_norm = normalize_volume_token(variant or "")
    return f"{slug_token(brand)}|{slug_token(name)}|{slug_token(variant_norm)}"


def tokenize(value: str) -> set[str]:
    text = slug_token(normalize_volume_token(value or "")).replace("-", " ")
    return {tok for tok in text.split() if len(tok) > 1}


def similarity(a: str, b: str) -> float:
    return SequenceMatcher(None, normalize_text(a), normalize_text(b)).ratio()


def parse_price_number(raw: str) -> float | None:
    if raw is None:
        return None
    text = str(raw).strip()
    if not text:
        return None
    ming = bool(re.search(r"\bming\b", text, re.IGNORECASE))
    cleaned = text.lower()
    cleaned = cleaned.replace("so‘m", "").replace("so'm", "").replace("som", "")
    cleaned = cleaned.replace("сум", "").replace("uzs", "").replace("ming", "")
    cleaned = cleaned.replace("\u00a0", " ").strip()
    if re.fullmatch(r"\d{1,3}(?:[ .]\d{3})+", cleaned):
        cleaned = cleaned.replace(" ", "").replace(".", "")
    elif re.fullmatch(r"\d{1,3}(?:,\d{3})+", cleaned):
        cleaned = cleaned.replace(",", "")
    else:
        cleaned = cleaned.replace(" ", "").replace(",", ".")
        if cleaned.count(".") > 1:
            cleaned = cleaned.replace(".", "")
    try:
        value = float(cleaned)
    except ValueError:
        return None
    if ming:
        value *= 1000
    return value if value > 0 else None


def extract_prices(text: str) -> list[float]:
    found: list[float] = []
    source = text or ""
    for match in PRICE_RE.finditer(source):
        raw = match.group(0)
        has_unit = bool(PRICE_UNIT_RE.search(raw))
        window = source[max(0, match.start() - 25) : min(len(source), match.end() + 25)]
        has_context = bool(PRICE_CONTEXT_RE.search(window))
        if not has_unit and not has_context:
            continue
        value = parse_price_number(raw)
        if not value or value < 1000:
            continue
        if not has_unit and 1990 <= value <= 2035:
            continue
        found.append(value)
    return found


def price_appears_in_text(price: float, text: str) -> bool:
    if not text:
        return False
    target = int(round(price))
    variants = {
        str(target),
        f"{target:,}".replace(",", " "),
        f"{target:,}".replace(",", "."),
        f"{target:,}",
    }
    haystack = html_lib.unescape(text).replace("\u00a0", " ")
    compact = re.sub(r"[^\d]", "", haystack)
    if str(target) in compact:
        return True
    return any(v in haystack for v in variants)


def quote_in_source(quote: str, source: str) -> bool:
    q = normalize_text(quote)
    s = normalize_text(source)
    if not q or not s:
        return False
    if q in s:
        return True
    q2 = re.sub(r"[^\w\s]", "", q)
    s2 = re.sub(r"[^\w\s]", "", s)
    return bool(q2) and q2 in s2


def extract_volume(text: str) -> str | None:
    match = VOLUME_RE.search(text or "")
    if not match:
        return None
    return normalize_volume_token(match.group(0)).replace(" ", "")


def volumes_match(requested: str | None, candidate_text: str) -> bool:
    req = extract_volume(requested or "")
    if not req:
        return True
    found = extract_volume(candidate_text or "")
    if not found:
        return True
    req_num = re.match(r"(\d+(?:\.\d+)?)", req)
    found_num = re.match(r"(\d+(?:\.\d+)?)", found)
    if not req_num or not found_num:
        return req == found
    a = float(req_num.group(1))
    b = float(found_num.group(1))
    if a == 0:
        return False
    return abs(a - b) / a <= 0.05 and req[-2:] == found[-2:]


SET_MARKERS = (
    " набор",
    "nabor",
    " set",
    "set ",
    "to'plam",
    "to‘plam",
    "миниатюр",
    "miniature",
    "mini ",
    " refill",
    "tester",
    "тестер",
    "2 шт",
    "2шт",
    "duo pack",
)


def looks_like_bundle(text: str) -> bool:
    hay = f" {normalize_text(text)} "
    return any(marker in hay for marker in SET_MARKERS)


_LATIN_TO_CYR = str.maketrans(
    {
        "a": "а",
        "b": "б",
        "c": "к",
        "d": "д",
        "e": "е",
        "f": "ф",
        "g": "г",
        "h": "х",
        "i": "и",
        "j": "ж",
        "k": "к",
        "l": "л",
        "m": "м",
        "n": "н",
        "o": "о",
        "p": "п",
        "q": "к",
        "r": "р",
        "s": "с",
        "t": "т",
        "u": "у",
        "v": "в",
        "w": "в",
        "x": "кс",
        "y": "й",
        "z": "з",
    }
)
_RU_WORDS = {
    "cleanser": "гель для умывания",
    "cream": "крем",
    "serum": "сыворотка",
    "toner": "тоник",
    "sunscreen": "солнцезащитный",
    "moisturizer": "увлажняющий",
    "moisturiser": "увлажняющий",
    "lotion": "лосьон",
    "mask": "маска",
    "foundation": "тональный крем",
    "lipstick": "помада",
    "mascara": "тушь",
}


def core_name(name: str) -> str:
    return collapse_ws(VOLUME_RE.sub(" ", name or ""))


def transliterate_ru(value: str) -> str:
    text = normalize_text(value)
    for english, russian in _RU_WORDS.items():
        text = re.sub(rf"\b{english}\b", russian, text)
    return collapse_ws(text.translate(_LATIN_TO_CYR))


def query_variants(brand: str, name: str, variant: str = "") -> list[str]:
    full = collapse_ws(f"{brand} {name} {variant}")
    short = collapse_ws(f"{brand} {core_name(name)}")
    russian = transliterate_ru(short)
    variants: list[str] = []
    for item in (full, short, russian):
        if item and item.lower() not in {existing.lower() for existing in variants}:
            variants.append(item)
    return variants


def expand_queries(product: dict, suffixes: list[str], *, limit: int | None = None) -> list[str]:
    from django.conf import settings

    cap = limit if limit is not None else settings.SEARCH_MAX_QUERIES_PER_MODULE
    brand = product.get("brand") or ""
    name = product.get("name") or ""
    variant = product.get("variant") or ""
    full = collapse_ws(f"{brand} {name} {variant}")
    short = collapse_ws(f"{brand} {core_name(name)}")
    search_bases: list[str] = []
    for item in (short, full):
        if item and item.lower() not in {existing.lower() for existing in search_bases}:
            search_bases.append(item)
    if not search_bases:
        return []

    queries: list[str] = []
    if not suffixes:
        return search_bases[:cap]

    # Cover every suffix once before repeating with alternate volume/variant forms,
    # keeping at least one variant-specific query when full differs from short.
    for idx, suffix in enumerate(suffixes):
        base = full if (idx == 0 and full in search_bases) else search_bases[0]
        query = collapse_ws(f"{base} {suffix}")
        if query and query not in queries:
            queries.append(query)
        if len(queries) >= cap:
            return queries

    for base in search_bases:
        for suffix in suffixes:
            query = collapse_ws(f"{base} {suffix}")
            if query and query not in queries:
                queries.append(query)
            if len(queries) >= cap:
                return queries
    return queries


CJK_RE = re.compile(r"[\u4e00-\u9fff]{2,}")
REGION_HL = {"uz": "en", "ru": "ru", "cn": "zh-cn", "global": "en"}


def search_regions() -> list[str]:
    from django.conf import settings

    raw = getattr(settings, "SEARCH_REGIONS", None) or ["uz", "ru", "cn"]
    if isinstance(raw, str):
        raw = [part.strip() for part in raw.split(",")]
    regions = []
    for item in raw:
        code = str(item).strip().lower()
        if code in {"uz", "ru", "cn"} and code not in regions:
            regions.append(code)
    return regions or ["uz"]


def international_regions() -> list[str]:
    return [region for region in search_regions() if region in {"ru", "cn"}]


def chinese_visible_name(product: dict) -> str:
    text = " ".join(
        str(product.get(key) or "")
        for key in ("visible_text", "brand", "name")
    )
    found = CJK_RE.findall(text)
    return collapse_ws(" ".join(found[:4]))


def regional_queries(product: dict, purpose: str) -> list[dict]:
    from django.conf import settings

    cap = max(1, int(getattr(settings, "INTERNATIONAL_SEARCH_MAX_QUERIES", 4) or 4))
    brand = product.get("brand") or ""
    name = core_name(product.get("name") or "")
    base = collapse_ws(f"{brand} {name}")
    cn_base = chinese_visible_name(product) or base
    if not base and not cn_base:
        return []

    templates = {
        "ingredients": {
            "ru": [
                f'"{base}" состав INCI',
                f'"{base}" состав (site:goldapple.ru OR site:letu.ru OR site:rivegauche.ru OR site:randewoo.ru OR site:kosmetista.ru OR site:makeupstore.ru)',
            ],
            "cn": [f'"{cn_base}" 成分', f'"{cn_base}" 成分 site:bevol.cn'],
        },
        "reviews": {
            "ru": [
                f'"{base}" отзывы (site:irecommend.ru OR site:otzovik.com OR site:kosmetista.ru)',
                f'"{base}" отзывы (site:goldapple.ru OR site:ozon.ru OR site:wildberries.ru)',
            ],
            "cn": [
                f'"{cn_base}" 评价 (site:zhihu.com OR site:bevol.cn)',
                f'"{cn_base}" 评价 (site:jd.com OR site:tmall.com OR site:xiaohongshu.com)',
            ],
        },
        "pricing": {
            "ru": [
                f'"{base}" купить цена (site:goldapple.ru OR site:letu.ru OR site:rivegauche.ru OR site:randewoo.ru)',
                f'"{base}" цена (site:ozon.ru OR site:wildberries.ru OR site:market.yandex.ru)',
            ],
            "cn": [
                f'"{cn_base}" 价格 (site:jd.com OR site:tmall.com)',
                f'"{cn_base}" 价格 (site:taobao.com OR site:vip.com)',
            ],
        },
    }
    queries: list[dict] = []
    for region in international_regions():
        for query in templates.get(purpose, {}).get(region, []):
            item = {"region": region, "query": collapse_ws(query), "hl": REGION_HL[region], "gl": region}
            if item["query"] and item not in queries:
                queries.append(item)
            if len(queries) >= cap:
                return queries
    return queries


def region_from_url(url: str) -> str:
    host = (urlparse(url or "").netloc or "").lower()
    if host.startswith("www."):
        host = host[4:]
    ru_hosts = (
        "irecommend.ru",
        "otzovik.com",
        "kosmetista.ru",
        "goldapple.ru",
        "ozon.ru",
        "wildberries.ru",
        "letu.ru",
        "rivegauche.ru",
        "randewoo.ru",
        "makeupstore.ru",
        "market.yandex.ru",
    )
    cn_hosts = ("zhihu.com", "bevol.cn", "jd.com", "tmall.com", "taobao.com", "xiaohongshu.com", "vip.com")
    if host.endswith(".uz") or host in {"uzum.uz", "makeup.uz"}:
        return "uz"
    if host.endswith(".ru") or any(host == item or host.endswith("." + item) for item in ru_hosts):
        return "ru"
    if host.endswith(".cn") or any(host == item or host.endswith("." + item) for item in cn_hosts):
        return "cn"
    return "global"


def normalize_result_url(url: str) -> str:
    parsed = urlparse(url or "")
    host = (parsed.netloc or "").lower()
    if host.startswith("www."):
        host = host[4:]
    kept = [
        (key, value)
        for key, value in parse_qsl(parsed.query, keep_blank_values=True)
        if not key.lower().startswith("utm_")
        and key.lower() not in {"fbclid", "gclid", "srsltid", "yclid", "_openstat", "ref"}
    ]
    path = parsed.path.rstrip("/") or "/"
    return urlunparse((parsed.scheme.lower() or "https", host, path, "", urlencode(kept), ""))


def dedupe_by_url(items, url_of) -> list:
    seen: set[str] = set()
    unique = []
    for item in items:
        key = normalize_result_url(url_of(item))
        if not key or key in seen:
            continue
        seen.add(key)
        unique.append(item)
    return unique
