import uuid

from django.db import models

from apps.catalog.models import Product
from apps.core.enums import (
    ChannelStatus,
    IdentificationStatus,
    InputType,
    ModuleStatus,
    PriceChannel,
    ScanStatus,
    Sentiment,
)


class ScanRequest(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    input_type = models.CharField(max_length=10, choices=InputType.choices)
    query_text = models.CharField(max_length=300, blank=True, default="")
    image = models.ImageField(upload_to="scans/%Y/%m/%d/", blank=True, null=True)
    image_sha256 = models.CharField(max_length=64, blank=True, default="", db_index=True)
    image_phash = models.CharField(max_length=32, blank=True, default="", db_index=True)
    status = models.CharField(
        max_length=20, choices=ScanStatus.choices, default=ScanStatus.PENDING, db_index=True
    )
    progress = models.PositiveSmallIntegerField(default=0)
    product = models.ForeignKey(
        Product, null=True, blank=True, on_delete=models.SET_NULL, related_name="scans"
    )

    identification_status = models.CharField(
        max_length=20,
        choices=IdentificationStatus.choices,
        default=IdentificationStatus.PENDING,
    )
    identification_confidence = models.FloatField(null=True, blank=True)
    identification_candidates = models.JSONField(default=list, blank=True)
    identification_message = models.CharField(max_length=500, blank=True, default="")
    ocr_text = models.TextField(blank=True, default="")

    ingredients_status = models.CharField(
        max_length=20, choices=ModuleStatus.choices, default=ModuleStatus.PENDING
    )
    reviews_status = models.CharField(
        max_length=20, choices=ModuleStatus.choices, default=ModuleStatus.PENDING
    )
    pricing_status = models.CharField(
        max_length=20, choices=ModuleStatus.choices, default=ModuleStatus.PENDING
    )

    cached = models.BooleanField(default=False)
    error_code = models.CharField(max_length=50, blank=True, default="")
    error_message = models.CharField(max_length=500, blank=True, default="")
    client_ip = models.GenericIPAddressField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)
    updated_at = models.DateTimeField(auto_now=True)
    finished_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [models.Index(fields=["status", "created_at"])]


class IngredientReport(models.Model):
    scan = models.OneToOneField(
        ScanRequest, on_delete=models.CASCADE, related_name="ingredient_report"
    )
    status = models.CharField(max_length=20, choices=ModuleStatus.choices)
    summary_uz = models.TextField(blank=True, default="")
    full_inci_text = models.TextField(blank=True, default="")
    message = models.CharField(max_length=500, blank=True, default="")


class IngredientItem(models.Model):
    report = models.ForeignKey(IngredientReport, on_delete=models.CASCADE, related_name="items")
    position = models.PositiveSmallIntegerField()
    inci_name = models.CharField(max_length=300)
    name_uz = models.CharField(max_length=300, blank=True, default="")
    function_uz = models.TextField(blank=True, default="")
    benefits_uz = models.TextField(blank=True, default="")
    possible_negative_effects_uz = models.TextField(blank=True, default="")
    source_urls = models.JSONField(default=list)

    class Meta:
        ordering = ["position"]
        constraints = [
            models.UniqueConstraint(
                fields=["report", "position"], name="uniq_ingredient_position"
            )
        ]


class ReviewReport(models.Model):
    scan = models.OneToOneField(
        ScanRequest, on_delete=models.CASCADE, related_name="review_report"
    )
    status = models.CharField(max_length=20, choices=ModuleStatus.choices)
    summary_uz = models.TextField(blank=True, default="")
    positive_found_count = models.PositiveSmallIntegerField(default=0)
    negative_found_count = models.PositiveSmallIntegerField(default=0)
    message = models.CharField(max_length=500, blank=True, default="")


