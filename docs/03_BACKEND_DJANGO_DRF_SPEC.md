# 03 — Backend spetsifikatsiyasi: Django 5.x + Django REST Framework

## 1. Loyiha tuzilmasi

```
remagnit/
├── AGENTS.md
├── manage.py
├── requirements.txt
├── .env.example
├── Dockerfile
├── docker-compose.yml
├── package.json                  # Tailwind CLI build skriptlari
├── tailwind.config.js
├── schemas/scan_response.schema.json
├── config/
│   ├── __init__.py               # Celery app import
│   ├── settings.py
│   ├── urls.py
│   ├── celery.py
│   ├── wsgi.py
│   └── asgi.py
├── apps/
│   ├── core/                     # umumiy: xato handler, health, vaqt, enumlar
│   ├── scans/                    # ScanRequest, API view’lar, serializer’lar, tasks
│   ├── catalog/                  # Product va natija modellari
│   ├── pipeline/                 # servis qatlami (biznes mantiq)
│   │   └── services/
│   │       ├── orchestrator.py
│   │       ├── identification.py
│   │       ├── ingredients.py
│   │       ├── reviews.py
│   │       ├── pricing.py
│   │       ├── verification.py
│   │       ├── search_providers.py
│   │       ├── fetcher.py
│   │       ├── llm_client.py
│   │       ├── normalize.py
│   │       └── prompts/          # 06-hujjatdagi prompt’lar .txt yoki .py ko‘rinishida
│   └── web/                      # faqat HTML qobiq sahifalari
├── templates/web/
│   ├── base.html
│   ├── index.html
│   └── scan_detail.html
├── static/
│   ├── css/input.css             # @tailwind direktivalari
│   ├── css/app.css               # Tailwind CLI build natijasi
│   └── js/
│       ├── api.js                # /api/v1/ uchun fetch wrapper
│       ├── index.js
│       └── scan_detail.js
├── media/                        # yuklangan rasmlar
└── tests/
```

### Ilovalar vazifasi
| Ilova | Vazifa |
|-------|--------|
| `core` | `/api/v1/health/`, yagona xato formati (`exception_handler`), umumiy enum’lar, vaqt yordamchilari |
| `scans` | Skan yaratish, holat, natija, retry, tarix; Celery task |
| `catalog` | `Product` va natija modellari; `GET /api/v1/products/{id}/` |
| `pipeline` | Modellarsiz servis qatlami (yoki faqat log uchun `PipelineStepLog` shu yerda — quyida `scans`da) |
| `web` | `/` va `/scans/<uuid>/` uchun bo‘sh HTML qobiq; **hech qanday natija ma’lumotini render qilmaydi** |

**Frontend qoidasi (qat’iy):** web frontend Django DRF REST API’ga ulanadi — brauzerdagi barcha ma’lumot `fetch`/Axios orqali `/api/v1/` endpoint’laridan olinadi. `web` view’lari kontekstga faqat `scan_id` (URL parametri) uzatishi mumkin. Barcha uslub **Tailwind CSS** utility klasslarida yoziladi; boshqa CSS framework ishlatilmaydi (batafsil: `docs/07_FRONTEND_MVP_SPEC.md`). CORS sozlamalari 9-bo‘limda.

## 2. Enum’lar (`apps/core/enums.py`)

