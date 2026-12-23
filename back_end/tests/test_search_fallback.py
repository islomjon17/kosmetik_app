import pytest

from apps.pipeline.services.search_providers import FallbackSearch, SearchError, SerperProvider, TavilyProvider


def test_search_falls_back_on_primary_error(monkeypatch, settings):
    settings.SEARCH_PRIMARY = "serper"
    settings.SERPER_API_KEY = "x"
    settings.TAVILY_API_KEY = "y"

    def boom(self, query, *, lang="en", num=10, gl=None):
        raise SearchError("429")

    def ok(self, query, *, lang="en", num=10, gl=None):
        from apps.pipeline.services.schemas import SearchResult

        return [SearchResult(title="CeraVe", url="https://incidecoder.com/x", snippet="", source="tavily")]

    monkeypatch.setattr(SerperProvider, "search", boom)
    monkeypatch.setattr(TavilyProvider, "search", ok)
    results = FallbackSearch().search("CeraVe")
    assert results[0].source == "tavily"
