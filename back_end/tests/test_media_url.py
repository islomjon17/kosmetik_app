from io import BytesIO

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from PIL import Image


def png_bytes() -> bytes:
    buffer = BytesIO()
    Image.new("RGB", (2, 2), color=(200, 40, 80)).save(buffer, format="PNG")
    return buffer.getvalue()

from apps.scans.models import ScanRequest
from apps.scans.serializers import absolute_media_url


def test_absolute_media_url_uses_public_https(settings):
    settings.DEBUG = False
    settings.PUBLIC_MEDIA_BASE_URL = "https://remagnit-api.onrender.com"
    assert (
        absolute_media_url(None, "/media/scans/a.jpg")
        == "https://remagnit-api.onrender.com/media/scans/a.jpg"
    )


def test_absolute_media_url_upgrades_http_in_production(settings):
    settings.DEBUG = False
    settings.PUBLIC_MEDIA_BASE_URL = ""
    assert absolute_media_url(None, "http://example.onrender.com/media/a.jpg") == (
        "https://example.onrender.com/media/a.jpg"
    )


@pytest.mark.django_db
def test_scan_detail_image_url_is_absolute(api_client, settings, tmp_path):
    settings.MEDIA_ROOT = tmp_path
    settings.DEBUG = False
    settings.PUBLIC_MEDIA_BASE_URL = "https://remagnit-api.onrender.com"
    scan = ScanRequest.objects.create(
        input_type="image",
        query_text="",
        status="failed",
        progress=100,
        identification_status="not_identified",
        ingredients_status="skipped",
        reviews_status="skipped",
        pricing_status="skipped",
        image=SimpleUploadedFile("pack.png", png_bytes(), content_type="image/png"),
    )
    response = api_client.get(f"/api/v1/scans/{scan.id}/")
    assert response.status_code == 200
    image_url = response.json()["image_url"]
    assert image_url.startswith("https://")
    assert image_url.endswith(scan.image.url)
