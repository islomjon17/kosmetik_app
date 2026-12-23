from types import SimpleNamespace

from apps.pipeline.services.identification import identify_scan
from apps.pipeline.services.lens_provider import LensMatch
from apps.pipeline.services.prompts.texts import IDENTIFY_IMAGE_SYSTEM, IDENTIFY_RECONCILE_SYSTEM
from apps.pipeline.services.schemas import IdentificationResult


def test_low_vision_confidence_uses_lens_consensus(monkeypatch, settings, tmp_path):
    settings.LLM_API_KEY = "test-key"
    settings.IDENTIFY_CONFIDENCE_HIGH = 0.75
    settings.IDENTIFY_CONFIDENCE_LOW = 0.45
    image_path = tmp_path / "product.jpg"
    image_path.write_bytes(b"not-used")

    def fake_prepare(_path):
        return "abc", "image/jpeg"

    def fake_chat(*, system, user, schema, model=None, image_b64=None, image_mime="image/jpeg"):
        if system == IDENTIFY_IMAGE_SYSTEM:
            return IdentificationResult(
                is_cosmetic=True,
                brand=None,
                name=None,
                category="unknown",
                confidence=0.2,
                visible_text="REVOLUTION SKIN VITAMIN C CREAM",
            )
        if system == IDENTIFY_RECONCILE_SYSTEM:
            return IdentificationResult(
                is_cosmetic=True,
                brand="Revolution",
                name="Vitamin C Cream",
                category="skincare",
                confidence=0.88,
                visible_text="REVOLUTION SKIN VITAMIN C CREAM",
            )
        raise AssertionError(system)

    def fake_lens(_path, _public_url=None):
        return (
            [
                LensMatch(
                    title="Revolution Skin Vitamin C Cream",
                    link="https://incidecoder.com/products/revolution-vitamin-c",
                    source="INCIDecoder",
                    position=1,
                    provider="serpapi",
                ),
                LensMatch(
                    title="Revolution Skin Vitamin C Cream Polisher",
                    link="https://skinsort.com/products/revolution-vitamin-c",
                    source="SkinSort",
                    position=2,
                    provider="serpapi",
                ),
            ],
            "serpapi",
            None,
        )

    monkeypatch.setattr("apps.pipeline.services.identification._prepare_image", fake_prepare)
    monkeypatch.setattr("apps.pipeline.services.identification.chat_json", fake_chat)
    monkeypatch.setattr("apps.pipeline.services.identification.search_lens", fake_lens)
    monkeypatch.setattr("apps.pipeline.services.identification.search_configured", lambda: False)

    scan = SimpleNamespace(
        input_type="image",
        query_text="",
        image=SimpleNamespace(path=str(image_path), url="/media/scans/product.jpg"),
    )
    outcome = identify_scan(scan)
    assert outcome["status"] == "identified"
    assert outcome["brand"] == "Revolution"
    assert "Vitamin C" in (outcome["name"] or "")
    assert outcome["lens_provider"] == "serpapi"
    assert outcome["lens_count"] == 2
    assert "https://incidecoder.com/products/revolution-vitamin-c" in outcome["seed_urls"]


def test_reconcile_rejects_name_missing_from_vision_and_lens(monkeypatch, settings, tmp_path):
    settings.LLM_API_KEY = "test-key"
    image_path = tmp_path / "product.jpg"
    image_path.write_bytes(b"x")

    monkeypatch.setattr(
        "apps.pipeline.services.identification._prepare_image",
        lambda _path: ("abc", "image/jpeg"),
    )

    def fake_chat(*, system, user, schema, model=None, image_b64=None, image_mime="image/jpeg"):
        if system == IDENTIFY_IMAGE_SYSTEM:
            return IdentificationResult(
                is_cosmetic=True,
                brand="CeraVe",
                name="Hydrating Cleanser",
                category="skincare",
                confidence=0.9,
                visible_text="CeraVe Hydrating Cleanser",
            )
        return IdentificationResult(
            is_cosmetic=True,
            brand="Invented",
            name="Magic Serum",
            category="skincare",
            confidence=0.99,
            visible_text="CeraVe Hydrating Cleanser",
        )

    monkeypatch.setattr("apps.pipeline.services.identification.chat_json", fake_chat)
    monkeypatch.setattr(
        "apps.pipeline.services.identification.search_lens",
        lambda *_args, **_kwargs: (
            [
                LensMatch(
                    title="CeraVe Hydrating Cleanser",
                    link="https://incidecoder.com/products/cerave",
                    source="INCIDecoder",
                    provider="serpapi",
                )
            ],
            "serpapi",
            None,
        ),
    )
    monkeypatch.setattr("apps.pipeline.services.identification.search_configured", lambda: False)
    scan = SimpleNamespace(
        input_type="image",
        query_text="",
        image=SimpleNamespace(path=str(image_path), url="/media/x.jpg"),
    )
    outcome = identify_scan(scan)
    assert outcome["brand"] != "Invented"
    assert outcome["name"] != "Magic Serum"
