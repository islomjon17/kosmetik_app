import base64
import json
import logging
import re
from concurrent.futures import ThreadPoolExecutor
from io import BytesIO

import httpx
from django.conf import settings
from PIL import Image, ImageOps

from apps.core.enums import IdentificationStatus, ProductCategory
from apps.pipeline.services.fetcher import domain_of
from apps.pipeline.services.lens_provider import LensMatch, public_media_url, search_lens
from apps.pipeline.services.llm_client import LLMError, LLMNotConfigured, chat_json, llm_configured
from apps.pipeline.services.normalize import core_name, slug_token, tokenize
from apps.pipeline.services.prompts.texts import (
    IDENTIFY_IMAGE_SYSTEM,
    IDENTIFY_RECONCILE_SYSTEM,
    IDENTIFY_TEXT_SYSTEM,
)
from apps.pipeline.services.schemas import Candidate, IdentificationResult
from apps.pipeline.services.search_providers import SearchError, get_search, search_configured

logger = logging.getLogger("apps.pipeline")

COSMETIC_HINTS = {
    "skincare": (
        "cleanser",
        "serum",
        "cream",
        "toner",
        "moisturizer",
        "moisturiser",
        "sunscreen",
        "spf",
        "niacinamide",
        "retinol",
        "essence",
        "lotion",
        "gel",
        "mask",
        "polisher",
        "exfoliat",
        "крем",
        "сыворот",
        "тоник",
        "маска",
    ),
    "makeup": (
        "foundation",
        "lipstick",
        "mascara",
        "concealer",
        "blush",
        "powder",
        "eyeliner",
        "palette",
        "помада",
        "тушь",
        "тональн",
    ),
}
OUT_OF_SCOPE_HINTS = (
    "parfum",
    "perfume",
    "eau de",
    "парфюм",
    "туалетная вода",
    "duxi",
    "shampoo",
    "шампун",
    "shampun",
    "hair dye",
    "краска для волос",
    "supplement",
    "dietary supplement",
    "vitamin supplement",
    "пищевая добавка",
    "бад",
)


def identify_text(query_text: str) -> dict:
    result = _identify_from_text(query_text)
    return result


def identify_scan(scan) -> dict:
    if scan.input_type == "image" and scan.image:
        return _identify_from_image(scan)
    return _identify_from_text(scan.query_text)


def _identify_from_text(query_text: str) -> dict:
    query_text = (query_text or "").strip()
    if not query_text:
        return _outcome(
            IdentificationStatus.NOT_IDENTIFIED,
            message="Mahsulot nomini kiriting yoki aniqroq rasm yuklang.",
        )
    if not llm_configured():
        return _outcome(
            IdentificationStatus.FAILED,
            message="Mahsulotni aniqlash uchun LLM xizmati sozlanmagan.",
            error=True,
        )
    try:
        parsed = chat_json(
            system=IDENTIFY_TEXT_SYSTEM,
            user=f'Foydalanuvchi so‘rovi: """{query_text}"""',
            schema=IdentificationResult,
        )
    except (LLMError, LLMNotConfigured) as exc:
        logger.warning("Text identification LLM failed: %s", exc)
        return _outcome(
            IdentificationStatus.FAILED,
            message="Mahsulotni aniqlashda xatolik yuz berdi.",
            error=True,
        )

    parsed = _apply_text_scope_hints(query_text, parsed)
    sources = []
    if parsed.is_cosmetic and parsed.category != "other" and search_configured():
        if parsed.brand and parsed.name:
            confirmed, sources = _confirm_with_search(parsed.brand, parsed.name)
            if (
                not confirmed
                and sources == []
                and parsed.confidence >= settings.IDENTIFY_CONFIDENCE_HIGH
                and len(tokenize(f"{parsed.brand} {parsed.name}")) < 3
            ):
                parsed.confidence = min(parsed.confidence, 0.7)
        elif not any(c.brand and c.name for c in parsed.candidates) and (parsed.brand or parsed.name):
            candidates, search_sources = _search_candidates(query_text, parsed)
            if candidates:
                parsed.candidates = candidates
            sources.extend(search_sources)
    return _decide(parsed, sources)


