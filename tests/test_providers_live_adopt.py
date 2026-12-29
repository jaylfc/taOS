"""tsk-lwi3rw: a model service added or removed while the controller runs must
reach the backend catalog and the fallback list through the real routes,
without a restart.

The gateway reads ``config.backends`` on every request, so it always sees the
live config. The catalog (``BackendCatalog``) and the fallback
(``BackendFallback``) took the list at start-up and never hear of a change made
through ``POST/PATCH/DELETE /api/providers``. These tests drive the real route
handlers against a real catalog + fallback wired onto ``app.state`` the way the
app lifespan wires them, and assert the change lands in both without a restart.

Red-first against the unpatched tree: the routes never call the adopt path, so
the catalog and fallback keep the start-up snapshot.
"""

from __future__ import annotations

import asyncio

import httpx
import pytest

from tinyagentos.backend_fallback import BackendFallback
from tinyagentos.scheduler.backend_catalog import BackendCatalog

pytestmark = pytest.mark.asyncio


@pytest.fixture
def catalog_app(app):
    """Wire a REAL catalog + fallback onto app.state, mirroring the lifespan.

    The probe is a stub that reports every backend healthy, so a backend in the
    live config produces a catalog entry after a probe pass. No poll loop is
    started, so what the catalog shows comes from the routes alone.
    """
    async def _probe_ok(backend: dict) -> dict:
        return {"status": "ok", "models": [{"name": "m1", "id": "m1"}]}

    catalog = BackendCatalog(
        backends=app.state.config.backends,
        probe_fn=_probe_ok,
        interval_seconds=9999.0,
    )
    fallback = BackendFallback(app.state.config.backends, httpx.AsyncClient())
    app.state.backend_catalog = catalog
    app.state.fallback = fallback
    return app


def _catalog_names(catalog) -> set[str]:
    return {entry.name for entry in catalog.backends()}


async def _settled(app) -> None:
    """The background work of the last save is done."""
    await asyncio.wait_for(asyncio.gather(*app.state._background_tasks), 10)


def _fallback_names(fallback) -> set[str]:
    return {b["name"] for b in fallback.backends}


async def test_added_provider_reaches_catalog_and_fallback(catalog_app, client):
    catalog = catalog_app.state.backend_catalog
    fallback = catalog_app.state.fallback

    resp = await client.post(
        "/api/providers",
        json={"name": "live-add", "type": "ollama", "url": "http://localhost:11434", "priority": 1},
    )
    assert resp.status_code == 200, resp.text

    # The config changed (the gateway path); so must the catalog and fallback.
    assert "live-add" in {b["name"] for b in catalog_app.state.config.backends}
    assert "live-add" in _fallback_names(fallback)
    await _settled(catalog_app)
    assert "live-add" in _catalog_names(catalog)


async def test_removed_provider_leaves_catalog_and_fallback(catalog_app, client):
    catalog = catalog_app.state.backend_catalog
    fallback = catalog_app.state.fallback
    await client.post(
        "/api/providers",
        json={"name": "live-del", "type": "ollama", "url": "http://localhost:11435", "priority": 1},
    )
    await _settled(catalog_app)
    assert "live-del" in _catalog_names(catalog)
    assert "live-del" in _fallback_names(fallback)

    resp = await client.delete("/api/providers/live-del")
    assert resp.status_code == 200, resp.text

    assert "live-del" not in _fallback_names(fallback)
    await _settled(catalog_app)
    assert "live-del" not in _catalog_names(catalog)


async def test_address_change_used_by_next_request(catalog_app, client):
    """PATCH a provider's url; the fallback's next pick uses the new address."""
    fallback = catalog_app.state.fallback
    catalog = catalog_app.state.backend_catalog
    await client.post(
        "/api/providers",
        json={"name": "live-repoint", "type": "ollama", "url": "http://old-host:1", "priority": 1},
    )
    await _settled(catalog_app)
    old = next(b for b in fallback.backends if b["name"] == "live-repoint")
    assert old["url"] == "http://old-host:1"

    resp = await client.patch("/api/providers/live-repoint", json={"url": "http://new-host:2"})
    assert resp.status_code == 200, resp.text

    new = next(b for b in fallback.backends if b["name"] == "live-repoint")
    assert new["url"] == "http://new-host:2"
    await _settled(catalog_app)
    entry = next(e for e in catalog.backends() if e.name == "live-repoint")
    assert entry.url == "http://new-host:2"


