from apps.catalog.models import Product
from apps.core.enums import PRICE_CHANNEL_ORDER
from apps.scans.models import (
    IngredientItem,
    IngredientReport,
    PriceOffer,
    ReviewItem,
    ReviewReport,
    ScanRequest,
    SourceLink,
)


def make_product(**kwargs):
    data = {
        "product_key": "cerave|hydrating-cleanser|236ml",
        "brand": "CeraVe",
        "name": "Hydrating Cleanser",
        "category": "skincare",
        "variant": "236 ml",
    }
    data.update(kwargs)
    return Product.objects.create(**data)


def make_terminal_scan(status="partial", ident_status="identified"):
    product = make_product()
    scan = ScanRequest.objects.create(
        input_type="text",
        query_text="CeraVe Hydrating Cleanser 236 ml",
        status=status,
        progress=100,
        product=product if ident_status == "identified" else None,
        identification_status=ident_status,
        identification_confidence=0.9,
        ingredients_status="found" if ident_status == "identified" else "skipped",
        reviews_status="partial" if ident_status == "identified" else "skipped",
        pricing_status="partial" if ident_status == "identified" else "skipped",
    )
    if ident_status == "identified":
        report = IngredientReport.objects.create(
            scan=scan, status="found", summary_uz="Tarkib manbadan olindi.", full_inci_text="Aqua, Glycerin"
        )
        IngredientItem.objects.create(
            report=report,
            position=1,
            inci_name="Glycerin",
            function_uz="Namlikni ushlab turadi.",
            source_urls=["https://incidecoder.com/products/cerave-hydrating-cleanser"],
        )
        SourceLink.objects.create(
            scan=scan,
            module="ingredients",
            url="https://incidecoder.com/products/cerave-hydrating-cleanser",
            title="INCIDecoder",
            domain="incidecoder.com",
        )
        reviews = ReviewReport.objects.create(
            scan=scan,
            status="partial",
            summary_uz="Faqat bitta ijobiy sharh topildi.",
            positive_found_count=1,
            negative_found_count=0,
            message="Ijobiy sharhlardan faqat 1 tasi topildi. Salbiy sharhlar topilmadi.",
        )
        ReviewItem.objects.create(
            report=reviews,
            sentiment="positive",
            position=1,
            text="This cleanser is gentle and does not dry my skin.",
            author="buyer1",
            source_url="https://www.reddit.com/r/SkincareAddiction/comments/example",
            source_name="reddit.com",
            quote_verified=True,
        )
        SourceLink.objects.create(
            scan=scan,
            module="reviews",
            url="https://www.reddit.com/r/SkincareAddiction/comments/example",
            title="Reddit",
            domain="reddit.com",
        )
        for channel in PRICE_CHANNEL_ORDER:
            if channel == "uzum_market":
                PriceOffer.objects.create(
                    scan=scan,
                    channel=channel,
                    status="found",
                    price=139000,
                    original_price=139000,
                    original_currency="UZS",
                    seller_name="Uzum seller",
                    product_title="CeraVe Hydrating Cleanser 236 ml",
                    matched_variant="236 ml",
                    url="https://uzum.uz/uz/product/cerave-hydrating-cleanser",
                    in_stock=True,
                    is_best_overall=True,
                )
            else:
                PriceOffer.objects.create(
                    scan=scan,
                    channel=channel,
                    status="not_found",
                    message=f"Topilmadi: bu mahsulot bo‘yicha {channel}da tasdiqlangan xarid taklifi topilmadi.",
                )
        SourceLink.objects.create(
            scan=scan,
            module="identification",
            url="https://www.cerave.com/hydrating-cleanser",
            title="CeraVe",
            domain="cerave.com",
        )
    else:
        IngredientReport.objects.create(scan=scan, status="skipped", message="Mahsulot aniqlanmagani uchun tahlil qilinmadi.")
        ReviewReport.objects.create(scan=scan, status="skipped", message="Mahsulot aniqlanmagani uchun tahlil qilinmadi.")
        for channel in PRICE_CHANNEL_ORDER:
            PriceOffer.objects.create(
                scan=scan,
                channel=channel,
                status="not_found",
                message="Mahsulot aniqlanmagani uchun qidirilmadi.",
            )
        if ident_status == "ambiguous":
            scan.identification_candidates = [
                {"brand": "Garnier", "name": "Micellar Water", "variant": "", "category": "skincare"},
                {"brand": "Garnier", "name": "Skin Naturals", "variant": "", "category": "skincare"},
            ]
            scan.identification_message = "Bir nechta mos mahsulot topildi. Iltimos, birini tanlang."
            scan.save()
        if ident_status == "not_identified":
            scan.status = "failed"
            scan.error_code = "product_not_identified"
            scan.error_message = "Rasmdan mahsulotni aniqlab bo‘lmadi. Mahsulot nomini kiriting yoki aniqroq rasm yuklang."
            scan.identification_message = scan.error_message
            scan.save()
    return scan
