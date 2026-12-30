"""Who may use the session catalog, and what its answers may carry."""

from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient

from taos_test_csrf import csrf_event_hooks

ROUTES = [
    ("GET", "/api/memory/catalog/stats"),
    ("GET", "/api/memory/catalog/date/2026-01-01"),
    ("GET", "/api/memory/catalog/range?start=2026-01-01&end=2026-01-02"),
    ("GET", "/api/memory/catalog/search?q=plan"),
    ("GET", "/api/memory/catalog/session/1"),
    ("GET", "/api/memory/catalog/session/1/context"),
    ("GET", "/api/memory/catalog/recent"),
    ("POST", "/api/memory/catalog/index"),
    ("POST", "/api/memory/catalog/rebuild"),
]
HOST_PATH = "/srv/taos/data/archive/2026/01/01.jsonl"
ROW = {"id": 1, "topic": "plan", "archive_file": HOST_PATH, "split_file": HOST_PATH}


@pytest_asyncio.fixture
async def member(client):
    """A signed-in person of the house who is not an admin."""
    app = client._transport.app
    auth = app.state.auth
    code = auth.add_user_invite("sam", "admin")
    auth.complete_invite("sam", code, "Sam", "sam@example.test", "a-long-password-1")
    uid = auth.find_user("sam")["id"]
    token = auth.create_session(user_id=uid, long_lived=True)
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test",
        cookies={"taos_session": token}, event_hooks=csrf_event_hooks(),
    ) as c:
        yield c


@pytest.fixture
def catalog(client, monkeypatch):
    cat = MagicMock()
    for name in ("lookup_date", "lookup_range", "search_topic", "recent"):
        setattr(cat, name, AsyncMock(return_value=[dict(ROW)]))
    cat.get_session = AsyncMock(return_value=dict(ROW))
    cat.get_session_context = AsyncMock(return_value={"session": dict(ROW), "lines": ["hello"]})
    cat.stats = AsyncMock(return_value={"total_sessions": 1})
    client._transport.app.state.session_catalog = cat
    pipeline = MagicMock()
    pipeline.init = pipeline.close = AsyncMock()
    day = {"date": "2026-01-01", "split": {"sessions_created": 1, "split_files": [HOST_PATH]}}
    pipeline.index_yesterday = AsyncMock(return_value=day)
    pipeline.rebuild = AsyncMock(return_value=[day])
    monkeypatch.setattr("tinyagentos.routes.catalog.CatalogPipeline", lambda **kw: pipeline)
    cat.pipeline = pipeline
    return cat


async def _call(who, method, url):
    return await who.request(method, url, json={} if method == "POST" else None)


@pytest.mark.asyncio
@pytest.mark.parametrize("method,url", ROUTES)
async def test_a_member_is_refused(member, catalog, method, url):
    resp = await _call(member, method, url)
    assert resp.status_code == 403
    assert "plan" not in resp.text
    catalog.pipeline.index_yesterday.assert_not_awaited()
    catalog.pipeline.rebuild.assert_not_awaited()


@pytest.mark.asyncio
@pytest.mark.parametrize("method,url", ROUTES)
async def test_an_admin_gets_an_answer_without_host_paths(client, catalog, method, url):
    resp = await _call(client, method, url)
    assert resp.status_code == 200
    assert "/srv/taos" not in resp.text


@pytest.mark.asyncio
async def test_a_failed_read_does_not_quote_the_exception(client, catalog):
    catalog.stats = AsyncMock(side_effect=OSError(f"unable to open {HOST_PATH}"))
    resp = await client.get("/api/memory/catalog/stats")
    assert resp.status_code == 500
    assert "/srv/taos" not in resp.text
    assert resp.json()["error"]
