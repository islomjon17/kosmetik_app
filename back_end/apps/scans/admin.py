from django.contrib import admin

from .models import (
    IngredientItem,
    IngredientReport,
    PipelineStepLog,
    PriceOffer,
    ReviewItem,
    ReviewReport,
    ScanRequest,
    SourceLink,
)


class ReadOnlyAdmin(admin.ModelAdmin):
    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(ScanRequest)
class ScanRequestAdmin(ReadOnlyAdmin):
    list_display = ("id", "status", "input_type", "query_text", "created_at")
    list_filter = ("status", "input_type")
    search_fields = ("id", "query_text")
    readonly_fields = [f.name for f in ScanRequest._meta.fields]


@admin.register(IngredientReport)
class IngredientReportAdmin(ReadOnlyAdmin):
    list_display = ("scan", "status")
    readonly_fields = [f.name for f in IngredientReport._meta.fields]


@admin.register(IngredientItem)
class IngredientItemAdmin(ReadOnlyAdmin):
    list_display = ("report", "position", "inci_name")
    readonly_fields = [f.name for f in IngredientItem._meta.fields]


@admin.register(ReviewReport)
class ReviewReportAdmin(ReadOnlyAdmin):
    list_display = ("scan", "status", "positive_found_count", "negative_found_count")
    readonly_fields = [f.name for f in ReviewReport._meta.fields]


@admin.register(ReviewItem)
class ReviewItemAdmin(ReadOnlyAdmin):
    list_display = ("report", "sentiment", "position", "author")
    readonly_fields = [f.name for f in ReviewItem._meta.fields]


@admin.register(PriceOffer)
class PriceOfferAdmin(ReadOnlyAdmin):
    list_display = ("scan", "channel", "status", "price", "seller_name")
    readonly_fields = [f.name for f in PriceOffer._meta.fields]


@admin.register(SourceLink)
class SourceLinkAdmin(ReadOnlyAdmin):
    list_display = ("scan", "module", "domain", "url")
    readonly_fields = [f.name for f in SourceLink._meta.fields]


@admin.register(PipelineStepLog)
class PipelineStepLogAdmin(ReadOnlyAdmin):
    list_display = ("scan", "step", "status", "duration_ms", "created_at")
    readonly_fields = [f.name for f in PipelineStepLog._meta.fields]
