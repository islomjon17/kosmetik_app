import logging
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import timedelta

from django.conf import settings
from django.core.cache import cache
from django.db import transaction
from django.utils import timezone

from apps.catalog.models import Product
from apps.core.enums import (
    IdentificationStatus,
    ModuleStatus,
    PRICE_CHANNEL_ORDER,
    ScanStatus,
)
from apps.pipeline.services.identification import identify_scan
from apps.pipeline.services.ingredients import run_ingredients
from apps.pipeline.services.normalize import product_key
from apps.pipeline.services.pricing import run_pricing
from apps.pipeline.services.reviews import run_reviews
from apps.scans.models import (
    IngredientItem,
    IngredientReport,
    PipelineStepLog,
    InternationalOffer,
    PriceOffer,
    ReviewItem,
    ReviewReport,
    ScanRequest,
    SourceLink,
)

logger = logging.getLogger("apps.pipeline")


def run_pipeline(scan_id: str) -> None:
    started = time.monotonic()
    try:
        scan = ScanRequest.objects.get(pk=scan_id)
    except ScanRequest.DoesNotExist:
        logger.error("Scan not found: %s", scan_id)
        return

    try:
        _set_status(scan, ScanStatus.IDENTIFYING, 15)
        ident_started = time.monotonic()
        outcome = identify_scan(scan)
        _log(scan, "identify", "ok" if not outcome.get("error") else "error", ident_started, outcome)
        if outcome.get("lens_skipped_reason"):
            PipelineStepLog.objects.create(
                scan=scan,
                step="lens",
                status="skipped",
                duration_ms=0,
                detail={
                    "skipped_reason": outcome.get("lens_skipped_reason"),
                    "provider": outcome.get("lens_provider") or "",
                    "count": outcome.get("lens_count") or 0,
                },
            )
        _apply_identification(scan, outcome)

        if outcome["status"] in {IdentificationStatus.NOT_IDENTIFIED, IdentificationStatus.FAILED}:
            _skip_modules(scan, "Mahsulot aniqlanmagani uchun tahlil qilinmadi.")
            code = "product_not_identified" if outcome["status"] == IdentificationStatus.NOT_IDENTIFIED else "identification_failed"
            _finish(scan, ScanStatus.FAILED, code, outcome.get("message") or "")
            return
        if outcome["status"] == IdentificationStatus.OUT_OF_SCOPE:
            _skip_modules(scan, "Mahsulot MVP doirasidan tashqarida.")
            _finish(scan, ScanStatus.FAILED, "out_of_scope", outcome.get("message") or "")
            return
        if outcome["status"] == IdentificationStatus.AMBIGUOUS:
            _skip_modules(scan, "Mahsulot noaniq bo‘lgani uchun tahlil qilinmadi.")
            _finish(scan, ScanStatus.PARTIAL, "", "")
            return

        product = scan.product
        cache_key = f"scan:product:{product.product_key}"
        cached_id = cache.get(cache_key)
        if cached_id and str(cached_id) != str(scan.id):
            if _copy_cached(scan, cached_id):
                return

        _set_status(scan, ScanStatus.FETCHING_DATA, 35)
        scan.ingredients_status = ModuleStatus.RUNNING
        scan.reviews_status = ModuleStatus.RUNNING
        scan.pricing_status = ModuleStatus.RUNNING
        scan.save(update_fields=["ingredients_status", "reviews_status", "pricing_status", "updated_at"])

        product_payload = {
            "brand": product.brand,
            "name": product.name,
            "variant": product.variant,
            "category": product.category,
            "barcode": product.barcode,
            "visible_text": scan.ocr_text or "",
        }
        seed_urls = list(outcome.get("seed_urls") or [])
        pages: dict = {}
        seen_urls: set[str] = set()
        results = {}
        timeout = max(15, settings.SCAN_TOTAL_TIMEOUT_SECONDS - int(time.monotonic() - started) - 5)
        module_deadline = time.monotonic() + max(10, timeout - 22)
        pool = ThreadPoolExecutor(max_workers=3)
        futures = {
            pool.submit(run_ingredients, product_payload, pages, seen_urls, list(seed_urls), deadline=module_deadline): "ingredients",
            pool.submit(run_reviews, product_payload, pages, seen_urls, list(seed_urls), deadline=module_deadline): "reviews",
            pool.submit(run_pricing, product_payload, pages, seen_urls, list(seed_urls), deadline=module_deadline): "pricing",
        }
        try:
            for future in as_completed(futures, timeout=timeout):
                module = futures[future]
                try:
                    results[module] = future.result()
                except Exception as exc:
                    logger.exception("Module %s failed", module)
                    results[module] = _failed_module(module, str(exc))
                if module == "ingredients":
                    _save_ingredients(scan, results[module])
                elif module == "reviews":
                    _save_reviews(scan, results[module])
                elif module == "pricing":
                    _save_pricing(scan, results[module])
                _save_skip_logs(scan, module, results[module])
                done_count = len(results)
                progress_map = {1: 55, 2: 72, 3: 88}
                _set_status(
                    scan,
                    ScanStatus.ANALYZING if done_count == 3 else ScanStatus.FETCHING_DATA,
                    progress_map.get(done_count, 85),
                )
        except TimeoutError:
            for future, module in futures.items():
                if module not in results:
                    results[module] = _failed_module(module, "timeout")
                    if module == "ingredients":
                        _save_ingredients(scan, results[module])
                    elif module == "reviews":
                        _save_reviews(scan, results[module])
                    elif module == "pricing":
                        _save_pricing(scan, results[module])
        finally:
            pool.shutdown(wait=False, cancel_futures=True)

        final = _final_status(scan)
        _finish(scan, final, "", "")
        useful_modules = [
            m for m in (scan.ingredients_status, scan.reviews_status, scan.pricing_status)
            if m in {ModuleStatus.FOUND, ModuleStatus.PARTIAL}
        ]
        if useful_modules:
            cache.set(cache_key, str(scan.id), settings.PRICE_CACHE_TTL_HOURS * 3600)
            if scan.image_sha256:
                cache.set(f"scan:image:{scan.image_sha256}", str(scan.id), settings.CACHE_TTL_HOURS * 3600)
    except Exception:
        logger.exception("Pipeline crashed for %s", scan_id)
        scan.refresh_from_db()
        _finish(scan, ScanStatus.FAILED, "internal_error", "Kutilmagan server xatosi yuz berdi.")


