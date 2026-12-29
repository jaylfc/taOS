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
    started; tests call ``refresh()`` explicitly to keep it deterministic.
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


def _fallback_names(fallback) -> set[str]:
    return {b["name"] for b in fallback.backends}


async def test_added_provider_reaches_catalog_and_fallback(catalog_app, client):
    catalog = catalog_app.state.backend_catalog
    fallback = catalog_app.state.fallback
    await catalog.refresh()

    resp = await client.post(
        "/api/providers",
        json={"name": "live-add", "type": "ollama", "url": "http://localhost:11434", "priority": 1},
    )
    assert resp.status_code == 200, resp.text

    # The config changed (the gateway path); so must the catalog and fallback.
    assert "live-add" in {b["name"] for b in catalog_app.state.config.backends}
    assert "live-add" in _fallback_names(fallback)
    await catalog.refresh()
    assert "live-add" in _catalog_names(catalog)


async def test_removed_provider_leaves_catalog_and_fallback(catalog_app, client):
    catalog = catalog_app.state.backend_catalog
    fallback = catalog_app.state.fallback
    await client.post(
        "/api/providers",
        json={"name": "live-del", "type": "ollama", "url": "http://localhost:11435", "priority": 1},
    )
    await catalog.refresh()
    assert "live-del" in _catalog_names(catalog)
    assert "live-del" in _fallback_names(fallback)

    resp = await client.delete("/api/providers/live-del")
    assert resp.status_code == 200, resp.text

    assert "live-del" not in _fallback_names(fallback)
    await catalog.refresh()
    assert "live-del" not in _catalog_names(catalog)


async def test_address_change_used_by_next_request(catalog_app, client):
    """PATCH a provider's url; the fallback's next pick uses the new address."""
    fallback = catalog_app.state.fallback
    catalog = catalog_app.state.backend_catalog
    await client.post(
        "/api/providers",
        json={"name": "live-repoint", "type": "ollama", "url": "http://old-host:1", "priority": 1},
    )
    await catalog.refresh()
    old = next(b for b in fallback.backends if b["name"] == "live-repoint")
    assert old["url"] == "http://old-host:1"

    resp = await client.patch("/api/providers/live-repoint", json={"url": "http://new-host:2"})
    assert resp.status_code == 200, resp.text

    new = next(b for b in fallback.backends if b["name"] == "live-repoint")
    assert new["url"] == "http://new-host:2"
    await catalog.refresh()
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
    await catalog.refresh()

    resp = await client.patch("/api/providers/live-off", json={"enabled": False})
    assert resp.status_code == 200, resp.text

    await catalog.refresh()
    entry = next(e for e in catalog.backends() if e.name == "live-off")
    assert entry.enabled is False
    off = next(b for b in fallback.backends if b["name"] == "live-off")
    assert off.get("enabled") is False


async def test_no_restart_required(catalog_app, client):
    """Control: the same app instance serves add + remove + a later add; the
    catalog and fallback track every change with no re-creation or restart."""
    catalog = catalog_app.state.backend_catalog
    fallback = catalog_app.state.fallback
    await catalog.refresh()

    await client.post("/api/providers", json={"name": "cycle-a", "type": "ollama", "url": "http://h1:1", "priority": 1})
    await client.post("/api/providers", json={"name": "cycle-b", "type": "ollama", "url": "http://h2:2", "priority": 2})
    await catalog.refresh()
    assert {"cycle-a", "cycle-b"} <= _fallback_names(fallback)

    await client.delete("/api/providers/cycle-a")
    await catalog.refresh()
    assert "cycle-a" not in _fallback_names(fallback)
    assert "cycle-a" not in _catalog_names(catalog)
    assert "cycle-b" in _fallback_names(fallback)

    await client.post("/api/providers", json={"name": "cycle-c", "type": "ollama", "url": "http://h3:3", "priority": 3})
    await catalog.refresh()
    assert "cycle-c" in _fallback_names(fallback)
    assert "cycle-c" in _catalog_names(catalog)