```python
from django.db import models

class ScanStatus(models.TextChoices):
    PENDING = "pending", "Kutilmoqda"
    IDENTIFYING = "identifying", "Mahsulot aniqlanmoqda"
    FETCHING_DATA = "fetching_data", "Ma’lumotlar izlanmoqda"
    ANALYZING = "analyzing", "Tahlil qilinmoqda"
    COMPLETED = "completed", "Yakunlandi"
    PARTIAL = "partial", "Qisman yakunlandi"
    FAILED = "failed", "Xatolik"

TERMINAL_SCAN_STATUSES = {ScanStatus.COMPLETED, ScanStatus.PARTIAL, ScanStatus.FAILED}

class ModuleStatus(models.TextChoices):
    PENDING = "pending", "Kutilmoqda"
    RUNNING = "running", "Bajarilmoqda"
    FOUND = "found", "Topildi"
    PARTIAL = "partial", "Qisman topildi"
    NOT_FOUND = "not_found", "Topilmadi"
    FAILED = "failed", "Tekshirib bo‘lmadi"
    SKIPPED = "skipped", "O‘tkazib yuborildi"

class IdentificationStatus(models.TextChoices):
    PENDING = "pending", "Kutilmoqda"
    IDENTIFIED = "identified", "Aniqlandi"
    AMBIGUOUS = "ambiguous", "Noaniq"
    NOT_IDENTIFIED = "not_identified", "Aniqlanmadi"
    OUT_OF_SCOPE = "out_of_scope", "Doira tashqarisida"
    FAILED = "failed", "Xatolik"

class InputType(models.TextChoices):
    IMAGE = "image", "Rasm"
    TEXT = "text", "Matn"

class ProductCategory(models.TextChoices):
    SKINCARE = "skincare", "Skincare"
    MAKEUP = "makeup", "Makeup"
    OTHER = "other", "Boshqa"
    UNKNOWN = "unknown", "Noma’lum"

class PriceChannel(models.TextChoices):
    TELEGRAM = "telegram", "Telegram"
    INSTAGRAM = "instagram", "Instagram"
    UZUM_MARKET = "uzum_market", "Uzum Market"
    INDEPENDENT_STORE = "independent_store", "Mustaqil internet-do‘kon"

PRICE_CHANNEL_ORDER = ["telegram", "instagram", "uzum_market", "independent_store"]

class ChannelStatus(models.TextChoices):
    FOUND = "found", "Topildi"
    NOT_FOUND = "not_found", "Topilmadi"
    FAILED = "failed", "Tekshirib bo‘lmadi"

class Sentiment(models.TextChoices):
    POSITIVE = "positive", "Ijobiy"
    NEGATIVE = "negative", "Salbiy"
```

## 3. Ma’lumotlar bazasi modellari

### 3.1. `apps/catalog/models.py`

```python
import uuid
from django.db import models
from apps.core.enums import ProductCategory

class Product(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    product_key = models.CharField(max_length=400, unique=True, db_index=True)
    brand = models.CharField(max_length=200)
    name = models.CharField(max_length=300)
    category = models.CharField(max_length=20, choices=ProductCategory.choices,
                                default=ProductCategory.UNKNOWN)
    variant = models.CharField(max_length=200, blank=True, default="")   # hajm/ottenka
    barcode = models.CharField(max_length=32, blank=True, default="", db_index=True)
    image_url = models.URLField(max_length=1000, blank=True, default="")  # manbadan olingan rasm
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return f"{self.brand} {self.name} {self.variant}".strip()
```

### 3.2. `apps/scans/models.py`

