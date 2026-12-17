"""Startup guard is plain ASGI middleware, not BaseHTTPMiddleware.

The guard must not wrap every HTTP request in an extra anyio task group.
Before startup completes it returns 503 for non-exempt paths, lets exempt
paths and non-HTTP scopes through, and adds zero wrapping overhead once
_startup_complete is True.
"""

from __future__ import annotations

import pytest
from httpx import ASGITransport, AsyncClient
from starlette.middleware.base import BaseHTTPMiddleware


def _make_app(tmp_path):
    import yaml

    config = {
        "server": {"host": "0.0.0.0", "port": 6969},
        "backends": [],
        "qmd": {"url": "http://localhost:7832"},
        "agents": [],
        "metrics": {"poll_interval": 30, "retention_days": 30},
    }
    config_path = tmp_path / "config.yaml"
    config_path.write_text(yaml.dump(config))
    (tmp_path / ".setup_complete").touch()
    from tinyagentos.app import create_app

    return create_app(data_dir=tmp_path)


def _guard_class(app):
    for middleware in app.user_middleware:
        if middleware.cls.__name__ == "_StartupGuardMiddleware":
            return middleware.cls
    return None


def test_startup_guard_is_plain_asgi_middleware(tmp_path):
    """The registered startup guard must not subclass BaseHTTPMiddleware."""
    app = _make_app(tmp_path)
    guard = _guard_class(app)
    assert guard is not None
    assert not issubclass(guard, BaseHTTPMiddleware)


@pytest.mark.asyncio
async def test_startup_guard_503_exempt_and_passthrough(tmp_path):
    """503 on non-exempt paths before startup, exempt paths allowed,
    pass-through with no 503 once _startup_complete is True."""
    app = _make_app(tmp_path)
    app.state._startup_complete = False
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        resp = await client.get("/api/agents")
        assert resp.status_code == 503
        assert "starting" in resp.json().get("detail", "").lower()
        resp = await client.get("/api/health")
        assert resp.status_code != 503
        resp = await client.get("/static/favicon.ico")
        assert resp.status_code != 503

    app.state._startup_complete = True
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        resp = await client.get("/api/agents")
        assert resp.status_code != 503
