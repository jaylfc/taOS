# ruff: noqa: F811  (pytest fixtures imported from guard_support)
"""The archive holds everyone's messages: administrator only, reads and writes."""
from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock

import pytest

from guard_support import _clients, outsiders, w  # noqa: F401

pytestmark = pytest.mark.asyncio

CALLS = [
    ("get", "/api/archive/events", None),
    ("get", "/api/archive/events/1", None),
    ("get", "/api/archive/stats", None),
    ("get", "/api/archive/daily", None),
    ("get", "/api/archive/export/2026-01-02", None),
    ("get", "/api/archive/tracking", None),
    ("post", "/api/archive/tracking", {"enabled": False}),
    ("post", "/api/archive/record", {"event_type": "note"}),
    ("post", "/api/archive/compress", None),
]


def _archive(app):
    store = MagicMock()
    store.user_tracking_enabled = True
    for name in ("query", "export_day"):
        setattr(store, name, AsyncMock(return_value=[{"summary": "PRIVATE-LINE"}]))
    for name in ("get_event", "stats", "daily_summary"):
        setattr(store, name, AsyncMock(return_value={"summary": "PRIVATE-LINE"}))
    store.record = AsyncMock(return_value=1)
    store.compress_old_files = AsyncMock(return_value=0)
    store.set_user_tracking = AsyncMock()
    app.state.archive = store
    return store


async def _call(client, method, url, body):
    kwargs = {"json": body} if body is not None else {}
    return await getattr(client, method)(url, **kwargs)


async def test_only_an_administrator_reaches_the_archive(w):
    store = _archive(w["app"])
    for who, client in outsiders(w).items():
        for method, url, body in CALLS:
            r = await _call(client, method, url, body)
            assert r.status_code in (401, 403), f"{who} {method} {url}: {r.status_code} {r.text}"
            assert "PRIVATE-LINE" not in r.text
    assert store.method_calls == []


@pytest.mark.parametrize("who", ["admin", "host"])
async def test_the_administrator_still_uses_the_archive(w, who):
    _archive(w["app"])
    client = _clients(w)[who]
    for method, url, body in CALLS:
        r = await _call(client, method, url, body)
        assert r.status_code == 200, f"{method} {url}: {r.status_code} {r.text}"


async def test_an_export_date_is_a_date(w):
    store = _archive(w["app"])
    for bad in ("..", "2026-13-01", "2026-1-2", "x"):
        r = await _clients(w)["admin"].get(f"/api/archive/export/{bad.replace('..', '%2E%2E')}")
        assert r.status_code in (400, 404), f"{bad}: {r.status_code}"
    store.export_day.assert_not_called()