```python
import uuid
from django.db import models
from apps.core.enums import (ScanStatus, ModuleStatus, IdentificationStatus,
                             InputType, PriceChannel, ChannelStatus, Sentiment)
from apps.catalog.models import Product

class ScanRequest(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    input_type = models.CharField(max_length=10, choices=InputType.choices)
    query_text = models.CharField(max_length=300, blank=True, default="")
    image = models.ImageField(upload_to="scans/%Y/%m/%d/", blank=True, null=True)
    image_sha256 = models.CharField(max_length=64, blank=True, default="", db_index=True)
    image_phash = models.CharField(max_length=32, blank=True, default="", db_index=True)
    status = models.CharField(max_length=20, choices=ScanStatus.choices,
                              default=ScanStatus.PENDING, db_index=True)
    progress = models.PositiveSmallIntegerField(default=0)          # 0..100
    product = models.ForeignKey(Product, null=True, blank=True,
                                on_delete=models.SET_NULL, related_name="scans")

    identification_status = models.CharField(max_length=20, choices=IdentificationStatus.choices,
                                             default=IdentificationStatus.PENDING)
    identification_confidence = models.FloatField(null=True, blank=True)
    identification_candidates = models.JSONField(default=list, blank=True)  # [{"brand","name","variant","category"}]
    identification_message = models.CharField(max_length=500, blank=True, default="")
    ocr_text = models.TextField(blank=True, default="")

    ingredients_status = models.CharField(max_length=20, choices=ModuleStatus.choices, default=ModuleStatus.PENDING)
    reviews_status = models.CharField(max_length=20, choices=ModuleStatus.choices, default=ModuleStatus.PENDING)
    pricing_status = models.CharField(max_length=20, choices=ModuleStatus.choices, default=ModuleStatus.PENDING)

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
    scan = models.OneToOneField(ScanRequest, on_delete=models.CASCADE, related_name="ingredient_report")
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
    source_urls = models.JSONField(default=list)       # ingredient tafsiloti olingan URL’lar

    class Meta:
        ordering = ["position"]
        constraints = [models.UniqueConstraint(fields=["report", "position"], name="uniq_ingredient_position")]


class ReviewReport(models.Model):
    scan = models.OneToOneField(ScanRequest, on_delete=models.CASCADE, related_name="review_report")
    status = models.CharField(max_length=20, choices=ModuleStatus.choices)
    summary_uz = models.TextField(blank=True, default="")
    positive_found_count = models.PositiveSmallIntegerField(default=0)
    negative_found_count = models.PositiveSmallIntegerField(default=0)
    message = models.CharField(max_length=500, blank=True, default="")


class ReviewItem(models.Model):
    report = models.ForeignKey(ReviewReport, on_delete=models.CASCADE, related_name="items")
    sentiment = models.CharField(max_length=10, choices=Sentiment.choices)
    position = models.PositiveSmallIntegerField()
    text = models.TextField()                                  # manbadagi asl matn
    text_uz = models.TextField(blank=True, default="")          # ixtiyoriy tarjima
    language = models.CharField(max_length=10, blank=True, default="")
    author = models.CharField(max_length=200, blank=True, default="")  # bo‘sh = ko‘rsatilmagan
    rating = models.FloatField(null=True, blank=True)
    review_date = models.CharField(max_length=40, blank=True, default="")
    source_url = models.URLField(max_length=1000)
    source_name = models.CharField(max_length=200)
    quote_verified = models.BooleanField(default=False)

    class Meta:
        ordering = ["sentiment", "position"]
        constraints = [
            models.UniqueConstraint(fields=["report", "sentiment", "position"], name="uniq_review_position"),
            models.CheckConstraint(check=models.Q(position__gte=1, position__lte=3), name="review_position_1_3"),
        ]


class PriceOffer(models.Model):
    scan = models.ForeignKey(ScanRequest, on_delete=models.CASCADE, related_name="price_offers")
    channel = models.CharField(max_length=20, choices=PriceChannel.choices)
    status = models.CharField(max_length=20, choices=ChannelStatus.choices)
    price = models.DecimalField(max_digits=14, decimal_places=2, null=True, blank=True)  # UZS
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
                check=~models.Q(status="found") | (
                    models.Q(price__isnull=False) & ~models.Q(seller_name="") & ~models.Q(url="")
                ),
                name="found_offer_requires_price_seller_url",
            ),
        ]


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
        constraints = [models.UniqueConstraint(fields=["scan", "module", "url"], name="uniq_source_per_module")]


class PipelineStepLog(models.Model):
    scan = models.ForeignKey(ScanRequest, on_delete=models.CASCADE, related_name="step_logs")
    step = models.CharField(max_length=60)       # masalan: identify, ingredients.search, verify.reviews
    status = models.CharField(max_length=20)     # ok | warning | error | skipped
    duration_ms = models.PositiveIntegerField(default=0)
    detail = models.JSONField(default=dict, blank=True)  # rad etilgan elementlar sabablari ham shu yerda
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["created_at"]
```

**Muhim:** `PriceOffer` har bir skan uchun **aynan 4 ta** qatorga ega bo‘ladi — har bir kanal uchun bittadan, hatto `not_found` bo‘lsa ham. Shu tariqa frontend doim 4 ta kartani chizadi.

## 4. Sozlamalar (`config/settings.py`, muhim qismlar)

