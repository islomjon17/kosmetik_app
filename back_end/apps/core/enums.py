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

CHANNEL_LABELS = {
    "telegram": "Telegram",
    "instagram": "Instagram",
    "uzum_market": "Uzum Market",
    "independent_store": "Mustaqil internet-do‘kon",
}


class ChannelStatus(models.TextChoices):
    FOUND = "found", "Topildi"
    NOT_FOUND = "not_found", "Topilmadi"
    FAILED = "failed", "Tekshirib bo‘lmadi"


class Sentiment(models.TextChoices):
    POSITIVE = "positive", "Ijobiy"
    NEGATIVE = "negative", "Salbiy"
