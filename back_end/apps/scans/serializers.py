from django.conf import settings
from rest_framework import serializers

from apps.core.enums import CHANNEL_LABELS, PRICE_CHANNEL_ORDER, TERMINAL_SCAN_STATUSES
from apps.core.timeutils import isoformat_utc
from apps.pipeline.services.normalize import region_from_url
from apps.scans.models import ScanRequest
from apps.scans.validators import validate_image_upload


def absolute_media_url(request, url: str | None) -> str | None:
    if not url:
        return None
    if url.startswith("https://") or url.startswith("http://"):
        absolute = url
    else:
        public_base = (getattr(settings, "PUBLIC_MEDIA_BASE_URL", "") or "").rstrip("/")
        if public_base:
            absolute = public_base + (url if url.startswith("/") else "/" + url)
        elif request is not None:
            absolute = request.build_absolute_uri(url)
        else:
            absolute = url
    if not settings.DEBUG and absolute.startswith("http://"):
        absolute = "https://" + absolute[len("http://") :]
    return absolute


def _blank_to_none(value):
    if value is None:
        return None
    if isinstance(value, str) and value.strip() == "":
        return None
    return value


def _source_payload(link) -> dict:
    return {"title": link.title or link.domain, "url": link.url, "domain": link.domain}


class ScanCreateSerializer(serializers.Serializer):
    image = serializers.ImageField(required=False, allow_null=True)
    query_text = serializers.CharField(
        required=False, allow_blank=True, max_length=300, trim_whitespace=True
    )

    def validate(self, attrs):
        image = attrs.get("image")
        text = (attrs.get("query_text") or "").strip()
        if not image and not text:
            raise serializers.ValidationError("Rasm yuklang yoki mahsulot nomini kiriting.")
        if text and (len(text) < 2 or len(text) > 300):
            raise serializers.ValidationError("Mahsulot nomi 2–300 belgi oralig‘ida bo‘lishi kerak.")
        if image:
            attrs["image_sha256"] = validate_image_upload(image)
        attrs["query_text"] = text
        return attrs


class ScanStatusSerializer(serializers.Serializer):
    def to_representation(self, scan: ScanRequest) -> dict:
        messages = {
            "pending": "Skan navbatda…",
            "identifying": "Mahsulot aniqlanmoqda…",
            "fetching_data": "Ma’lumotlar internetdan izlanmoqda…",
            "analyzing": "Tahlil qilinmoqda…",
            "completed": "Skan yakunlandi.",
            "partial": "Skan qisman yakunlandi.",
            "failed": scan.error_message or scan.identification_message or "Skan yakunlanmadi.",
        }
        return {
            "id": str(scan.id),
            "status": scan.status,
            "progress": scan.progress,
            "is_terminal": scan.status in TERMINAL_SCAN_STATUSES,
            "identification_status": scan.identification_status,
            "modules": {
                "ingredients": scan.ingredients_status,
                "reviews": scan.reviews_status,
                "pricing": scan.pricing_status,
            },
            "message": messages.get(scan.status, ""),
        }


def scan_history_item(scan: ScanRequest) -> dict:
    product_title = None
    if scan.product:
        product_title = f"{scan.product.brand} {scan.product.name} {scan.product.variant}".strip()
    return {
        "id": str(scan.id),
        "status": scan.status,
        "input_type": scan.input_type,
        "query_text": scan.query_text,
        "product_title": product_title,
        "created_at": isoformat_utc(scan.created_at),
    }


class ScanDetailSerializer(serializers.Serializer):
    def to_representation(self, scan: ScanRequest) -> dict:
        product = scan.product
        ident_sources = [
            _source_payload(link)
            for link in scan.source_links.all()
            if link.module == "identification"
        ]
        identification = {
            "status": scan.identification_status,
            "brand": product.brand if product else None,
            "name": product.name if product else None,
            "category": product.category if product else "unknown",
            "variant": _blank_to_none(product.variant) if product else None,
            "barcode": _blank_to_none(product.barcode) if product else None,
            "confidence": scan.identification_confidence,
            "product_id": str(product.id) if product else None,
            "candidates": scan.identification_candidates or [],
            "sources": ident_sources,
            "message": scan.identification_message or "",
        }
        if scan.identification_status != "identified":
            identification["brand"] = None
            identification["name"] = None
            identification["product_id"] = None
            if scan.identification_status == "ambiguous":
                cats = [c.get("category") for c in (scan.identification_candidates or []) if c.get("category")]
                identification["category"] = cats[0] if cats else "unknown"

        ingredients = _ingredients_payload(scan)
        reviews = _reviews_payload(scan)
        pricing = _pricing_payload(scan)
        error = None
        if scan.error_code:
            error = {"code": scan.error_code, "message": scan.error_message}

        image_url = None
        if scan.image:
            request = self.context.get("request") if self.context else None
            image_url = absolute_media_url(request, scan.image.url)

        return {
            "id": str(scan.id),
            "status": scan.status,
            "progress": scan.progress,
            "input_type": scan.input_type,
            "query_text": scan.query_text,
            "image_url": image_url,
            "cached": scan.cached,
            "created_at": isoformat_utc(scan.created_at),
            "updated_at": isoformat_utc(scan.updated_at),
            "finished_at": isoformat_utc(scan.finished_at),
            "identification": identification,
            "ingredients": ingredients,
            "reviews": reviews,
            "pricing": pricing,
            "error": error,
        }