```python
INSTALLED_APPS = [
    "django.contrib.admin", "django.contrib.auth", "django.contrib.contenttypes",
    "django.contrib.sessions", "django.contrib.messages", "django.contrib.staticfiles",
    "corsheaders",
    "rest_framework",
    "drf_spectacular",
    "apps.core", "apps.scans", "apps.catalog", "apps.pipeline", "apps.web",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "whitenoise.middleware.WhiteNoiseMiddleware",
    "corsheaders.middleware.CorsMiddleware",          # CommonMiddleware’dan OLDIN
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

REST_FRAMEWORK = {
    "DEFAULT_SCHEMA_CLASS": "drf_spectacular.openapi.AutoSchema",
    "DEFAULT_AUTHENTICATION_CLASSES": [],
    "DEFAULT_PERMISSION_CLASSES": ["rest_framework.permissions.AllowAny"],
    "DEFAULT_PARSER_CLASSES": [
        "rest_framework.parsers.MultiPartParser",
        "rest_framework.parsers.FormParser",
        "rest_framework.parsers.JSONParser",
    ],
    "DEFAULT_THROTTLE_CLASSES": [],
    "DEFAULT_THROTTLE_RATES": {"scan_create": "10/min", "scan_read": "120/min"},
    "EXCEPTION_HANDLER": "apps.core.exceptions.api_exception_handler",
}

SPECTACULAR_SETTINGS = {"TITLE": "ReMagnit API", "VERSION": "1.0.0"}

MAX_UPLOAD_MB = env.int("MAX_UPLOAD_MB", 8)
ALLOWED_IMAGE_TYPES = {"image/jpeg", "image/png", "image/webp"}
DATA_UPLOAD_MAX_MEMORY_SIZE = (MAX_UPLOAD_MB + 1) * 1024 * 1024
FILE_UPLOAD_MAX_MEMORY_SIZE = DATA_UPLOAD_MAX_MEMORY_SIZE
```

API anonim va cookie’siz ishlaydi (sessiya autentifikatsiyasi yo‘q), shuning uchun `fetch` so‘rovlariga CSRF token kerak emas. Agar keyinchalik sessiya qo‘shilsa, CSRF qayta ko‘rib chiqiladi.

## 5. URL’lar

```python
# config/urls.py
from django.contrib import admin
from django.urls import path, include
from django.conf import settings
from django.conf.urls.static import static
from drf_spectacular.views import SpectacularAPIView, SpectacularSwaggerView

urlpatterns = [
    path("admin/", admin.site.urls),
    path("api/v1/", include("apps.core.urls")),
    path("api/v1/", include("apps.scans.urls")),
    path("api/v1/", include("apps.catalog.urls")),
    path("api/schema/", SpectacularAPIView.as_view(), name="schema"),
    path("api/docs/", SpectacularSwaggerView.as_view(url_name="schema"), name="swagger"),
    path("", include("apps.web.urls")),
] + static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)

# apps/scans/urls.py
from django.urls import path
from .views import ScanListCreateView, ScanDetailView, ScanStatusView, ScanRetryView

urlpatterns = [
    path("scans/", ScanListCreateView.as_view(), name="scan-list-create"),
    path("scans/<uuid:pk>/", ScanDetailView.as_view(), name="scan-detail"),
    path("scans/<uuid:pk>/status/", ScanStatusView.as_view(), name="scan-status"),
    path("scans/<uuid:pk>/retry/", ScanRetryView.as_view(), name="scan-retry"),
]

# apps/catalog/urls.py
urlpatterns = [path("products/<uuid:pk>/", ProductDetailView.as_view(), name="product-detail")]

# apps/core/urls.py
urlpatterns = [path("health/", HealthView.as_view(), name="health")]

# apps/web/urls.py  — faqat HTML qobiq
urlpatterns = [
    path("", IndexShellView.as_view(), name="web-index"),
    path("scans/<uuid:pk>/", ScanDetailShellView.as_view(), name="web-scan-detail"),
]
```

## 6. Fayl yuklash validatsiyasi

