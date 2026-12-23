import io

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from PIL import Image

from apps.scans.models import ScanRequest


@pytest.mark.django_db
def test_create_scan_with_text(api_client, monkeypatch):
    monkeypatch.setattr("apps.scans.views.dispatch_scan", lambda scan_id: None)
    response = api_client.post("/api/v1/scans/", {"query_text": "CeraVe Hydrating Cleanser 236 ml"})
    assert response.status_code == 202
    data = response.json()
    assert "id" in data
    assert data["status"] == "pending"
    assert data["status_url"].endswith("/status/")


@pytest.mark.django_db
def test_create_scan_with_image(api_client, sample_image, monkeypatch):
    monkeypatch.setattr("apps.scans.views.dispatch_scan", lambda scan_id: None)
    response = api_client.post("/api/v1/scans/", {"image": sample_image})
    assert response.status_code == 202
    assert response.json()["id"]


@pytest.mark.django_db
def test_empty_request_validation(api_client):
    response = api_client.post("/api/v1/scans/", {})
    assert response.status_code == 400
    assert response.json()["error"]["code"] == "validation_error"


@pytest.mark.django_db
def test_text_file_rejected_as_image(api_client, monkeypatch):
    monkeypatch.setattr("apps.scans.views.dispatch_scan", lambda scan_id: None)
    fake = SimpleUploadedFile("note.jpg", b"this is not an image", content_type="image/jpeg")
    response = api_client.post("/api/v1/scans/", {"image": fake})
    assert response.status_code == 400
    assert response.json()["error"]["code"] == "validation_error"


@pytest.mark.django_db
def test_too_large_image(api_client, settings, monkeypatch):
    monkeypatch.setattr("apps.scans.views.dispatch_scan", lambda scan_id: None)
    settings.MAX_UPLOAD_MB = 1
    buf = io.BytesIO()
    Image.new("RGB", (800, 800), color=(10, 20, 30)).save(buf, format="JPEG", quality=95)
    payload = buf.getvalue() + (b"0" * (2 * 1024 * 1024))
    fake = SimpleUploadedFile("big.jpg", payload, content_type="image/jpeg")
    response = api_client.post("/api/v1/scans/", {"image": fake})
    assert response.status_code in {400, 413}


@pytest.mark.django_db
def test_missing_scan_404(api_client):
    response = api_client.get("/api/v1/scans/3f0c2a8e-6b1d-4c57-9a0e-2d7f8b4c1e55/")
    assert response.status_code == 404
    assert response.json()["error"]["code"] == "not_found"


@pytest.mark.django_db
def test_status_endpoint(api_client, monkeypatch):
    monkeypatch.setattr("apps.scans.views.dispatch_scan", lambda scan_id: None)
    created = api_client.post("/api/v1/scans/", {"query_text": "CeraVe Hydrating Cleanser"}).json()
    response = api_client.get(created["status_url"])
    assert response.status_code == 200
    data = response.json()
    assert data["status"] == "pending"
    assert "progress" in data
    assert data["is_terminal"] is False
    assert "modules" in data


@pytest.mark.django_db
def test_retry_completed_conflict(api_client):
    scan = ScanRequest.objects.create(input_type="text", query_text="CeraVe", status="completed")
    response = api_client.post(f"/api/v1/scans/{scan.id}/retry/")
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "conflict"


@pytest.mark.django_db
def test_rate_limit_on_create(api_client, monkeypatch):
    monkeypatch.setattr("apps.scans.views.dispatch_scan", lambda scan_id: None)
    last = None
    for i in range(11):
        last = api_client.post("/api/v1/scans/", {"query_text": f"Product name {i}"})
    assert last.status_code == 429
    assert last.json()["error"]["code"] == "rate_limited"


@pytest.mark.django_db
def test_health(api_client):
    response = api_client.get("/api/v1/health/")
    assert response.status_code == 200
    assert response.json()["status"] == "ok"
