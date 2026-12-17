"""The GitHub routes act with this install's own credentials (the stored
token, the GitHub App installation and the host's ``gh auth token``). Only an
admin (or the host local token) may use them; a plain member is refused with
403 before any of them is read, through the real AuthMiddleware.
"""
from __future__ import annotations

from unittest.mock import AsyncMock, patch

import pytest
from httpx import ASGITransport, AsyncClient


async def _member_client(app) -> AsyncClient:
    auth_mgr = app.state.auth
    code = auth_mgr.add_user_invite("member", "admin")
    auth_mgr.complete_invite("member", code, "Test Member", "", "memberpass123")
    member = auth_mgr.find_user("member")
    token = auth_mgr.create_session(user_id=member["id"], long_lived=True)
    return AsyncClient(
        transport=ASGITransport(app=app),
        base_url="http://test",
        cookies={"taos_session": token},
    )


class _HostCredentialSpy:
    """Records every attempt to read a host GitHub credential."""

    def __init__(self, app, monkeypatch):
        self.spawned: list[tuple] = []
        self.secret_reads: list[str] = []
        real_get = app.state.secrets.get

        async def _get(name, *a, **k):
            self.secret_reads.append(name)
            return await real_get(name, *a, **k)

        async def _spawn(*args, **kwargs):
            self.spawned.append(args)
            raise FileNotFoundError("gh blocked in tests")

        monkeypatch.setattr(app.state.secrets, "get", _get)
        monkeypatch.setattr(
            "tinyagentos.routes.github.asyncio.create_subprocess_exec", _spawn
        )


_ROUTES = [
    "/api/github/auth/status",
    "/api/github/starred",
    "/api/github/notifications",
    "/api/github/repo/octo/demo",
    "/api/github/repo/octo/demo/issues",
    "/api/github/repo/octo/demo/issues/1",
    "/api/github/repo/octo/demo/releases",
]


@pytest.mark.asyncio
@pytest.mark.parametrize("path", _ROUTES)
async def test_member_request_never_reaches_host_credentials(client, app, monkeypatch, path):
    spy = _HostCredentialSpy(app, monkeypatch)
    member = await _member_client(app)
    try:
        resp = await member.get(path)
    finally:
        await member.aclose()
    assert resp.status_code == 403, resp.text
    assert "admin" in resp.text.lower()
    assert spy.spawned == []
    assert "github_token" not in spy.secret_reads
    assert "github-app-private-key" not in spy.secret_reads


@pytest.mark.asyncio
async def test_admin_request_still_uses_install_credentials(client, app, monkeypatch):
    spy = _HostCredentialSpy(app, monkeypatch)
    resp = await client.get("/api/github/auth/status")
    assert resp.status_code == 200, resp.text
    assert "github_token" in spy.secret_reads
    # No stored token in a fresh install, so the gh fallback is tried for the admin.
    assert len(spy.spawned) == 1
