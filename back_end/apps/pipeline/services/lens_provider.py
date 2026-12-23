import base64
import logging
from io import BytesIO
from urllib.parse import urlparse

import httpx
from django.conf import settings
from PIL import Image, ImageOps
from pydantic import BaseModel

logger = logging.getLogger("apps.pipeline")

SERPAPI_MAX_BYTES = 480 * 1024


class LensMatch(BaseModel):
    title: str
    link: str
    source: str = ""
    image_url: str | None = None
    thumbnail_url: str | None = None
    price_text: str | None = None
    position: int = 0
    provider: str = ""


class LensError(Exception):
    pass


class LensSkipped(Exception):
    def __init__(self, reason: str):
        super().__init__(reason)
        self.reason = reason


def compress_image(path: str, max_bytes: int = SERPAPI_MAX_BYTES) -> tuple[bytes, str]:
    with Image.open(path) as img:
        img = ImageOps.exif_transpose(img).convert("RGB")
        quality = 85
        side = min(max(img.size), 1400)
        while True:
            frame = img.copy()
            frame.thumbnail((side, side))
            buf = BytesIO()
            frame.save(buf, format="JPEG", quality=quality, optimize=True)
            data = buf.getvalue()
            if len(data) <= max_bytes:
                return data, "image/jpeg"
            if quality > 40:
                quality -= 10
            elif side > 480:
                side = int(side * 0.8)
            else:
                return data, "image/jpeg"


def is_public_https(url: str | None) -> bool:
    if not url or not str(url).startswith("https://"):
        return False
    host = (urlparse(url).hostname or "").lower()
    if not host or host in {"localhost", "127.0.0.1"} or host.endswith(".local"):
        return False
    return True


def public_media_url(image_url: str | None) -> str | None:
    base = (getattr(settings, "PUBLIC_MEDIA_BASE_URL", "") or "").rstrip("/")
    if not base or not image_url:
        return None
    if image_url.startswith("http://") or image_url.startswith("https://"):
        candidate = image_url
    else:
        candidate = f"{base}{image_url if image_url.startswith('/') else '/' + image_url}"
    return candidate if is_public_https(candidate) else None


def _price_text(value) -> str | None:
    if value is None:
        return None
    if isinstance(value, str):
        return value.strip() or None
    if isinstance(value, dict):
        raw = value.get("value") or value.get("extracted_value") or value.get("price")
        return str(raw).strip() if raw not in (None, "") else None
    return str(value)


def _match_from_serpapi(item: dict, position: int) -> LensMatch | None:
    link = (item.get("link") or item.get("source_link") or "").strip()
    title = (item.get("title") or "").strip()
    if not link.startswith("http") or not title:
        return None
    return LensMatch(
        title=title,
        link=link,
        source=(item.get("source") or "").strip(),
        image_url=item.get("image") or item.get("original"),
        thumbnail_url=item.get("thumbnail"),
        price_text=_price_text(item.get("price")),
        position=position,
        provider="serpapi",
    )


class SerpApiLensProvider:
    name = "serpapi"

    def search(self, image_path: str, public_url: str | None = None) -> list[LensMatch]:
        key = settings.SERPAPI_API_KEY
        if not key:
            raise LensError("SERPAPI_API_KEY sozlanmagan.")
        params = {
            "engine": "google_lens",
            "hl": "en",
            "gl": "uz",
            "api_key": key,
        }
        if is_public_https(public_url):
            params["url"] = public_url
        else:
            params["image_id"] = self._upload(image_path, key)
        with httpx.Client(timeout=settings.LENS_TIMEOUT_SECONDS) as client:
            response = client.get("https://serpapi.com/search", params=params)
        if response.status_code >= 400:
            raise LensError(f"SerpApi HTTP {response.status_code}")
        data = response.json()
        matches: list[LensMatch] = []
        position = 1
        for bucket in ("exact_matches", "visual_matches"):
            for item in data.get(bucket) or []:
                if not isinstance(item, dict):
                    continue
                match = _match_from_serpapi(item, position)
                if match:
                    matches.append(match)
                    position += 1
        return matches

    def _upload(self, image_path: str, key: str) -> str:
        payload, mime = compress_image(image_path)
        with httpx.Client(timeout=settings.LENS_TIMEOUT_SECONDS) as client:
            response = client.post(
                "https://serpapi.com/image",
                data={"api_key": key},
                files={"image": ("scan.jpg", payload, mime)},
            )
        if response.status_code >= 400:
            raise LensError(f"SerpApi image HTTP {response.status_code}")
        image_id = (response.json() or {}).get("image_id")
        if not image_id:
            raise LensError("SerpApi image_id qaytmadi.")
        return str(image_id)


