"""A token this controller never signed opens nothing.

The sign-in check hands a bearer token on the agent paths to the route, and the
route verifies it. A route that forgets answers strangers. So: every route that
refuses a request without credentials must also refuse a forged token.
"""

from __future__ import annotations

import asyncio
import base64
import json
import re
import time

import pytest
from httpx import ASGITransport, AsyncClient

from tinyagentos.contacts_store import ContactsStore


def _forged(sub: str) -> str:
    def part(d) -> str:
        return base64.urlsafe_b64encode(json.dumps(d).encode()).rstrip(b"=").decode()

    now = int(time.time())
    body = {"sub": sub, "iss": "taos", "iat": now, "exp": now + 3600, "framework": "x"}
    sig = base64.urlsafe_b64encode(b"\1" * 64).rstrip(b"=").decode()
    return f"{part({'alg': 'EdDSA', 'typ': 'JWT'})}.{part(body)}.{sig}"


def _routes(app):
    for r in app.routes:
        for m in sorted(getattr(r, "methods", None) or ()):
            if m not in ("HEAD", "OPTIONS"):
                yield m, re.sub(r"\{[^}]*\}", "1", r.path)


async def _status(c, method, path, headers=None):
    try:
        r = await asyncio.wait_for(
            c.request(method, path, headers=headers, params={"agent_name": "mira"},
                      json=None if method == "GET" else {}), 5)
    except asyncio.TimeoutError:
        return "open"
    except Exception as exc:  # noqa: BLE001 - a crash past the check is a finding too
        return type(exc).__name__
    return r.status_code


@pytest.mark.asyncio
@pytest.mark.timeout(600)
async def test_a_forged_token_opens_no_route(client, app, tmp_path):
    # these two check keys of their own, so their stores have to answer
    app.state.contacts_store = ContactsStore(tmp_path / "contacts.db")
    for store in (app.state.contacts_store, app.state.agent_model_keys):
        if store._db is None:
            await store.init()
    bad = {}
    seen = 0
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
        for method, path in _routes(app):
            if await _status(c, method, path) != 401:
                continue  # public, or its own credential
            seen += 1
            got = await _status(c, method, path, {"Authorization": f"Bearer {_forged('mira')}"})
            if got not in (401, 403):
                bad[f"{method} {path}"] = got
    assert seen > 300, seen
    assert not bad, "\n".join(f"{v} {k}" for k, v in bad.items())
    await app.state.contacts_store.close()
    await app.state.agent_model_keys.close()


@pytest.mark.asyncio
async def test_a_forged_token_on_a_desktop_path_is_called_invalid(client, app):
    """401 like everywhere else; 403 is for a token we signed that may not steer the desktop."""
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
        for token in (_forged("mira"), "not-a-token"):
            r = await c.post("/api/desktop/command", json={}, headers={"Authorization": f"Bearer {token}"})
            assert r.status_code == 401, (token[:12], r.status_code, r.text)
