import uuid

from django.db import models

from apps.core.enums import ProductCategory


class Product(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    product_key = models.CharField(max_length=400, unique=True, db_index=True)
    brand = models.CharField(max_length=200)
    name = models.CharField(max_length=300)
    category = models.CharField(
        max_length=20, choices=ProductCategory.choices, default=ProductCategory.UNKNOWN
    )
    variant = models.CharField(max_length=200, blank=True, default="")
    barcode = models.CharField(max_length=32, blank=True, default="", db_index=True)
    image_url = models.URLField(max_length=1000, blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self) -> str:
        return f"{self.brand} {self.name} {self.variant}".strip()
