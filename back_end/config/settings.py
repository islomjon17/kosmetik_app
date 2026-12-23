from pathlib import Path

import dj_database_url
import environ
from corsheaders.defaults import default_headers

BASE_DIR = Path(__file__).resolve().parent.parent

env = environ.Env(
    DJANGO_DEBUG=(bool, True),
    CELERY_TASK_ALWAYS_EAGER=(bool, True),
    EAGER_RUNS_INLINE=(bool, False),
    MAX_UPLOAD_MB=(int, 8),
    SCAN_TOTAL_TIMEOUT_SECONDS=(int, 120),
    HTTP_TIMEOUT_SECONDS=(int, 10),
    LLM_TIMEOUT_SECONDS=(int, 30),
    LLM_MAX_TOKENS=(int, 4096),
    LLM_MAX_PAGE_CHARS=(int, 20000),
    CACHE_TTL_HOURS=(int, 24),
    PRICE_CACHE_TTL_HOURS=(int, 6),
    IDENTIFY_CONFIDENCE_HIGH=(float, 0.75),
    IDENTIFY_CONFIDENCE_LOW=(float, 0.45),
    PLAYWRIGHT_ENABLED=(bool, False),
    ALLOW_SNIPPET_ONLY_OFFERS=(bool, False),
    LENS_TIMEOUT_SECONDS=(int, 20),
    SEARCH_MAX_QUERIES_PER_MODULE=(int, 6),
    INTERNATIONAL_SEARCH_MAX_QUERIES=(int, 4),
)

environ.Env.read_env(BASE_DIR / ".env")


def env_str(name: str, default: str = "") -> str:
    value = env(name, default=default)
    if value is None:
        return default
    return str(value).strip().strip('"').strip("'")


def env_csv(name: str) -> list[str]:
    items: list[str] = []
    for part in env_str(name).split(","):
        item = part.strip().strip('"').strip("'").rstrip("/")
        if item and item not in items:
            items.append(item)
    return items


SECRET_KEY = env_str("DJANGO_SECRET_KEY", "dev-only-change-me-remagnit-mvp")
DEBUG = env("DJANGO_DEBUG")
ALLOWED_HOSTS = env_csv("DJANGO_ALLOWED_HOSTS") or ["localhost", "127.0.0.1"]
RENDER_EXTERNAL_HOSTNAME = env_str("RENDER_EXTERNAL_HOSTNAME")
if RENDER_EXTERNAL_HOSTNAME and RENDER_EXTERNAL_HOSTNAME not in ALLOWED_HOSTS:
    ALLOWED_HOSTS.append(RENDER_EXTERNAL_HOSTNAME)
if ".onrender.com" not in ALLOWED_HOSTS:
    ALLOWED_HOSTS.append(".onrender.com")

CSRF_TRUSTED_ORIGINS = env_csv("CSRF_TRUSTED_ORIGINS")
if RENDER_EXTERNAL_HOSTNAME:
    render_origin = f"https://{RENDER_EXTERNAL_HOSTNAME}"
    if render_origin not in CSRF_TRUSTED_ORIGINS:
        CSRF_TRUSTED_ORIGINS.append(render_origin)

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "corsheaders",
    "rest_framework",
    "drf_spectacular",
    "apps.core",
    "apps.scans",
    "apps.catalog",
    "apps.pipeline",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "whitenoise.middleware.WhiteNoiseMiddleware",
    "corsheaders.middleware.CorsMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

ROOT_URLCONF = "config.urls"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.debug",
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
            ],
        },
    },
]

WSGI_APPLICATION = "config.wsgi.application"

_sqlite_url = f"sqlite:///{(BASE_DIR / 'db.sqlite3').as_posix()}"
_database_url = env_str("DATABASE_URL", _sqlite_url) or _sqlite_url
DATABASES = {
    "default": dj_database_url.parse(_database_url, conn_max_age=600),
}

AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator"},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]

LANGUAGE_CODE = "uz"
TIME_ZONE = "UTC"
USE_I18N = True
USE_TZ = True

STATIC_URL = "/static/"
STATIC_ROOT = BASE_DIR / "staticfiles"
STATICFILES_DIRS = []
STORAGES = {
    "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
    "staticfiles": {"BACKEND": "whitenoise.storage.CompressedStaticFilesStorage"},
}

MEDIA_URL = "/media/"
MEDIA_ROOT = BASE_DIR / "media"

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

