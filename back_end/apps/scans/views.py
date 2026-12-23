from rest_framework import status
from rest_framework.response import Response
from rest_framework.throttling import AnonRateThrottle
from rest_framework.views import APIView

from apps.core.enums import ScanStatus, TERMINAL_SCAN_STATUSES
from apps.core.exceptions import Conflict
from apps.scans.models import (
    IngredientReport,
    InternationalOffer,
    PipelineStepLog,
    PriceOffer,
    ReviewReport,
    ScanRequest,
    SourceLink,
)
from apps.scans.serializers import (
    ScanCreateSerializer,
    ScanDetailSerializer,
    ScanStatusSerializer,
    scan_history_item,
)
from apps.scans.tasks import dispatch_scan


class ScanCreateThrottle(AnonRateThrottle):
    scope = "scan_create"


class ScanReadThrottle(AnonRateThrottle):
    scope = "scan_read"


def _client_ip(request) -> str | None:
    forwarded = request.META.get("HTTP_X_FORWARDED_FOR")
    if forwarded:
        return forwarded.split(",")[0].strip()
    return request.META.get("REMOTE_ADDR")


def _scan_queryset():
    return ScanRequest.objects.select_related("product", "ingredient_report", "review_report").prefetch_related(
        "ingredient_report__items",
        "review_report__items",
        "price_offers",
        "source_links",
    )


class ScanListCreateView(APIView):
    serializer_class = ScanCreateSerializer

    def get_throttles(self):
        return [ScanCreateThrottle()] if self.request.method == "POST" else [ScanReadThrottle()]

    def post(self, request):
        serializer = ScanCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        image = serializer.validated_data.get("image")
        scan = ScanRequest.objects.create(
            input_type="image" if image else "text",
            image=image,
            image_sha256=serializer.validated_data.get("image_sha256", ""),
            query_text=serializer.validated_data.get("query_text", ""),
            client_ip=_client_ip(request),
        )
        dispatch_scan(str(scan.id))
        return Response(
            {
                "id": str(scan.id),
                "status": scan.status,
                "status_url": f"/api/v1/scans/{scan.id}/status/",
                "result_url": f"/api/v1/scans/{scan.id}/",
            },
            status=status.HTTP_202_ACCEPTED,
        )

    def get(self, request):
        qs = ScanRequest.objects.select_related("product").order_by("-created_at")[:20]
        return Response({"results": [scan_history_item(x) for x in qs]})


class ScanDetailView(APIView):
    throttle_classes = [ScanReadThrottle]
    serializer_class = ScanDetailSerializer

    def get(self, request, pk):
        try:
            scan = _scan_queryset().get(pk=pk)
        except ScanRequest.DoesNotExist:
            from rest_framework.exceptions import NotFound

            raise NotFound()
        return Response(ScanDetailSerializer(context={"request": request}).to_representation(scan))


class ScanStatusView(APIView):
    throttle_classes = [ScanReadThrottle]
    serializer_class = ScanStatusSerializer

    def get(self, request, pk):
        try:
            scan = ScanRequest.objects.get(pk=pk)
        except ScanRequest.DoesNotExist:
            from rest_framework.exceptions import NotFound

            raise NotFound()
        return Response(ScanStatusSerializer().to_representation(scan))


class ScanRetryView(APIView):
    throttle_classes = [ScanCreateThrottle]
    serializer_class = ScanCreateSerializer

    def post(self, request, pk):
        try:
            scan = ScanRequest.objects.get(pk=pk)
        except ScanRequest.DoesNotExist:
            from rest_framework.exceptions import NotFound

            raise NotFound()
        if scan.status not in {ScanStatus.FAILED, ScanStatus.PARTIAL}:
            raise Conflict("Qayta urinish faqat failed yoki partial skan uchun mumkin.")

        IngredientReport.objects.filter(scan=scan).delete()
        ReviewReport.objects.filter(scan=scan).delete()
        PriceOffer.objects.filter(scan=scan).delete()
        InternationalOffer.objects.filter(scan=scan).delete()
        SourceLink.objects.filter(scan=scan).delete()
        PipelineStepLog.objects.filter(scan=scan).delete()

        scan.status = ScanStatus.PENDING
        scan.progress = 0
        scan.product = None
        scan.identification_status = "pending"
        scan.identification_confidence = None
        scan.identification_candidates = []
        scan.identification_message = ""
        scan.ocr_text = ""
        scan.ingredients_status = "pending"
        scan.reviews_status = "pending"
        scan.pricing_status = "pending"
        scan.cached = False
        scan.error_code = ""
        scan.error_message = ""
        scan.finished_at = None
        scan.save()
        dispatch_scan(str(scan.id))
        return Response(
            {
                "id": str(scan.id),
                "status": "pending",
                "status_url": f"/api/v1/scans/{scan.id}/status/",
                "result_url": f"/api/v1/scans/{scan.id}/",
            },
            status=status.HTTP_202_ACCEPTED,
        )