async def test_disabled_provider_is_disabled_live(catalog_app, client):
    """PATCH enabled=false reaches the catalog and fallback without restart."""
    fallback = catalog_app.state.fallback
    catalog = catalog_app.state.backend_catalog
    await client.post(
        "/api/providers",
        json={"name": "live-off", "type": "ollama", "url": "http://localhost:11436", "priority": 1},
    )
    await _settled(catalog_app)

    resp = await client.patch("/api/providers/live-off", json={"enabled": False})
    assert resp.status_code == 200, resp.text

    await _settled(catalog_app)
    entry = next(e for e in catalog.backends() if e.name == "live-off")
    assert entry.enabled is False
    off = next(b for b in fallback.backends if b["name"] == "live-off")
    assert off.get("enabled") is False


async def test_no_restart_required(catalog_app, client):
    """Control: the same app instance serves add + remove + a later add; the
    catalog and fallback track every change with no re-creation or restart."""
    catalog = catalog_app.state.backend_catalog
    fallback = catalog_app.state.fallback

    await client.post("/api/providers", json={"name": "cycle-a", "type": "ollama", "url": "http://h1:1", "priority": 1})
    await client.post("/api/providers", json={"name": "cycle-b", "type": "ollama", "url": "http://h2:2", "priority": 2})
    await _settled(catalog_app)
    assert {"cycle-a", "cycle-b"} <= _fallback_names(fallback)

    await client.delete("/api/providers/cycle-a")
    await _settled(catalog_app)
    assert "cycle-a" not in _fallback_names(fallback)
    assert "cycle-a" not in _catalog_names(catalog)
    assert "cycle-b" in _fallback_names(fallback)

    await client.post("/api/providers", json={"name": "cycle-c", "type": "ollama", "url": "http://h3:3", "priority": 3})
    await _settled(catalog_app)
    assert "cycle-c" in _fallback_names(fallback)
    assert "cycle-c" in _catalog_names(catalog)


async def test_a_save_does_not_wait_for_a_slow_backend(catalog_app, client):
    catalog = catalog_app.state.backend_catalog
    answer = asyncio.Event()

    async def _slow(backend: dict) -> dict:
        await answer.wait()
        return {"status": "ok", "models": []}

    catalog._probe_fn = _slow
    under_way = asyncio.create_task(catalog.refresh())
    await asyncio.sleep(0)
    resp = await asyncio.wait_for(client.post(
        "/api/providers", json={"name": "beside-slow", "type": "ollama", "url": "http://h4:4", "priority": 1}), 5)
    assert resp.status_code == 200, resp.text
    assert "beside-slow" in _fallback_names(catalog_app.state.fallback)
    gone = await asyncio.wait_for(client.delete("/api/providers/beside-slow"), 5)
    assert gone.status_code == 200, gone.text
    assert not under_way.done()
    answer.set()
    await under_way
    await _settled(catalog_app)
    assert "beside-slow" not in _catalog_names(catalog)


async def test_a_corrected_address_is_tried_at_once(catalog_app, client):
    asked: list[str] = []

    def answer(request: httpx.Request) -> httpx.Response:
        asked.append(request.url.host)
        return httpx.Response(200 if request.url.host == "right.invalid" else 500, json={"ok": True})

    fallback = catalog_app.state.fallback
    fallback.backends = []
    fallback.http_client = httpx.AsyncClient(transport=httpx.MockTransport(answer))
    catalog_app.state.config.backends.clear()
    resp = await client.post(
        "/api/providers", json={"name": "moved", "type": "ollama", "url": "http://wrong.invalid:1", "priority": 1})
    assert resp.status_code == 200, resp.text
    assert await fallback.request("GET", "/x") == (None, None)
    assert await fallback.request("GET", "/x") == (None, None)
    assert asked == ["wrong.invalid"]  # the pause holds while nothing was changed

    resp = await client.patch("/api/providers/moved", json={"url": "http://right.invalid:1"})
    assert resp.status_code == 200, resp.text
    assert await fallback.request("GET", "/x") == ({"ok": True}, "moved")
    await _settled(catalog_app)


async def test_a_late_failure_of_the_old_address_does_not_pause_the_new_one():
    backend = {"name": "moved", "url": "http://wrong.invalid:1", "priority": 1}

    def answer(request: httpx.Request) -> httpx.Response:
        if request.url.host == "right.invalid":
            return httpx.Response(200, json={"ok": True})
        # the save lands while the old address is still being asked
        backend["url"] = "http://right.invalid:1"
        fallback.adopt([backend])
        return httpx.Response(500)

    fallback = BackendFallback([backend], httpx.AsyncClient(transport=httpx.MockTransport(answer)))
    assert await fallback.request("GET", "/x") == (None, None)
    assert await fallback.request("GET", "/x") == ({"ok": True}, "moved")
