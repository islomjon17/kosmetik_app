from rest_framework import serializers
from rest_framework.exceptions import NotFound
from rest_framework.response import Response
from rest_framework.throttling import AnonRateThrottle
from rest_framework.views import APIView

from apps.catalog.models import Product
from apps.core.enums import TERMINAL_SCAN_STATUSES
from apps.scans.serializers import ScanDetailSerializer
from apps.scans.views import _scan_queryset


class ScanReadThrottle(AnonRateThrottle):
    scope = "scan_read"


class ProductDetailSerializer(serializers.Serializer):
    id = serializers.UUIDField()
    product_key = serializers.CharField()
    brand = serializers.CharField()
    name = serializers.CharField()
    category = serializers.CharField()
    variant = serializers.CharField(allow_null=True)
    barcode = serializers.CharField(allow_null=True)
    latest_scan = serializers.DictField(allow_null=True)


class ProductDetailView(APIView):
    throttle_classes = [ScanReadThrottle]
    serializer_class = ProductDetailSerializer

    def get(self, request, pk):
        try:
            product = Product.objects.get(pk=pk)
        except Product.DoesNotExist:
            raise NotFound()
        latest = (
            _scan_queryset()
            .filter(product=product, status__in=TERMINAL_SCAN_STATUSES)
            .order_by("-created_at")
            .first()
        )
        return Response(
            {
                "id": str(product.id),
                "product_key": product.product_key,
                "brand": product.brand,
                "name": product.name,
                "category": product.category,
                "variant": product.variant or None,
                "barcode": product.barcode or None,
                "latest_scan": ScanDetailSerializer(context={"request": request}).to_representation(latest)
                if latest
                else None,
            }
        )