class SerperLensProvider:
    name = "serper"

    def search(self, image_path: str, public_url: str | None = None) -> list[LensMatch]:
        key = settings.SERPER_API_KEY
        if not key:
            raise LensError("SERPER_API_KEY sozlanmagan.")
        image_url = public_url if is_public_https(public_url) else None
        if not image_url and settings.IMGBB_API_KEY:
            image_url = upload_imgbb(image_path)
        if not image_url:
            raise LensSkipped("public_url_unavailable")
        with httpx.Client(timeout=settings.LENS_TIMEOUT_SECONDS) as client:
            response = client.post(
                "https://google.serper.dev/lens",
                headers={"X-API-KEY": key, "Content-Type": "application/json"},
                json={"url": image_url, "gl": "uz", "hl": "en"},
            )
        if response.status_code >= 400:
            raise LensError(f"Serper Lens HTTP {response.status_code}")
        data = response.json()
        matches: list[LensMatch] = []
        for index, item in enumerate(data.get("organic") or [], start=1):
            if not isinstance(item, dict):
                continue
            link = (item.get("link") or "").strip()
            title = (item.get("title") or "").strip()
            if not link.startswith("http") or not title:
                continue
            matches.append(
                LensMatch(
                    title=title,
                    link=link,
                    source=(item.get("source") or "").strip(),
                    image_url=item.get("imageUrl"),
                    thumbnail_url=item.get("thumbnailUrl"),
                    price_text=_price_text(item.get("price")),
                    position=index,
                    provider="serper",
                )
            )
        return matches


def upload_imgbb(image_path: str) -> str:
    payload, _mime = compress_image(image_path)
    encoded = base64.b64encode(payload).decode("ascii")
    with httpx.Client(timeout=settings.LENS_TIMEOUT_SECONDS) as client:
        response = client.post(
            "https://api.imgbb.com/1/upload",
            data={"key": settings.IMGBB_API_KEY, "image": encoded},
        )
    if response.status_code >= 400:
        raise LensError(f"ImgBB HTTP {response.status_code}")
    data = response.json().get("data") or {}
    url = data.get("url") or data.get("display_url")
    if not is_public_https(url):
        raise LensError("ImgBB ommaviy URL qaytmadi.")
    return url


def search_lens(image_path: str, public_url: str | None = None) -> tuple[list[LensMatch], str, str | None]:
    mode = (settings.LENS_PROVIDER or "auto").strip().lower()
    if mode == "none":
        return [], "none", "disabled"

    serpapi_ready = bool(settings.SERPAPI_API_KEY)
    serper_ready = bool(settings.SERPER_API_KEY)

    if mode in {"auto", "serpapi"} and serpapi_ready:
        try:
            return SerpApiLensProvider().search(image_path, public_url), "serpapi", None
        except Exception as exc:
            logger.warning("SerpApi Lens failed: %s", exc)
            if mode == "serpapi":
                return [], "serpapi", "provider_error"

    if mode in {"auto", "serper"} and serper_ready:
        try:
            return SerperLensProvider().search(image_path, public_url), "serper", None
        except LensSkipped as exc:
            return [], "serper", exc.reason
        except Exception as exc:
            logger.warning("Serper Lens failed: %s", exc)
            return [], "serper", "provider_error"

    if mode == "serpapi" and not serpapi_ready:
        return [], "serpapi", "not_configured"
    if mode == "serper" and not serper_ready:
        return [], "serper", "not_configured"
    return [], "", "not_configured"
