import pytest
from unittest.mock import MagicMock

from fastapi import HTTPException


class TestGlobalSearch:
    @pytest.mark.asyncio
    async def test_search_agents(self, client):
        resp = await client.get("/api/search?q=test")
        assert resp.status_code == 200
        data = resp.json()
        assert "results" in data
        assert "query" in data
        # Should find "test-agent" from config
        agent_results = [r for r in data["results"] if r["type"] == "agent"]
        assert len(agent_results) >= 1
        assert agent_results[0]["title"] == "test-agent"

    @pytest.mark.asyncio
    async def test_search_apps(self, client):
        resp = await client.get("/api/search?q=smol")
        assert resp.status_code == 200
        data = resp.json()
        app_results = [r for r in data["results"] if r["type"] == "app"]
        assert len(app_results) >= 1

    @pytest.mark.asyncio
    async def test_search_empty_query(self, client):
        resp = await client.get("/api/search?q=")
        assert resp.status_code == 200
        assert resp.json()["results"] == []

    @pytest.mark.asyncio
    async def test_search_short_query(self, client):
        resp = await client.get("/api/search?q=a")
        assert resp.status_code == 200
        assert resp.json()["results"] == []

    @pytest.mark.asyncio
    async def test_search_no_matches(self, client):
        resp = await client.get("/api/search?q=zzzznonexistent")
        assert resp.status_code == 200
        assert len(resp.json()["results"]) == 0


class TestUnifiedSearchMessagesFiles:
    """taOS #140 (tsk-lzlusg): /api/search/messages + /api/search/files."""

    @pytest.mark.asyncio
    async def test_messages_search_short_query_empty(self, client):
        resp = await client.get("/api/search/messages?q=a")
        assert resp.status_code == 200
        assert resp.json() == {"results": [], "query": "a"}

    @pytest.mark.asyncio
    async def test_messages_search_finds_message(self, client, app):
        from unittest.mock import AsyncMock, MagicMock
        chats = MagicMock()
        chats.list_channels = AsyncMock(return_value=[{"id": "c1", "name": "dev"}])
        chats.search = AsyncMock(return_value=[
            {"id": "m1", "content": "the report is ready", "channel_id": "c1"},
        ])
        app.state.chat_messages = chats
        app.state.chat_channels = MagicMock()
        app.state.chat_channels.list_channels = AsyncMock(
            return_value=[{"id": "c1", "name": "dev"}],
        )
        app.state.chat_messages.search = chats.search
        resp = await client.get("/api/search/messages?q=report")
        assert resp.status_code == 200
        results = resp.json()["results"]
        assert any(m.get("content") == "the report is ready" for m in results)

    @pytest.mark.asyncio
    async def test_files_search_short_query_empty(self, client):
        resp = await client.get("/api/search/files?q=a")
        assert resp.status_code == 200
        assert resp.json() == {"results": [], "query": "a"}

    @pytest.mark.asyncio
    async def test_files_search_finds_item_by_title(self, client, app):
        from unittest.mock import AsyncMock, MagicMock
        lib = MagicMock()
        lib.list_items = AsyncMock(return_value=[
            {"id": "f1", "title": "Quarterly Report", "kind": "file"},
            {"id": "f2", "title": "Unrelated Notes", "kind": "file"},
        ])
        app.state.library_store = lib
        resp = await client.get("/api/search/files?q=quarterly")
        assert resp.status_code == 200
        results = resp.json()["results"]
        assert any(it.get("title") == "Quarterly Report" for it in results)
        assert not any(it.get("title") == "Unrelated Notes" for it in results)

    @pytest.mark.asyncio
    async def test_messages_search_401_without_user_id(self, app):
        """Route-level fail-closed: no user_id on the request -> 401, never anon.

        The auth guard middleware usually 401s before the route, but the
        endpoint must not silently fall back to the "anon" member if it is
        ever reached without an identity (lead review of #4811).
        """
        from starlette.requests import Request
        from tinyagentos.routes.search import search_messages

        class _State:
            chat_messages = MagicMock()
            chat_channels = MagicMock()

        class _App:
            state = _State()

        req = Request({
            "type": "http", "method": "GET", "path": "/api/search/messages",
            "headers": [], "query_string": b"", "app": _App(), "state": {},
        })
        with pytest.raises(HTTPException) as exc:
            await search_messages(req, q="report")
        assert exc.value.status_code == 401

    @pytest.mark.asyncio
    async def test_files_search_401_without_user_id(self, app):
        """Route-level fail-closed for /api/search/files (lead review of #4811)."""
        from starlette.requests import Request
        from tinyagentos.routes.search import search_files

        class _State:
            library_store = MagicMock()

        class _App:
            state = _State()

        req = Request({
            "type": "http", "method": "GET", "path": "/api/search/files",
            "headers": [], "query_string": b"", "app": _App(), "state": {},
        })
        with pytest.raises(HTTPException) as exc:
            await search_files(req, q="report")
        assert exc.value.status_code == 401