def _apply_identification(scan: ScanRequest, outcome: dict) -> None:
    scan.identification_status = outcome["status"]
    scan.identification_confidence = outcome.get("confidence")
    scan.identification_candidates = outcome.get("candidates") or []
    scan.identification_message = outcome.get("message") or ""
    scan.ocr_text = outcome.get("ocr_text") or scan.ocr_text
    if outcome["status"] == IdentificationStatus.IDENTIFIED:
        key = product_key(outcome["brand"], outcome["name"], outcome.get("variant") or "")
        product, _created = Product.objects.get_or_create(
            product_key=key,
            defaults={
                "brand": outcome["brand"],
                "name": outcome["name"],
                "category": outcome.get("category") or "unknown",
                "variant": outcome.get("variant") or "",
                "barcode": outcome.get("barcode") or "",
            },
        )
        scan.product = product
    scan.save()
    for source in outcome.get("sources") or []:
        _save_source(scan, SourceLink.Module.IDENTIFICATION, source)


def _skip_modules(scan: ScanRequest, message: str) -> None:
    scan.ingredients_status = ModuleStatus.SKIPPED
    scan.reviews_status = ModuleStatus.SKIPPED
    scan.pricing_status = ModuleStatus.SKIPPED
    scan.save(update_fields=["ingredients_status", "reviews_status", "pricing_status", "updated_at"])
    IngredientReport.objects.update_or_create(
        scan=scan,
        defaults={"status": ModuleStatus.SKIPPED, "summary_uz": "", "full_inci_text": "", "message": message},
    )
    ReviewReport.objects.update_or_create(
        scan=scan,
        defaults={
            "status": ModuleStatus.SKIPPED,
            "summary_uz": "",
            "positive_found_count": 0,
            "negative_found_count": 0,
            "message": message,
        },
    )
    skip_price_msg = "Mahsulot aniqlanmagani uchun qidirilmadi."
    for channel in PRICE_CHANNEL_ORDER:
        PriceOffer.objects.update_or_create(
            scan=scan,
            channel=channel,
            defaults={"status": "not_found", "message": skip_price_msg, "currency": "UZS"},
        )