```python
# apps/scans/validators.py
import hashlib
from io import BytesIO
from PIL import Image, UnidentifiedImageError
from rest_framework import serializers
from django.conf import settings

def validate_image_upload(f):
    if f.size > settings.MAX_UPLOAD_MB * 1024 * 1024:
        raise serializers.ValidationError(f"Rasm hajmi {settings.MAX_UPLOAD_MB} MB dan oshmasligi kerak.")
    data = f.read()
    f.seek(0)
    try:
        img = Image.open(BytesIO(data))
        img.verify()
        fmt = (img.format or "").upper()
    except (UnidentifiedImageError, OSError):
        raise serializers.ValidationError("Fayl haqiqiy rasm emas.")
    if fmt not in {"JPEG", "PNG", "WEBP"}:
        raise serializers.ValidationError("Faqat JPEG, PNG yoki WEBP rasm qabul qilinadi.")
    if getattr(f, "content_type", None) not in settings.ALLOWED_IMAGE_TYPES:
        raise serializers.ValidationError("Fayl turi qo‘llab-quvvatlanmaydi.")
    return hashlib.sha256(data).hexdigest()
```

Qo‘shimcha qoidalar:
- Rasm o‘lchami kamida 200×200 px bo‘lishi kerak; undan kichigi `400`.
- Katta rasmlar pipeline’da uzun tomoni 1600 px gacha kichraytiriladi (Vision narxi va tezligi uchun).
- EXIF ma’lumotlari saqlanmaydi.

## 7. Serializer’lar

```python
# apps/scans/serializers.py
from rest_framework import serializers
from .models import ScanRequest
from .validators import validate_image_upload

class ScanCreateSerializer(serializers.Serializer):
    image = serializers.ImageField(required=False, allow_null=True)
    query_text = serializers.CharField(required=False, allow_blank=True, max_length=300, trim_whitespace=True)

    def validate(self, attrs):
        image = attrs.get("image")
        text = (attrs.get("query_text") or "").strip()
        if not image and not text:
            raise serializers.ValidationError("Rasm yuklang yoki mahsulot nomini kiriting.")
        if image:
            attrs["image_sha256"] = validate_image_upload(image)
        attrs["query_text"] = text
        return attrs
```

Agar rasm ham, matn ham yuborilsa, `input_type = "image"` bo‘ladi, matn esa aniqlashga yordamchi izoh sifatida ishlatiladi.

Javob serializer’lari (`ScanDetailSerializer`, `ScanStatusSerializer`) `docs/04_API_CONTRACT_OPENAPI.md`dagi JSON tuzilmasini **aynan** qaytaradi. `ScanDetailSerializer.to_representation()` quyidagi kalitlarni qaytaradi:

`id, status, progress, input_type, query_text, image_url, cached, created_at, updated_at, finished_at, identification, ingredients, reviews, pricing, error`

`author_display` serializer’da hisoblanadi: `author` bo‘sh bo‘lsa `"Muallif ko‘rsatilmagan"`, aks holda `author`.

## 8. View’lar

```python
# apps/scans/views.py (asosiy mantiq)
from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework import status
from rest_framework.throttling import AnonRateThrottle
from .models import ScanRequest
from .serializers import ScanCreateSerializer, ScanDetailSerializer, ScanStatusSerializer
from .tasks import dispatch_scan

class ScanCreateThrottle(AnonRateThrottle):
    scope = "scan_create"

class ScanReadThrottle(AnonRateThrottle):
    scope = "scan_read"

class ScanListCreateView(APIView):
    def get_throttles(self):
        return [ScanCreateThrottle()] if self.request.method == "POST" else [ScanReadThrottle()]

    def post(self, request):
        s = ScanCreateSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        image = s.validated_data.get("image")
        scan = ScanRequest.objects.create(
            input_type="image" if image else "text",
            image=image,
            image_sha256=s.validated_data.get("image_sha256", ""),
            query_text=s.validated_data.get("query_text", ""),
        )
        dispatch_scan(str(scan.id))
        return Response({
            "id": str(scan.id),
            "status": scan.status,
            "status_url": f"/api/v1/scans/{scan.id}/status/",
            "result_url": f"/api/v1/scans/{scan.id}/",
        }, status=status.HTTP_202_ACCEPTED)

    def get(self, request):
        # oxirgi skanlar tarixi (oddiy ro‘yxat, sahifalashsiz, maksimum 20 ta)
        qs = ScanRequest.objects.select_related("product").order_by("-created_at")[:20]
        return Response({"results": [scan_history_item(x) for x in qs]})
```

