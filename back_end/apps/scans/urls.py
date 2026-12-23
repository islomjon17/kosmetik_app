from django.urls import path

from .views import ScanDetailView, ScanListCreateView, ScanRetryView, ScanStatusView

urlpatterns = [
    path("scans/", ScanListCreateView.as_view(), name="scan-list-create"),
    path("scans/<uuid:pk>/", ScanDetailView.as_view(), name="scan-detail"),
    path("scans/<uuid:pk>/status/", ScanStatusView.as_view(), name="scan-status"),
    path("scans/<uuid:pk>/retry/", ScanRetryView.as_view(), name="scan-retry"),
]
