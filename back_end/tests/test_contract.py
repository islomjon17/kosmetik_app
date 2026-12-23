import json
from pathlib import Path

import jsonschema
import pytest

from apps.core.enums import PRICE_CHANNEL_ORDER
from tests.helpers import make_terminal_scan

SCHEMA = json.loads(Path("schemas/scan_response.schema.json").read_text(encoding="utf-8"))


def validate(payload):
    jsonschema.Draft202012Validator(SCHEMA).validate(payload)


@pytest.mark.django_db
def test_partial_scan_matches_schema(api_client):
    scan = make_terminal_scan(status="partial", ident_status="identified")
    response = api_client.get(f"/api/v1/scans/{scan.id}/")
    assert response.status_code == 200
    data = response.json()
    validate(data)
    assert [c["channel"] for c in data["pricing"]["channels"]] == PRICE_CHANNEL_ORDER


@pytest.mark.django_db
def test_failed_scan_matches_schema(api_client):
    scan = make_terminal_scan(status="failed", ident_status="not_identified")
    response = api_client.get(f"/api/v1/scans/{scan.id}/")
    data = response.json()
    validate(data)
    assert data["status"] == "failed"
    assert data["ingredients"]["items"] == []


@pytest.mark.django_db
def test_ambiguous_scan_matches_schema(api_client):
    scan = make_terminal_scan(status="partial", ident_status="ambiguous")
    response = api_client.get(f"/api/v1/scans/{scan.id}/")
    data = response.json()
    validate(data)
    assert data["identification"]["status"] == "ambiguous"
    assert data["ingredients"]["status"] == "skipped"


@pytest.mark.django_db
def test_pending_scan_matches_schema(api_client, monkeypatch):
    monkeypatch.setattr("apps.scans.views.dispatch_scan", lambda scan_id: None)
    created = api_client.post("/api/v1/scans/", {"query_text": "CeraVe Hydrating Cleanser"}).json()
    data = api_client.get(created["result_url"]).json()
    validate(data)
    assert len(data["pricing"]["channels"]) == 4