def _save_ingredients(scan: ScanRequest, data: dict) -> None:
    report, _ = IngredientReport.objects.update_or_create(
        scan=scan,
        defaults={
            "status": data.get("status") or ModuleStatus.FAILED,
            "summary_uz": data.get("summary") or "",
            "full_inci_text": data.get("full_inci_text") or "",
            "message": data.get("message") or "",
        },
    )
    report.items.all().delete()
    for item in data.get("items") or []:
        IngredientItem.objects.create(
            report=report,
            position=item["position"],
            inci_name=item["inci_name"],
            name_uz=item.get("name_uz") or "",
            function_uz=item.get("function") or "",
            benefits_uz=item.get("benefits") or "",
            possible_negative_effects_uz=item.get("possible_negative_effects") or "",
            source_urls=item.get("source_urls") or [],
        )
    scan.ingredients_status = report.status
    scan.save(update_fields=["ingredients_status", "updated_at"])
    for source in data.get("sources") or []:
        _save_source(scan, SourceLink.Module.INGREDIENTS, source)


def _save_reviews(scan: ScanRequest, data: dict) -> None:
    report, _ = ReviewReport.objects.update_or_create(
        scan=scan,
        defaults={
            "status": data.get("status") or ModuleStatus.FAILED,
            "summary_uz": data.get("summary") or "",
            "positive_found_count": data.get("positive_found_count") or 0,
            "negative_found_count": data.get("negative_found_count") or 0,
            "message": data.get("message") or "",
        },
    )
    report.items.all().delete()
    for sentiment, key in (("positive", "positive"), ("negative", "negative")):
        for idx, item in enumerate((data.get(key) or [])[:3], start=1):
            ReviewItem.objects.create(
                report=report,
                sentiment=sentiment,
                position=idx,
                text=item["text"],
                text_uz=item.get("text_uz") or "",
                language=item.get("language") or "",
                author=item.get("author") or "",
                rating=item.get("rating"),
                review_date=item.get("review_date") or "",
                source_url=item["source_url"],
                source_name=item.get("source_name") or "",
                source_region=item.get("source_region") or "",
                quote_verified=True,
            )
    scan.reviews_status = report.status
    scan.save(update_fields=["reviews_status", "updated_at"])
    for source in data.get("sources") or []:
        _save_source(scan, SourceLink.Module.REVIEWS, source)


def _save_pricing(scan: ScanRequest, data: dict) -> None:
    best_channel = (data.get("best_overall") or {}).get("channel")
    channels = {c["channel"]: c for c in data.get("channels") or []}
    for channel in PRICE_CHANNEL_ORDER:
        item = channels.get(channel) or {
            "status": "not_found",
            "offer": None,
            "message": f"Topilmadi: bu mahsulot bo‘yicha {channel}da tasdiqlangan xarid taklifi topilmadi.",
        }
        offer = item.get("offer")
        defaults = {
            "status": item.get("status") or "not_found",
            "message": item.get("message") or "",
            "currency": "UZS",
            "is_best_overall": channel == best_channel,
            "price": None,
            "original_price": None,
            "original_currency": "",
            "seller_name": "",
            "product_title": "",
            "matched_variant": "",
            "url": "",
            "in_stock": None,
        }
        if item.get("status") == "found" and offer:
            defaults.update(
                {
                    "price": offer["price"],
                    "original_price": offer.get("original_price"),
                    "original_currency": offer.get("original_currency") or "UZS",
                    "seller_name": offer.get("seller_name") or "",
                    "product_title": offer.get("product_title") or "",
                    "matched_variant": offer.get("matched_variant") or "",
                    "url": offer.get("url") or "",
                    "in_stock": offer.get("in_stock"),
                }
            )
        PriceOffer.objects.update_or_create(scan=scan, channel=channel, defaults=defaults)
        if offer and offer.get("url"):
            _save_source(
                scan,
                SourceLink.Module.PRICING,
                {"title": offer.get("seller_name") or channel, "url": offer["url"], "domain": ""},
            )
    InternationalOffer.objects.filter(scan=scan).delete()
    for item in data.get("international_offers") or []:
        InternationalOffer.objects.create(
            scan=scan,
            region=item.get("region") or "",
            marketplace=item.get("marketplace") or "",
            seller_name=item.get("seller_name") or "",
            price=item.get("price") or 0,
            currency=item.get("currency") or "",
            price_uzs=item.get("price_uzs"),
            url=item.get("url") or "",
            product_title=item.get("product_title") or "",
        )
        if item.get("url"):
            _save_source(
                scan,
                SourceLink.Module.PRICING,
                {"title": item.get("seller_name") or item.get("marketplace") or "", "url": item["url"], "domain": item.get("marketplace") or ""},
            )
    scan.pricing_status = data.get("status") or ModuleStatus.FAILED
    scan.save(update_fields=["pricing_status", "updated_at"])