def _ingredients_payload(scan: ScanRequest) -> dict:
    report = getattr(scan, "ingredient_report", None)
    sources = [
        _source_payload(link) for link in scan.source_links.all() if link.module == "ingredients"
    ]
    if report is None:
        return {
            "status": scan.ingredients_status,
            "summary": "",
            "full_inci_text": "",
            "items": [],
            "sources": sources,
            "message": "",
        }
    items = []
    for item in report.items.all():
        items.append(
            {
                "position": item.position,
                "inci_name": item.inci_name,
                "name_uz": _blank_to_none(item.name_uz),
                "function": _blank_to_none(item.function_uz),
                "benefits": _blank_to_none(item.benefits_uz),
                "possible_negative_effects": _blank_to_none(item.possible_negative_effects_uz),
                "source_urls": item.source_urls or [],
            }
        )
    return {
        "status": report.status,
        "summary": report.summary_uz or "",
        "full_inci_text": report.full_inci_text or "",
        "items": items,
        "sources": sources,
        "message": report.message or "",
    }


def _review_item_payload(item) -> dict:
    author = _blank_to_none(item.author)
    return {
        "text": item.text,
        "text_uz": item.text_uz or "",
        "language": item.language or "",
        "author": author,
        "author_display": author or "Muallif ko‘rsatilmagan",
        "rating": item.rating,
        "review_date": item.review_date or "",
        "source_url": item.source_url,
        "source_name": item.source_name,
        "source_region": item.source_region or region_from_url(item.source_url),
    }


def _reviews_payload(scan: ScanRequest) -> dict:
    report = getattr(scan, "review_report", None)
    sources = [
        _source_payload(link) for link in scan.source_links.all() if link.module == "reviews"
    ]
    if report is None:
        return {
            "status": scan.reviews_status,
            "summary": "",
            "positive": [],
            "negative": [],
            "positive_found_count": 0,
            "negative_found_count": 0,
            "sources": sources,
            "message": "",
        }
    positive = [_review_item_payload(i) for i in report.items.all() if i.sentiment == "positive"]
    negative = [_review_item_payload(i) for i in report.items.all() if i.sentiment == "negative"]
    return {
        "status": report.status,
        "summary": report.summary_uz or "",
        "positive": positive,
        "negative": negative,
        "positive_found_count": report.positive_found_count,
        "negative_found_count": report.negative_found_count,
        "sources": sources,
        "message": report.message or "",
    }


def _offer_payload(offer) -> dict | None:
    if offer.status != "found":
        return None
    return {
        "price": float(offer.price),
        "currency": "UZS",
        "original_price": float(offer.original_price) if offer.original_price is not None else None,
        "original_currency": offer.original_currency or "UZS",
        "seller_name": offer.seller_name,
        "product_title": offer.product_title or "",
        "matched_variant": offer.matched_variant or "",
        "url": offer.url,
        "in_stock": offer.in_stock,
        "checked_at": isoformat_utc(offer.checked_at),
    }


def _pricing_payload(scan: ScanRequest) -> dict:
    offers = {o.channel: o for o in scan.price_offers.all()}
    channels = []
    best = None
    found_count = 0
    for channel in PRICE_CHANNEL_ORDER:
        offer = offers.get(channel)
        if offer is None:
            status = "not_found"
            if scan.pricing_status in {"pending", "running"}:
                message = ""
            elif scan.pricing_status == "skipped":
                message = "Mahsulot aniqlanmagani uchun qidirilmadi."
            else:
                message = (
                    f"Topilmadi: bu mahsulot bo‘yicha {CHANNEL_LABELS[channel]}da "
                    "tasdiqlangan xarid taklifi topilmadi."
                )
            channels.append(
                {
                    "channel": channel,
                    "channel_label": CHANNEL_LABELS[channel],
                    "status": status,
                    "offer": None,
                    "message": message,
                }
            )
            continue
        payload_offer = _offer_payload(offer)
        if offer.status == "found":
            found_count += 1
            if offer.is_best_overall and payload_offer:
                best = {
                    "channel": offer.channel,
                    "price": payload_offer["price"],
                    "currency": "UZS",
                    "seller_name": offer.seller_name,
                    "url": offer.url,
                }
        channels.append(
            {
                "channel": channel,
                "channel_label": CHANNEL_LABELS[channel],
                "status": offer.status,
                "offer": payload_offer,
                "message": offer.message or "",
            }
        )
    if best is None:
        found_offers = [c for c in channels if c["status"] == "found" and c["offer"]]
        if found_offers:
            cheapest = min(found_offers, key=lambda c: c["offer"]["price"])
            best = {
                "channel": cheapest["channel"],
                "price": cheapest["offer"]["price"],
                "currency": "UZS",
                "seller_name": cheapest["offer"]["seller_name"],
                "url": cheapest["offer"]["url"],
            }
    message = ""
    report_status = scan.pricing_status
    if report_status == "partial":
        message = f"4 ta kanaldan {found_count} tasida tasdiqlangan taklif topildi."
    elif report_status == "not_found":
        message = "4 ta kanalning hech birida tasdiqlangan xarid taklifi topilmadi."
    elif report_status == "failed":
        message = "Narx manbalarini tekshirib bo‘lmadi."
    elif report_status == "skipped":
        message = "Mahsulot aniqlanmagani uchun qidirilmadi."
    return {
        "status": report_status,
        "currency": "UZS",
        "channels": channels,
        "best_overall": best,
        "message": message,
        "international_offers": [
            {
                "region": item.region,
                "marketplace": item.marketplace,
                "seller_name": item.seller_name,
                "price": float(item.price),
                "currency": item.currency,
                "price_uzs": float(item.price_uzs) if item.price_uzs is not None else None,
                "url": item.url,
            }
            for item in scan.international_offers.all()
        ],
    }