def _identify_from_image(scan) -> dict:
    if not llm_configured():
        return _outcome(
            IdentificationStatus.FAILED,
            message="Rasmdan aniqlash uchun Vision model sozlanmagan. Mahsulot nomini kiriting.",
            error=True,
        )

    public_url = public_media_url(getattr(scan.image, "url", None))
    parsed = None
    matches: list[LensMatch] = []
    lens_provider = ""
    lens_skipped = None
    with ThreadPoolExecutor(max_workers=2) as pool:
        vision_future = pool.submit(_run_vision, scan)
        lens_future = pool.submit(search_lens, scan.image.path, public_url)
        try:
            parsed = vision_future.result()
        except (LLMError, LLMNotConfigured, OSError) as exc:
            logger.warning("Image identification failed: %s", exc)
        try:
            matches, lens_provider, lens_skipped = lens_future.result()
        except Exception as exc:
            logger.warning("Lens search failed: %s", exc)
            lens_skipped = "provider_error"

    if parsed is None and not matches:
        return _with_lens_meta(
            _outcome(
                IdentificationStatus.FAILED,
                message="Rasmdan mahsulotni aniqlab bo‘lmadi. Mahsulot nomini kiriting yoki aniqroq rasm yuklang.",
                error=True,
            ),
            matches,
            lens_provider,
            lens_skipped,
        )

    if parsed is None:
        parsed = IdentificationResult(
            is_cosmetic=True,
            confidence=0.2,
            visible_text="",
        )

    evidence = _evidence_text(parsed, matches)
    if matches and llm_configured():
        try:
            parsed = chat_json(
                system=IDENTIFY_RECONCILE_SYSTEM,
                user=_reconcile_user(parsed, matches),
                schema=IdentificationResult,
            )
        except (LLMError, LLMNotConfigured) as exc:
            logger.warning("Identification reconcile failed: %s", exc)

    hint = (scan.query_text or "").strip()
    evidence = f"{evidence} {parsed.visible_text or ''} {hint}".strip()
    parsed = _ground_identification(parsed, evidence)
    parsed = _apply_lens_consensus(parsed, matches)

    barcode_text = ""
    if parsed.barcode:
        obf = _lookup_barcode(parsed.barcode)
        if obf:
            barcode_text = f"{obf.get('brand') or ''} {obf.get('name') or ''}".strip()
            if not parsed.brand and obf.get("brand") and _grounded(obf["brand"], evidence + " " + barcode_text):
                parsed.brand = obf.get("brand")
            if not parsed.name and obf.get("name"):
                parsed.name = obf.get("name")
            parsed.visible_text = parsed.visible_text or obf.get("name") or ""

    sources = [
        {"title": match.title, "url": match.link, "domain": domain_of(match.link)}
        for match in matches[:12]
        if match.link.startswith("http")
    ]
    if search_configured() and parsed.brand and parsed.name and parsed.is_cosmetic and parsed.category != "other":
        _confirmed, search_sources = _confirm_with_search(parsed.brand, parsed.name)
        sources.extend(search_sources)
    outcome = _decide(parsed, sources)
    outcome["ocr_text"] = parsed.visible_text or ""
    return _with_lens_meta(outcome, matches, lens_provider, lens_skipped)


def _run_vision(scan) -> IdentificationResult:
    image_b64, mime = _prepare_image(scan.image.path)
    hint = (scan.query_text or "").strip()
    user = "Rasmdagi kosmetika mahsulotini aniqla. Javob faqat JSON."
    if hint:
        user += f' Foydalanuvchi izohi: """{hint}"""'
    return chat_json(
        system=IDENTIFY_IMAGE_SYSTEM,
        user=user,
        schema=IdentificationResult,
        image_b64=image_b64,
        image_mime=mime,
    )