class ReviewItem(models.Model):
    report = models.ForeignKey(ReviewReport, on_delete=models.CASCADE, related_name="items")
    sentiment = models.CharField(max_length=10, choices=Sentiment.choices)
    position = models.PositiveSmallIntegerField()
    text = models.TextField()
    text_uz = models.TextField(blank=True, default="")
    language = models.CharField(max_length=10, blank=True, default="")
    author = models.CharField(max_length=200, blank=True, default="")
    rating = models.FloatField(null=True, blank=True)
    review_date = models.CharField(max_length=40, blank=True, default="")
    source_url = models.URLField(max_length=1000)
    source_name = models.CharField(max_length=200)
    source_region = models.CharField(max_length=10, blank=True, default="")
    quote_verified = models.BooleanField(default=False)

    class Meta:
        ordering = ["sentiment", "position"]
        constraints = [
            models.UniqueConstraint(
                fields=["report", "sentiment", "position"], name="uniq_review_position"
            ),
            models.CheckConstraint(
                condition=models.Q(position__gte=1, position__lte=3),
                name="review_position_1_3",
            ),
        ]


class PriceOffer(models.Model):
    scan = models.ForeignKey(ScanRequest, on_delete=models.CASCADE, related_name="price_offers")
    channel = models.CharField(max_length=20, choices=PriceChannel.choices)
    status = models.CharField(max_length=20, choices=ChannelStatus.choices)
    price = models.DecimalField(max_digits=14, decimal_places=2, null=True, blank=True)
    currency = models.CharField(max_length=3, default="UZS")
    original_price = models.DecimalField(max_digits=14, decimal_places=2, null=True, blank=True)
    original_currency = models.CharField(max_length=3, blank=True, default="")
    seller_name = models.CharField(max_length=300, blank=True, default="")
    product_title = models.CharField(max_length=500, blank=True, default="")
    matched_variant = models.CharField(max_length=200, blank=True, default="")
    url = models.URLField(max_length=1000, blank=True, default="")
    in_stock = models.BooleanField(null=True, blank=True)
    is_best_overall = models.BooleanField(default=False)
    message = models.CharField(max_length=500, blank=True, default="")
    checked_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["scan", "channel"], name="uniq_offer_per_channel"),
            models.CheckConstraint(
                condition=~models.Q(status="found")
                | (
                    models.Q(price__isnull=False)
                    & ~models.Q(seller_name="")
                    & ~models.Q(url="")
                ),
                name="found_offer_requires_price_seller_url",
            ),
        ]


class InternationalOffer(models.Model):
    scan = models.ForeignKey(ScanRequest, on_delete=models.CASCADE, related_name="international_offers")
    region = models.CharField(max_length=2)
    marketplace = models.CharField(max_length=200)
    seller_name = models.CharField(max_length=300)
    price = models.DecimalField(max_digits=14, decimal_places=2)
    currency = models.CharField(max_length=3)
    price_uzs = models.DecimalField(max_digits=14, decimal_places=2, null=True, blank=True)
    url = models.URLField(max_length=1000)
    product_title = models.CharField(max_length=500, blank=True, default="")
    checked_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["region", "price"]


class SourceLink(models.Model):
    class Module(models.TextChoices):
        IDENTIFICATION = "identification", "Aniqlash"
        INGREDIENTS = "ingredients", "Tarkib"
        REVIEWS = "reviews", "Sharhlar"
        PRICING = "pricing", "Narxlar"

    scan = models.ForeignKey(ScanRequest, on_delete=models.CASCADE, related_name="source_links")
    module = models.CharField(max_length=20, choices=Module.choices)
    url = models.URLField(max_length=1000)
    title = models.CharField(max_length=500, blank=True, default="")
    domain = models.CharField(max_length=200, blank=True, default="")
    fetched_at = models.DateTimeField(auto_now_add=True)
    http_status = models.PositiveSmallIntegerField(null=True, blank=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["scan", "module", "url"], name="uniq_source_per_module"
            )
        ]


class PipelineStepLog(models.Model):
    scan = models.ForeignKey(ScanRequest, on_delete=models.CASCADE, related_name="step_logs")
    step = models.CharField(max_length=60)
    status = models.CharField(max_length=20)
    duration_ms = models.PositiveIntegerField(default=0)
    detail = models.JSONField(default=dict, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["created_at"]
