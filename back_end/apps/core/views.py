from django.conf import settings
from django.core.cache import cache
from django.db import connection
from rest_framework import serializers
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.core.timeutils import isoformat_utc, utcnow


class HealthSerializer(serializers.Serializer):
    status = serializers.CharField()
    database = serializers.CharField()
    cache = serializers.CharField()
    providers = serializers.DictField()
    time = serializers.CharField()


class HealthView(APIView):
    authentication_classes = []
    permission_classes = []
    throttle_classes = []
    serializer_class = HealthSerializer

    def get(self, request):
        db_ok = True
        try:
            connection.ensure_connection()
        except Exception:
            db_ok = False

        cache_ok = True
        try:
            cache.set("healthcheck", "1", 5)
            cache_ok = cache.get("healthcheck") == "1"
        except Exception:
            cache_ok = False

        payload = {
            "status": "ok" if db_ok else "degraded",
            "database": "ok" if db_ok else "error",
            "cache": "ok" if cache_ok else "error",
            "providers": {
                "search_primary": bool(
                    settings.SERPER_API_KEY
                    if settings.SEARCH_PRIMARY == "serper"
                    else settings.TAVILY_API_KEY
                ),
                "search_fallback": bool(
                    settings.TAVILY_API_KEY
                    if settings.SEARCH_PRIMARY == "serper"
                    else settings.SERPER_API_KEY
                ),
                "llm": bool(settings.LLM_API_KEY),
            },
            "time": isoformat_utc(utcnow()),
        }
        return Response(payload, status=200 if db_ok else 503)