def _reconcile_user(parsed: IdentificationResult, matches: list[LensMatch]) -> str:
    lens_rows = []
    for match in matches[:12]:
        row = {"title": match.title, "source": match.source, "link": match.link}
        if match.price_text:
            row["price_text"] = match.price_text
        lens_rows.append(row)
    return (
        "Vision natijasi:\n"
        + json.dumps(parsed.model_dump(), ensure_ascii=False)
        + f'\nvisible_text: """{parsed.visible_text}"""\n'
        + f"barcode: {parsed.barcode or ''}\n"
        + "Lens natijalari:\n"
        + json.dumps(lens_rows, ensure_ascii=False)
    )


def _evidence_text(parsed: IdentificationResult, matches: list[LensMatch]) -> str:
    parts = [parsed.visible_text or ""]
    for match in matches[:12]:
        parts.extend([match.title, match.source])
    return " ".join(part for part in parts if part)


def _grounded(value: str | None, evidence: str) -> bool:
    tokens = tokenize(value or "")
    if not tokens:
        return False
    hay = tokenize(evidence)
    if len(tokens & hay) >= max(1, (len(tokens) + 1) // 2):
        return True
    compact_val = slug_token(value or "").replace("-", "")
    compact_hay = slug_token(evidence or "").replace("-", "")
    return len(compact_val) >= 3 and compact_val in compact_hay


def _ground_identification(parsed: IdentificationResult, evidence: str) -> IdentificationResult:
    if parsed.brand and not _grounded(parsed.brand, evidence):
        parsed.brand = None
    if parsed.name and not _grounded(parsed.name, evidence):
        parsed.name = None
    if parsed.variant and not _grounded(parsed.variant, evidence):
        parsed.variant = None
    if not parsed.brand and not parsed.name:
        parsed.confidence = min(parsed.confidence, 0.3)
    return parsed


def _apply_lens_consensus(parsed: IdentificationResult, matches: list[LensMatch]) -> IdentificationResult:
    if parsed.confidence >= settings.IDENTIFY_CONFIDENCE_HIGH and parsed.brand and parsed.name:
        return parsed
    consensus = _lens_consensus(matches)
    if not consensus:
        return parsed
    evidence = _evidence_text(parsed, matches)
    if not _grounded(consensus, evidence):
        return parsed
    tokens = [tok for tok in slug_token(consensus).split("-") if tok]
    if not parsed.brand and tokens and _grounded(tokens[0], evidence):
        parsed.brand = tokens[0]
    if not parsed.name:
        parsed.name = " ".join(tokens[1:]) if len(tokens) > 1 else consensus
    elif parsed.confidence < settings.IDENTIFY_CONFIDENCE_LOW:
        parsed.name = consensus
    hay = consensus.lower()
    if parsed.category == "unknown":
        if any(hint in hay for hint in COSMETIC_HINTS["makeup"]):
            parsed.category = "makeup"
            parsed.is_cosmetic = True
        elif any(hint in hay for hint in COSMETIC_HINTS["skincare"]):
            parsed.category = "skincare"
            parsed.is_cosmetic = True
    if any(hint in hay for hint in OUT_OF_SCOPE_HINTS):
        parsed.category = "other"
        parsed.is_cosmetic = True
    parsed.confidence = max(parsed.confidence, settings.IDENTIFY_CONFIDENCE_HIGH)
    return parsed


def _lens_consensus(matches: list[LensMatch]) -> str | None:
    phrases: dict[str, set[str]] = {}
    for match in matches[:12]:
        domain = domain_of(match.link) or (match.source or "").lower()
        if not domain:
            continue
        tokens = [tok for tok in slug_token(match.title).split("-") if len(tok) > 2]
        local: set[str] = set()
        for size in (4, 3, 2):
            for start in range(0, max(0, len(tokens) - size + 1)):
                local.add(" ".join(tokens[start : start + size]))
        for phrase in local:
            phrases.setdefault(phrase, set()).add(domain)
    ranked = [(phrase, domains) for phrase, domains in phrases.items() if len(domains) >= 2]
    if not ranked:
        return None
    ranked.sort(key=lambda item: (len(item[1]), len(item[0])), reverse=True)
    return ranked[0][0]


def _with_lens_meta(outcome: dict, matches: list[LensMatch], provider: str, skipped: str | None) -> dict:
    outcome["seed_urls"] = [match.link for match in matches if match.link.startswith("http")]
    outcome["lens_provider"] = provider
    outcome["lens_count"] = len(matches)
    outcome["lens_skipped_reason"] = skipped
    return outcome


def _prepare_image(path: str) -> tuple[str, str]:
    with Image.open(path) as img:
        img = ImageOps.exif_transpose(img)
        img = img.convert("RGB")
        img.thumbnail((1600, 1600))
        buf = BytesIO()
        img.save(buf, format="JPEG", quality=85)
    return base64.b64encode(buf.getvalue()).decode("ascii"), "image/jpeg"


def _lookup_barcode(barcode: str) -> dict | None:
    digits = "".join(ch for ch in barcode if ch.isdigit())
    if len(digits) < 8:
        return None
    url = f"https://world.openbeautyfacts.org/api/v2/product/{digits}.json"
    try:
        with httpx.Client(timeout=settings.HTTP_TIMEOUT_SECONDS) as client:
            response = client.get(url, headers={"User-Agent": settings.SCRAPER_USER_AGENT})
        if response.status_code != 200:
            return None
        data = response.json()
        product = data.get("product") or {}
        if data.get("status") != 1:
            return None
        return {
            "brand": product.get("brands") or None,
            "name": product.get("product_name") or product.get("product_name_en") or None,
        }
    except Exception:
        return None


def _confirm_with_search(brand: str, name: str) -> tuple[bool, list[dict]]:
    query = f"{brand} {name}".strip()
    try:
        results = get_search().search(query, lang="en", num=8)
    except SearchError:
        return True, []
    brand_tokens = tokenize(brand)
    brand_compact = slug_token(brand).replace("-", "")
    name_tokens = tokenize(name)
    sources = []
    confirmed = False
    for item in results:
        hay_text = f"{item.title} {item.snippet}"
        title_tokens = tokenize(hay_text)
        hay_compact = slug_token(hay_text).replace("-", "")
        brand_ok = (not brand_tokens) or bool(brand_tokens & title_tokens) or (
            len(brand_compact) >= 3 and brand_compact in hay_compact
        )
        name_ok = (not name_tokens) or len(name_tokens & title_tokens) >= 1
        if not (brand_ok and name_ok):
            continue
        confirmed = True
        sources.append({"title": item.title, "url": item.url, "domain": _domain(item.url)})
    return confirmed, sources[:5]


def _search_candidates(query_text: str, parsed: IdentificationResult) -> tuple[list[Candidate], list[dict]]:
    try:
        results = get_search().search(f"{query_text} skincare OR makeup", lang="en", num=6)
    except SearchError:
        return [], []
    candidates: list[Candidate] = []
    sources: list[dict] = []
    seen_titles: set[str] = set()
    brand_hint = parsed.brand or ""
    for item in results:
        clean_title = re.split(r"\s+[|\-–—:]\s+", item.title)[0].strip()
        if not clean_title or clean_title.lower() in seen_titles or len(clean_title) < 4:
            continue
        if brand_hint and brand_hint.lower() not in clean_title.lower():
            continue
        seen_titles.add(clean_title.lower())
        name_part = clean_title
        if brand_hint:
            name_part = re.sub(re.escape(brand_hint), "", clean_title, flags=re.IGNORECASE).strip(" -–—:")
        if not name_part:
            continue
        candidates.append(
            Candidate(
                brand=brand_hint or None,
                name=name_part[:120],
                variant=parsed.variant,
                category=parsed.category if parsed.category in {"skincare", "makeup"} else "skincare",
            )
        )
        sources.append({"title": item.title, "url": item.url, "domain": _domain(item.url)})
        if len(candidates) >= 4:
            break
    return candidates, sources


def _domain(url: str) -> str:
    from apps.pipeline.services.fetcher import domain_of

    return domain_of(url)


def _apply_text_scope_hints(query_text: str, parsed: IdentificationResult) -> IdentificationResult:
    hay = query_text.lower()
    if any(re.search(rf"(?<!\w){re.escape(hint)}", hay) for hint in OUT_OF_SCOPE_HINTS):
        parsed.is_cosmetic = True
        parsed.category = "other"
    elif parsed.category == "unknown":
        if any(hint in hay for hint in COSMETIC_HINTS["makeup"]):
            parsed.category = "makeup"
            parsed.is_cosmetic = True
        elif any(hint in hay for hint in COSMETIC_HINTS["skincare"]):
            parsed.category = "skincare"
            parsed.is_cosmetic = True
    return parsed


def _decide(parsed: IdentificationResult, sources: list[dict]) -> dict:
    candidates = [c.model_dump() for c in parsed.candidates]
    high = settings.IDENTIFY_CONFIDENCE_HIGH
    low = settings.IDENTIFY_CONFIDENCE_LOW
    if parsed.confidence < low and not parsed.brand and not parsed.name:
        return _outcome(
            IdentificationStatus.NOT_IDENTIFIED,
            category=parsed.category,
            confidence=parsed.confidence,
            message="Rasmdan mahsulotni aniqlab bo‘lmadi. Mahsulot nomini kiriting yoki aniqroq rasm yuklang.",
            sources=sources,
            ocr_text=parsed.visible_text,
        )
    if parsed.category == "other":
        return _outcome(
            IdentificationStatus.OUT_OF_SCOPE,
            category="other",
            confidence=parsed.confidence,
            message="Bu mahsulot MVP doirasidan tashqarida (faqat skincare va makeup).",
            sources=sources,
            ocr_text=parsed.visible_text,
        )
    if not parsed.is_cosmetic:
        return _outcome(
            IdentificationStatus.OUT_OF_SCOPE,
            category=parsed.category or ProductCategory.UNKNOWN,
            confidence=parsed.confidence,
            message="Bu mahsulot kosmetika emas. ReMagnit faqat skincare va makeup mahsulotlarini tahlil qiladi.",
            sources=sources,
            ocr_text=parsed.visible_text,
        )

    has_identity = bool(parsed.brand and parsed.name)
    multiple = len([c for c in parsed.candidates if c.brand or c.name]) >= 2

    if parsed.confidence < low or (not parsed.brand and not parsed.name):
        return _outcome(
            IdentificationStatus.NOT_IDENTIFIED,
            category=parsed.category,
            confidence=parsed.confidence,
            message="Rasmdan mahsulotni aniqlab bo‘lmadi. Mahsulot nomini kiriting yoki aniqroq rasm yuklang.",
            sources=sources,
            ocr_text=parsed.visible_text,
        )
    if (low <= parsed.confidence < high) or multiple or not has_identity:
        if not candidates and parsed.brand:
            candidates = [
                {
                    "brand": parsed.brand,
                    "name": parsed.name,
                    "variant": parsed.variant,
                    "category": parsed.category,
                }
            ]
        return _outcome(
            IdentificationStatus.AMBIGUOUS,
            category=parsed.category,
            confidence=parsed.confidence,
            candidates=candidates,
            message="Bir nechta mos mahsulot topildi. Iltimos, birini tanlang.",
            sources=sources,
            ocr_text=parsed.visible_text,
        )
    return _outcome(
        IdentificationStatus.IDENTIFIED,
        brand=parsed.brand,
        name=parsed.name,
        category=parsed.category if parsed.category in {"skincare", "makeup"} else "unknown",
        variant=parsed.variant,
        barcode=parsed.barcode,
        confidence=parsed.confidence,
        sources=sources,
        ocr_text=parsed.visible_text,
        message="",
    )


def _outcome(
    status: str,
    *,
    brand: str | None = None,
    name: str | None = None,
    category: str = "unknown",
    variant: str | None = None,
    barcode: str | None = None,
    confidence: float | None = None,
    candidates: list | None = None,
    sources: list | None = None,
    message: str = "",
    ocr_text: str = "",
    error: bool = False,
) -> dict:
    return {
        "status": status,
        "brand": brand,
        "name": name,
        "category": category,
        "variant": variant,
        "barcode": barcode,
        "confidence": confidence,
        "candidates": candidates or [],
        "sources": sources or [],
        "message": message,
        "ocr_text": ocr_text,
        "error": error,
    }
