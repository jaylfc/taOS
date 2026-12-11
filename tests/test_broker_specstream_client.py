"""Tests for the SpecStream search/extract client (respx-mocked)."""

from __future__ import annotations

import json

import pytest
import respx
from httpx import Response

from tinyagentos.broker.clients.specstream import (
    SPECSTREAM_EXTRACT_URL,
    SPECSTREAM_SEARCH_URL,
    specstream_extract,
    specstream_search,
)
from tinyagentos.broker.providers import get_provider


def test_provider_registered_with_bearer_auth():
    p = get_provider("specstream")
    assert p is not None
    assert p.kind == "mcp"
    assert p.base_url == "https://api.specstream.ai"
    assert p.auth_style == "bearer"
    assert p.secret_ref == "SPECSTREAM_API_KEY"
    assert p.default_scopes == ["search", "extract"]


@pytest.mark.asyncio
class TestSpecStreamClient:
    @respx.mock
    async def test_search_sends_bearer_and_params(self):
        source = {
            "url": "https://example.com",
            "title": "t",
            "snippet": "s",
            "published": "2026-01-02",
        }
        route = respx.get(SPECSTREAM_SEARCH_URL).mock(
            return_value=Response(200, json={"data": {"sources": [source]}})
        )
        results = await specstream_search("secret-key", "hello", num_results=3)
        assert results == [source]
        req = route.calls[0].request
        assert req.headers["Authorization"] == "Bearer secret-key"
        assert req.url.params["q"] == "hello"
        assert req.url.params["num"] == "3"
        assert "speed" not in req.url.params
        assert "secret-key" not in str(req.url)

    @respx.mock
    async def test_search_fast_sets_speed(self):
        route = respx.get(SPECSTREAM_SEARCH_URL).mock(
            return_value=Response(200, json={"data": {"sources": []}})
        )
        assert await specstream_search("key", "hello", fast=True) == []
        assert route.calls[0].request.url.params["speed"] == "fast"

    @respx.mock
    async def test_search_non_200_raises_with_status(self):
        respx.get(SPECSTREAM_SEARCH_URL).mock(return_value=Response(401, text="invalid_token"))
        with pytest.raises(RuntimeError, match="401"):
            await specstream_search("key", "q")

    @respx.mock
    async def test_search_empty_key_raises_without_http_call(self):
        with pytest.raises(RuntimeError, match="SpecStream API key not set"):
            await specstream_search("", "hello")
        assert len(respx.calls) == 0

    @respx.mock
    async def test_extract_posts_url_and_max_chars(self):
        page = {
            "url": "https://example.com",
            "status": "ok",
            "title": "Example",
            "text": "# Hi",
            "published": None,
        }
        route = respx.post(SPECSTREAM_EXTRACT_URL).mock(
            return_value=Response(200, json={"data": {"results": [page]}})
        )
        result = await specstream_extract("key", "https://example.com", max_chars=500)
        assert result == page
        req = route.calls[0].request
        assert req.headers["Authorization"] == "Bearer key"
        assert json.loads(req.content) == {
            "urls": ["https://example.com"],
            "format": "markdown",
            "max_chars": 500,
        }
        assert "key" not in str(req.url.params)

    @respx.mock
    async def test_extract_returns_page_status_when_not_ok(self):
        page = {"url": "https://example.com", "status": "blocked", "title": None, "text": "", "published": None}
        respx.post(SPECSTREAM_EXTRACT_URL).mock(
            return_value=Response(200, json={"data": {"results": [page]}})
        )
        result = await specstream_extract("key", "https://example.com")
        assert result["status"] == "blocked"

    @respx.mock
    async def test_extract_non_200_raises(self):
        respx.post(SPECSTREAM_EXTRACT_URL).mock(return_value=Response(402, text="insufficient_balance"))
        with pytest.raises(RuntimeError, match="402"):
            await specstream_extract("key", "https://example.com")

    @respx.mock
    async def test_extract_no_results_raises(self):
        respx.post(SPECSTREAM_EXTRACT_URL).mock(
            return_value=Response(200, json={"data": {"results": []}})
        )
        with pytest.raises(RuntimeError, match="no result"):
            await specstream_extract("key", "https://example.com")

    @respx.mock
    async def test_extract_empty_key_raises_without_http_call(self):
        with pytest.raises(RuntimeError, match="SpecStream API key not set"):
            await specstream_extract("", "https://example.com")
        assert len(respx.calls) == 0
