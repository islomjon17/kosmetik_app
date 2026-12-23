from django.contrib import admin

from .models import Product


@admin.register(Product)
class ProductAdmin(admin.ModelAdmin):
    list_display = ("brand", "name", "variant", "category", "product_key", "updated_at")
    search_fields = ("brand", "name", "product_key", "barcode")
    readonly_fields = [f.name for f in Product._meta.fields]

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False
