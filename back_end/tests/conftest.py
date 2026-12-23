import io

import pytest
from django.core.cache import cache
from django.core.files.uploadedfile import SimpleUploadedFile
from PIL import Image


@pytest.fixture(autouse=True)
def eager_inline(settings):
    settings.CELERY_TASK_ALWAYS_EAGER = True
    settings.EAGER_RUNS_INLINE = True
    settings.LLM_API_KEY = ""
    settings.SERPER_API_KEY = ""
    settings.TAVILY_API_KEY = ""
    settings.SERPAPI_API_KEY = ""
    settings.IMGBB_API_KEY = ""
    settings.PUBLIC_MEDIA_BASE_URL = ""
    settings.LENS_PROVIDER = "none"
    cache.clear()


@pytest.fixture
def api_client():
    from rest_framework.test import APIClient

    return APIClient()


@pytest.fixture
def sample_image():
    buf = io.BytesIO()
    Image.new("RGB", (240, 240), color=(200, 180, 170)).save(buf, format="JPEG")
    return SimpleUploadedFile("product.jpg", buf.getvalue(), content_type="image/jpeg")
