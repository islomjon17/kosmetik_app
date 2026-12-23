import hashlib
from io import BytesIO

from django.conf import settings
from PIL import Image, UnidentifiedImageError
from rest_framework import serializers


def validate_image_upload(f) -> str:
    if f.size > settings.MAX_UPLOAD_MB * 1024 * 1024:
        raise serializers.ValidationError(
            f"Rasm hajmi {settings.MAX_UPLOAD_MB} MB dan oshmasligi kerak."
        )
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
    content_type = getattr(f, "content_type", None)
    if content_type and content_type not in settings.ALLOWED_IMAGE_TYPES:
        raise serializers.ValidationError("Fayl turi qo‘llab-quvvatlanmaydi.")
    try:
        img = Image.open(BytesIO(data))
        width, height = img.size
    except (UnidentifiedImageError, OSError):
        raise serializers.ValidationError("Fayl haqiqiy rasm emas.")
    if width < 200 or height < 200:
        raise serializers.ValidationError("Rasm o‘lchami kamida 200×200 piksel bo‘lishi kerak.")
    f.seek(0)
    return hashlib.sha256(data).hexdigest()