def _copy_cached(scan: ScanRequest, cached_id: str) -> bool:
    try:
        source = ScanRequest.objects.select_related("product").get(pk=cached_id)
    except ScanRequest.DoesNotExist:
        return False
    ttl = timedelta(hours=settings.PRICE_CACHE_TTL_HOURS)
    if not source.finished_at or timezone.now() - source.finished_at > ttl:
        return False
    if source.status not in {ScanStatus.COMPLETED, ScanStatus.PARTIAL}:
        return False
    if not any(
        s in {ModuleStatus.FOUND, ModuleStatus.PARTIAL}
        for s in (source.ingredients_status, source.reviews_status, source.pricing_status)
    ):
        return False
    scan.product = source.product
    scan.identification_status = source.identification_status
    scan.identification_confidence = source.identification_confidence
    scan.identification_candidates = source.identification_candidates
    scan.identification_message = source.identification_message
    scan.cached = True
    scan.save()
    if hasattr(source, "ingredient_report"):
        data = {
            "status": source.ingredient_report.status,
            "summary": source.ingredient_report.summary_uz,
            "full_inci_text": source.ingredient_report.full_inci_text,
            "message": source.ingredient_report.message,
            "items": [
                {
                    "position": i.position,
                    "inci_name": i.inci_name,
                    "name_uz": i.name_uz or None,
                    "function": i.function_uz or None,
                    "benefits": i.benefits_uz or None,
                    "possible_negative_effects": i.possible_negative_effects_uz or None,
                    "source_urls": i.source_urls,
                }
                for i in source.ingredient_report.items.all()
            ],
            "sources": [
                {"title": s.title, "url": s.url, "domain": s.domain}
                for s in source.source_links.filter(module="ingredients")
            ],
        }
        _save_ingredients(scan, data)
    if hasattr(source, "review_report"):
        positives = []
        negatives = []
        for item in source.review_report.items.all():
            payload = {
                "text": item.text,
                "text_uz": item.text_uz,
                "language": item.language,
                "author": item.author or None,
                "rating": item.rating,
                "review_date": item.review_date,
                "source_url": item.source_url,
                "source_name": item.source_name,
                "source_region": item.source_region or "global",
            }
            (positives if item.sentiment == "positive" else negatives).append(payload)
        _save_reviews(
            scan,
            {
                "status": source.review_report.status,
                "summary": source.review_report.summary_uz,
                "positive": positives,
                "negative": negatives,
                "positive_found_count": source.review_report.positive_found_count,
                "negative_found_count": source.review_report.negative_found_count,
                "message": source.review_report.message,
                "sources": [
                    {"title": s.title, "url": s.url, "domain": s.domain}
                    for s in source.source_links.filter(module="reviews")
                ],
            },
        )
    pricing_channels = []
    best = None
    for offer in source.price_offers.all():
        payload_offer = None
        if offer.status == "found":
            payload_offer = {
                "price": float(offer.price),
                "currency": "UZS",
                "original_price": float(offer.original_price) if offer.original_price is not None else None,
                "original_currency": offer.original_currency,
                "seller_name": offer.seller_name,
                "product_title": offer.product_title,
                "matched_variant": offer.matched_variant,
                "url": offer.url,
                "in_stock": offer.in_stock,
            }
            if offer.is_best_overall:
                best = {
                    "channel": offer.channel,
                    "price": float(offer.price),
                    "currency": "UZS",
                    "seller_name": offer.seller_name,
                    "url": offer.url,
                }
        pricing_channels.append(
            {
                "channel": offer.channel,
                "status": offer.status,
                "offer": payload_offer,
                "message": offer.message,
            }
        )
    _save_pricing(
        scan,
        {
            "status": source.pricing_status,
            "channels": pricing_channels,
            "best_overall": best,
            "international_offers": [
                {
                    "region": item.region,
                    "marketplace": item.marketplace,
                    "seller_name": item.seller_name,
                    "price": float(item.price),
                    "currency": item.currency,
                    "price_uzs": float(item.price_uzs) if item.price_uzs is not None else None,
                    "url": item.url,
                    "product_title": item.product_title,
                }
                for item in source.international_offers.all()
            ],
        },
    )
    for link in source.source_links.filter(module="identification"):
        _save_source(scan, SourceLink.Module.IDENTIFICATION, {"title": link.title, "url": link.url, "domain": link.domain})
    _finish(scan, source.status, source.error_code, source.error_message)
    return True