| View | Metod | Xatti-harakat |
|------|-------|---------------|
| `ScanListCreateView` | POST | Yaratadi, `202` |
| `ScanListCreateView` | GET | Oxirgi 20 ta skan qisqa ro‘yxati |
| `ScanDetailView` | GET | To‘liq natija; jarayon davom etayotgan bo‘lsa ham `200`, modullar joriy holati bilan |
| `ScanStatusView` | GET | Yengil holat javobi (polling uchun) |
| `ScanRetryView` | POST | Faqat `failed` yoki `partial` skan uchun; holatni `pending`ga qaytaradi, eski natijalarni o‘chiradi, qayta navbatga qo‘yadi; aks holda `409` |
| `ProductDetailView` | GET | Mahsulot va u bo‘yicha oxirgi yakunlangan skan natijasi |
| `HealthView` | GET | `200` yoki DB ishlamasa `503` |

## 9. CORS (`django-cors-headers`)

Frontend va API bir origin’da bo‘lsa (standart holat: Django ham sahifani, ham `/api/v1/`ni beradi), CORS so‘rovlari umuman yuzaga kelmaydi. Shunga qaramay, frontend alohida domenda yoki portda (masalan, statik hosting yoki lokal `localhost:5173`) ishlatilishi mumkinligi uchun CORS sozlanadi:

```python
# config/settings.py
CORS_ALLOWED_ORIGINS = env.list("CORS_ALLOWED_ORIGINS", default=[])   # masalan: https://remagnit.uz,http://localhost:5173
CORS_ALLOW_ALL_ORIGINS = False
CORS_ALLOW_CREDENTIALS = False
CORS_URLS_REGEX = r"^/api/.*$"
CORS_ALLOW_METHODS = ["GET", "POST", "OPTIONS"]
CORS_ALLOW_HEADERS = ["accept", "content-type", "origin", "x-requested-with"]

CSRF_TRUSTED_ORIGINS = env.list("CSRF_TRUSTED_ORIGINS", default=[])
```

`CORS_ALLOWED_ORIGINS` bo‘sh bo‘lsa, faqat same-origin so‘rovlar ishlaydi. `CORS_ALLOW_ALL_ORIGINS=True` production’da ishlatilmaydi.

Frontend alohida origin’dan ulanganda API bazaviy manzili `window.REMAGNIT_API_BASE` orqali beriladi (standart `""`, ya’ni nisbiy `/api/v1`).

## 10. Celery task oqimi

```python
# apps/scans/tasks.py
import threading
from celery import shared_task
from django.conf import settings

@shared_task(bind=True, acks_late=True, soft_time_limit=150, time_limit=180)
def run_scan(self, scan_id: str):
    from apps.pipeline.services.orchestrator import run_pipeline
    run_pipeline(scan_id)

def dispatch_scan(scan_id: str):
    if settings.CELERY_TASK_ALWAYS_EAGER and not settings.EAGER_RUNS_INLINE:
        threading.Thread(target=run_scan.run, args=(scan_id,), daemon=True).start()
    else:
        run_scan.delay(scan_id)
```

`orchestrator.run_pipeline(scan_id)` tartibi:
1. `status = identifying`; `identification.identify(scan)`.
2. `not_identified` / `out_of_scope` → `status = failed`, modullar `skipped`, tugash.
3. `ambiguous` → `status = partial`, modullar `skipped`, tugash.
4. Keshda yangi natija bo‘lsa → nusxalash, `cached = True`, tugash.
5. `status = fetching_data`; uch modul parallel.
6. `status = analyzing`; har bir modul natijasi `verification`dan o‘tadi; DB’ga yoziladi.
7. Yakuniy status 02-hujjat 5.1-bo‘lim qoidasi bo‘yicha hisoblanadi; `finished_at` o‘rnatiladi.
8. Kutilmagan istisno → `status = failed`, `error_code = "internal_error"`.

## 11. Admin
Django admin’da `ScanRequest`, `Product`, hisobotlar, `PriceOffer`, `SourceLink`, `PipelineStepLog` faqat o‘qish uchun ro‘yxatdan o‘tkaziladi (diagnostika). Admin orqali natija qo‘lda kiritilmaydi.
