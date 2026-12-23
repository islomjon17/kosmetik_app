from io import BytesIO

import httpx
import respx
from PIL import Image

from apps.pipeline.services.lens_provider import compress_image, search_lens


def _write_image(path, size=(1600, 1600)):
    Image.new("RGB", size, color=(180, 90, 70)).save(path, format="JPEG", quality=95)


def test_compress_image_stays_under_serpapi_limit(tmp_path):
    image_path = tmp_path / "big.jpg"
    _write_image(image_path, (2200, 2200))
    data, mime = compress_image(str(image_path))
    assert mime == "image/jpeg"
    assert len(data) <= 480 * 1024
    Image.open(BytesIO(data)).verify()


@respx.mock
def test_serpapi_uploads_local_image_then_reads_lens(tmp_path, settings):
    settings.LENS_PROVIDER = "serpapi"
    settings.SERPAPI_API_KEY = "serp-key"
    image_path = tmp_path / "product.jpg"
    _write_image(image_path, (900, 900))

    upload = respx.post("https://serpapi.com/image").mock(
        return_value=httpx.Response(200, json={"image_id": "img-123"})
    )
    search = respx.get("https://serpapi.com/search").mock(
        return_value=httpx.Response(
            200,
            json={
                "exact_matches": [
                    {
                        "title": "CeraVe Hydrating Cleanser",
                        "link": "https://incidecoder.com/products/cerave",
                        "source": "INCIDecoder",
                        "thumbnail": "https://cdn.example.net/t.jpg",
                    }
                ],
                "visual_matches": [
                    {
                        "title": "CeraVe Hydrating Cleanser 236 ml",
                        "link": "https://uzum.uz/product/1",
                        "source": "Uzum",
                        "price": {"value": "145000 UZS"},
                    }
                ],
            },
        )
    )

    matches, provider, skipped = search_lens(str(image_path))
    assert provider == "serpapi"
    assert skipped is None
    assert upload.called
    assert search.called
    assert "image_id=img-123" in str(search.calls[0].request.url)
    assert [item.link for item in matches] == [
        "https://incidecoder.com/products/cerave",
        "https://uzum.uz/product/1",
    ]
    assert matches[1].price_text == "145000 UZS"
    uploaded = upload.calls[0].request.content
    assert b"serp-key" in uploaded


@respx.mock
def test_serper_lens_uses_public_media_url(tmp_path, settings):
    settings.LENS_PROVIDER = "serper"
    settings.SERPER_API_KEY = "serper-key"
    settings.PUBLIC_MEDIA_BASE_URL = "https://media.example.net"
    image_path = tmp_path / "product.jpg"
    _write_image(image_path, (400, 400))
    route = respx.post("https://google.serper.dev/lens").mock(
        return_value=httpx.Response(
            200,
            json={
                "organic": [
                    {
                        "title": "CeraVe Hydrating Cleanser",
                        "source": "Uzum",
                        "link": "https://uzum.uz/product/cerave",
                        "imageUrl": "https://cdn.example.net/i.jpg",
                        "thumbnailUrl": "https://cdn.example.net/th.jpg",
                    }
                ]
            },
        )
    )
    public_url = "https://media.example.net/media/scans/product.jpg"
    matches, provider, skipped = search_lens(str(image_path), public_url)
    assert provider == "serper"
    assert skipped is None
    assert route.called
    assert route.calls[0].request.content
    body = route.calls[0].request.read()
    assert public_url.encode() in body
    assert matches[0].image_url == "https://cdn.example.net/i.jpg"
    assert matches[0].thumbnail_url == "https://cdn.example.net/th.jpg"


def test_serper_lens_skips_without_public_url(tmp_path, settings):
    settings.LENS_PROVIDER = "serper"
    settings.SERPER_API_KEY = "serper-key"
    settings.PUBLIC_MEDIA_BASE_URL = ""
    settings.IMGBB_API_KEY = ""
    image_path = tmp_path / "product.jpg"
    _write_image(image_path, (300, 300))
    matches, provider, skipped = search_lens(str(image_path), None)
    assert matches == []
    assert provider == "serper"
    assert skipped == "public_url_unavailable"
