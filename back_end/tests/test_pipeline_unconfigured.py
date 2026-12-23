import pytest

from apps.scans.models import ScanRequest
from apps.scans.tasks import run_scan


@pytest.mark.django_db
def test_pipeline_fails_honestly_without_keys():
    scan = ScanRequest.objects.create(input_type="text", query_text="CeraVe Hydrating Cleanser 236 ml")
    run_scan.run(str(scan.id))
    scan.refresh_from_db()
    assert scan.status == "failed"
    assert scan.identification_status == "failed"
    assert scan.ingredients_status == "skipped"
    assert "sozlanmagan" in (scan.identification_message + scan.error_message).lower() or scan.error_code