MAX_UPLOAD_MB = env("MAX_UPLOAD_MB")
ALLOWED_IMAGE_TYPES = {"image/jpeg", "image/png", "image/webp"}
DATA_UPLOAD_MAX_MEMORY_SIZE = (MAX_UPLOAD_MB + 1) * 1024 * 1024
FILE_UPLOAD_MAX_MEMORY_SIZE = DATA_UPLOAD_MAX_MEMORY_SIZE

REST_FRAMEWORK = {
    "DEFAULT_SCHEMA_CLASS": "drf_spectacular.openapi.AutoSchema",
    "DEFAULT_AUTHENTICATION_CLASSES": [],
    "DEFAULT_PERMISSION_CLASSES": ["rest_framework.permissions.AllowAny"],
    "DEFAULT_PARSER_CLASSES": [
        "rest_framework.parsers.MultiPartParser",
        "rest_framework.parsers.FormParser",
        "rest_framework.parsers.JSONParser",
    ],
    "DEFAULT_THROTTLE_CLASSES": [],
    "DEFAULT_THROTTLE_RATES": {"scan_create": "10/min", "scan_read": "120/min"},
    "EXCEPTION_HANDLER": "apps.core.exceptions.api_exception_handler",
}

SPECTACULAR_SETTINGS = {"TITLE": "ReMagnit API", "VERSION": "1.0.0"}

_local_origins = [
    "http://localhost:8080",
    "http://127.0.0.1:8080",
    "http://localhost:8090",
    "http://127.0.0.1:8090",
    "http://localhost:5173",
    "http://127.0.0.1:5173",
]
CORS_ALLOWED_ORIGINS = env_csv("CORS_ALLOWED_ORIGINS")
for origin in _local_origins:
    if origin not in CORS_ALLOWED_ORIGINS:
        CORS_ALLOWED_ORIGINS.append(origin)
FRONTEND_URL = env_str("FRONTEND_URL").rstrip("/")
if FRONTEND_URL and FRONTEND_URL not in CORS_ALLOWED_ORIGINS:
    CORS_ALLOWED_ORIGINS.append(FRONTEND_URL)
if FRONTEND_URL and FRONTEND_URL not in CSRF_TRUSTED_ORIGINS:
    CSRF_TRUSTED_ORIGINS.append(FRONTEND_URL)
CORS_ALLOWED_ORIGIN_REGEXES = env.list("CORS_ALLOWED_ORIGIN_REGEXES", default=[])
if r"^https://.*\.netlify\.app$" not in CORS_ALLOWED_ORIGIN_REGEXES:
    CORS_ALLOWED_ORIGIN_REGEXES.append(r"^https://.*\.netlify\.app$")
CORS_ALLOW_ALL_ORIGINS = False
CORS_ALLOW_CREDENTIALS = False
CORS_URLS_REGEX = r"^/api/.*$"
CORS_ALLOW_METHODS = ["GET", "POST", "OPTIONS"]
CORS_ALLOW_HEADERS = list(default_headers) + ["x-requested-with"]

REDIS_URL = env_str("REDIS_URL", "redis://localhost:6379/0")
CELERY_BROKER_URL = REDIS_URL
CELERY_RESULT_BACKEND = REDIS_URL
# Render Background Worker pullik. Web service rejimida skan shu jarayon ichida bajariladi.
CELERY_TASK_ALWAYS_EAGER = env("CELERY_TASK_ALWAYS_EAGER")
CELERY_TASK_EAGER_PROPAGATES = True
CELERY_ACCEPT_CONTENT = ["json"]
CELERY_TASK_SERIALIZER = "json"
CELERY_RESULT_SERIALIZER = "json"
CELERY_TIMEZONE = "UTC"
EAGER_RUNS_INLINE = env("EAGER_RUNS_INLINE")

CACHES = {
    "default": {
        "BACKEND": "django.core.cache.backends.locmem.LocMemCache",
        "LOCATION": "remagnit-local",
    }
}

LLM_BASE_URL = env_str("LLM_BASE_URL", "https://api.openai.com/v1")
# Gemini Interactions URL OpenAI chat/completions bilan ishlamaydi.
if "generativelanguage.googleapis.com" in LLM_BASE_URL and "/openai" not in LLM_BASE_URL:
    LLM_BASE_URL = "https://generativelanguage.googleapis.com/v1beta/openai"