def _final_status(scan: ScanRequest) -> str:
    scan.refresh_from_db()
    modules = [scan.ingredients_status, scan.reviews_status, scan.pricing_status]
    if (
        scan.ingredients_status == ModuleStatus.FOUND
        and scan.reviews_status == ModuleStatus.FOUND
        and scan.pricing_status == ModuleStatus.FOUND
    ):
        return ScanStatus.COMPLETED
    if scan.identification_status == IdentificationStatus.IDENTIFIED:
        return ScanStatus.PARTIAL
    return ScanStatus.FAILED


def _failed_module(module: str, reason: str) -> dict:
    if module == "ingredients":
        return {
            "status": ModuleStatus.FAILED,
            "summary": "",
            "full_inci_text": "",
            "items": [],
            "sources": [],
            "message": "Tekshirib bo‘lmadi: tarkib tahlili yakunlanmadi.",
        }
    if module == "reviews":
        return {
            "status": ModuleStatus.FAILED,
            "summary": "",
            "positive": [],
            "negative": [],
            "positive_found_count": 0,
            "negative_found_count": 0,
            "sources": [],
            "message": "Tekshirib bo‘lmadi: sharhlar tahlili yakunlanmadi.",
        }
    channels = []
    for channel in PRICE_CHANNEL_ORDER:
        channels.append(
            {
                "channel": channel,
                "status": "failed",
                "offer": None,
                "message": "Tekshirib bo‘lmadi: narx manbalarini yuklashda xatolik yuz berdi.",
            }
        )
    return {
        "status": ModuleStatus.FAILED,
        "currency": "UZS",
        "channels": channels,
        "best_overall": None,
        "message": "Narx manbalarini tekshirib bo‘lmadi.",
        "international_offers": [],
    }


def _save_skip_logs(scan: ScanRequest, module: str, data: dict) -> None:
    for item in data.get("skip_logs") or []:
        PipelineStepLog.objects.create(
            scan=scan,
            step=f"{module}_skip",
            status="skipped",
            duration_ms=0,
            detail=item,
        )


def _save_source(scan: ScanRequest, module: str, source: dict) -> None:
    url = source.get("url") or ""
    if not url.startswith("http"):
        return
    from apps.pipeline.services.fetcher import domain_of

    SourceLink.objects.get_or_create(
        scan=scan,
        module=module,
        url=url[:1000],
        defaults={
            "title": (source.get("title") or "")[:500],
            "domain": source.get("domain") or domain_of(url),
        },
    )


def _set_status(scan: ScanRequest, status: str, progress: int) -> None:
    scan.status = status
    scan.progress = progress
    scan.save(update_fields=["status", "progress", "updated_at"])


def _finish(scan: ScanRequest, status: str, error_code: str, error_message: str) -> None:
    scan.status = status
    scan.progress = 100
    scan.error_code = error_code or ""
    scan.error_message = (error_message or "")[:500]
    scan.finished_at = timezone.now()
    scan.save()


def _log(scan: ScanRequest, step: str, status: str, started: float, detail: dict) -> None:
    safe = {
        "status": detail.get("status"),
        "message": detail.get("message"),
        "confidence": detail.get("confidence"),
        "lens_provider": detail.get("lens_provider"),
        "lens_count": detail.get("lens_count"),
        "skipped_reason": detail.get("lens_skipped_reason"),
    }
    PipelineStepLog.objects.create(
        scan=scan,
        step=step,
        status=status,
        duration_ms=int((time.monotonic() - started) * 1000),
        detail=safe,
    )
