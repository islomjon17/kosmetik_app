import logging
import threading
from typing import Protocol

import httpx
from django.conf import settings

from apps.pipeline.services.schemas import SearchResult

logger = logging.getLogger("apps.pipeline")
_search_sema = threading.Semaphore(3)


class SearchError(Exception):
    pass


class SearchNotConfigured(SearchError):
    pass


class SearchProvider(Protocol):
    def search(
        self, query: str, *, lang: str = "en", num: int = 10, gl: str | None = None
    ) -> list[SearchResult]: ...


class SerperProvider:
    name = "serper"

    def search(
        self, query: str, *, lang: str = "en", num: int = 10, gl: str | None = None
    ) -> list[SearchResult]:
        if not settings.SERPER_API_KEY:
            raise SearchNotConfigured("SERPER_API_KEY sozlanmagan.")
        payload = {"q": query, "num": num, "hl": lang, "gl": gl or "uz"}
        with _search_sema:
            with httpx.Client(timeout=settings.HTTP_TIMEOUT_SECONDS) as client:
                response = client.post(
                    "https://google.serper.dev/search",
                    headers={
                        "X-API-KEY": settings.SERPER_API_KEY,
                        "Content-Type": "application/json",
                    },
                    json=payload,
                )
        if response.status_code >= 400:
            raise SearchError(f"Serper HTTP {response.status_code}")
        data = response.json()
        results = []
        for item in data.get("organic") or []:
            url = item.get("link") or ""
            if not url:
                continue
            results.append(
                SearchResult(
                    title=item.get("title") or "",
                    url=url,
                    snippet=item.get("snippet") or "",
                    source=self.name,
                )
            )
        return results


class TavilyProvider:
    name = "tavily"

    def search(
        self, query: str, *, lang: str = "en", num: int = 10, gl: str | None = None
    ) -> list[SearchResult]:
        if not settings.TAVILY_API_KEY:
            raise SearchNotConfigured("TAVILY_API_KEY sozlanmagan.")
        scoped = query
        if gl == "ru" and "site:" not in query:
            scoped = f"{query} site:.ru"
        elif gl == "cn" and "site:" not in query:
            scoped = f"{query} site:.cn"
        with _search_sema:
            with httpx.Client(timeout=settings.HTTP_TIMEOUT_SECONDS) as client:
                response = client.post(
                    "https://api.tavily.com/search",
                    json={
                        "api_key": settings.TAVILY_API_KEY,
                        "query": scoped,
                        "max_results": num,
                    },
                )
        if response.status_code >= 400:
            raise SearchError(f"Tavily HTTP {response.status_code}")
        data = response.json()
        results = []
        for item in data.get("results") or []:
            url = item.get("url") or ""
            if not url:
                continue
            results.append(
                SearchResult(
                    title=item.get("title") or "",
                    url=url,
                    snippet=item.get("content") or item.get("snippet") or "",
                    source=self.name,
                )
            )
        return results


class FallbackSearch:
    def __init__(self) -> None:
        primary = settings.SEARCH_PRIMARY
        if primary == "tavily":
            self.providers = [TavilyProvider(), SerperProvider()]
        else:
            self.providers = [SerperProvider(), TavilyProvider()]

    def search(
        self, query: str, *, lang: str = "en", num: int = 10, gl: str | None = None
    ) -> list[SearchResult]:
        errors: list[str] = []
        configured = False
        for provider in self.providers:
            try:
                results = provider.search(query, lang=lang, num=num, gl=gl)
                configured = True
                return results
            except SearchNotConfigured as exc:
                errors.append(str(exc))
            except Exception as exc:
                configured = True
                logger.warning("Search provider %s failed: %s", provider.name, exc)
                errors.append(str(exc))
        if not configured:
            raise SearchNotConfigured("Qidiruv API kaliti sozlanmagan.")
        raise SearchError("; ".join(errors) or "Qidiruv ishlamadi.")


def get_search() -> FallbackSearch:
    return FallbackSearch()


def search_configured() -> bool:
    return bool(settings.SERPER_API_KEY or settings.TAVILY_API_KEY)