LLM_API_KEY = env_str("LLM_API_KEY")
LLM_MODEL = env_str("LLM_MODEL", "gpt-4o-mini")
LLM_VISION_MODEL = env_str("LLM_VISION_MODEL", "gpt-4o-mini")
LLM_FALLBACK_MODELS = [m.strip() for m in env.list("LLM_FALLBACK_MODELS", default=[]) if m.strip()]
LLM_TIMEOUT_SECONDS = env("LLM_TIMEOUT_SECONDS")
LLM_MAX_TOKENS = max(int(env("LLM_MAX_TOKENS")), 4096)
LLM_MAX_PAGE_CHARS = env("LLM_MAX_PAGE_CHARS")

SEARCH_PRIMARY = env_str("SEARCH_PRIMARY", "serper")
SERPER_API_KEY = env_str("SERPER_API_KEY")
TAVILY_API_KEY = env_str("TAVILY_API_KEY")
GOOGLE_CSE_API_KEY = env_str("GOOGLE_CSE_API_KEY")
GOOGLE_CSE_CX = env_str("GOOGLE_CSE_CX")

LENS_PROVIDER = env_str("LENS_PROVIDER", "auto")
LENS_TIMEOUT_SECONDS = env("LENS_TIMEOUT_SECONDS")
SERPAPI_API_KEY = env_str("SERPAPI_API_KEY")
PUBLIC_MEDIA_BASE_URL = env_str("PUBLIC_MEDIA_BASE_URL").rstrip("/")
if not PUBLIC_MEDIA_BASE_URL and RENDER_EXTERNAL_HOSTNAME:
    PUBLIC_MEDIA_BASE_URL = f"https://{RENDER_EXTERNAL_HOSTNAME}"
IMGBB_API_KEY = env_str("IMGBB_API_KEY")
SEARCH_MAX_QUERIES_PER_MODULE = env("SEARCH_MAX_QUERIES_PER_MODULE")
SEARCH_REGIONS = [
    item.strip().lower()
    for item in (env.list("SEARCH_REGIONS", default=["uz", "ru", "cn"]) or [])
    if str(item).strip()
]
INTERNATIONAL_SEARCH_MAX_QUERIES = env("INTERNATIONAL_SEARCH_MAX_QUERIES")

SCAN_TOTAL_TIMEOUT_SECONDS = env("SCAN_TOTAL_TIMEOUT_SECONDS")
HTTP_TIMEOUT_SECONDS = env("HTTP_TIMEOUT_SECONDS")
SCRAPER_USER_AGENT = env_str(
    "SCRAPER_USER_AGENT", "Mozilla/5.0 (compatible; ReMagnitBot/1.0)"
)
CACHE_TTL_HOURS = env("CACHE_TTL_HOURS")
PRICE_CACHE_TTL_HOURS = env("PRICE_CACHE_TTL_HOURS")
IDENTIFY_CONFIDENCE_HIGH = env("IDENTIFY_CONFIDENCE_HIGH")
IDENTIFY_CONFIDENCE_LOW = env("IDENTIFY_CONFIDENCE_LOW")
USD_TO_UZS_RATE = env_str("USD_TO_UZS_RATE")
RUB_TO_UZS_RATE = env_str("RUB_TO_UZS_RATE")
CNY_TO_UZS_RATE = env_str("CNY_TO_UZS_RATE")
PLAYWRIGHT_ENABLED = env("PLAYWRIGHT_ENABLED")
ALLOW_SNIPPET_ONLY_OFFERS = env("ALLOW_SNIPPET_ONLY_OFFERS")

# Render TLS ni proxy’da tugatadi. build_absolute_uri() https qaytarishi uchun kerak.
SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
if not DEBUG:
    SESSION_COOKIE_SECURE = True
    CSRF_COOKIE_SECURE = True
    SECURE_SSL_REDIRECT = True
    SECURE_HSTS_SECONDS = 31536000
    SECURE_HSTS_INCLUDE_SUBDOMAINS = True
    SECURE_CONTENT_TYPE_NOSNIFF = True

LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "formatters": {
        "plain": {
            "format": "%(asctime)s %(levelname)s %(name)s %(message)s",
        }
    },
    "handlers": {
        "console": {
            "class": "logging.StreamHandler",
            "formatter": "plain",
        }
    },
    "root": {"handlers": ["console"], "level": "INFO"},
    "loggers": {
        "django.request": {"handlers": ["console"], "level": "INFO", "propagate": False},
        "apps": {"handlers": ["console"], "level": "INFO", "propagate": False},
    },
}
