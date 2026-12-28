"""A request whose body is still on its way is refused once its right is gone.

These fail on the current tree: _forward_json reads the body and then calls
upstream without re-checking that the caller still holds the right to read the
inbox. The grant is taken away before the body is yielded, and the four POST
routes still forward it. The stream route does not change.
"""

from __future__ import annotations

import asyncio
import json

import pytest
from unittest.mock import patch

from test_routes_a2a_bus_inbox import (  # noqa: F401
    _bare,
    _make_agent,
    _mock_bus_post,
    bus_client,
)

_FOUR = [
    ("POST", "/api/a2a/bus/link/claim", {"placement": "w1"}),
    ("POST", "/api/a2a/bus/link/heartbeat", {"generation": 1}),
    ("POST", "/api/a2a/bus/inbox/123/state", {"generation": 1, "attempt": 1, "state": "handled"}),
    ("POST", "/api/a2a/bus/ack", {"message_id": 123}),
]


def _body_for(path):
    """The valid body each route accepts, one per call."""
    if path.endswith("/link/claim"):
        return {"placement": "w1"}
    if path.endswith("/link/heartbeat"):
        return {"generation": 1}
    if path.endswith("/state"):
        return {"generation": 1, "attempt": 1, "state": "handled"}
    return {"message_id": 123}


def _body_taken_away(evt, revoke, cid, body):
    """An async generator that revokes the right BEFORE the bytes arrive."""

    async def gen():
        await evt.wait()
        await revoke(cid, "a2a_receive")
        yield json.dumps(body).encode()

    return gen()


@pytest.mark.asyncio
@pytest.mark.parametrize("method,path,body", _FOUR)
async def test_right_taken_away_before_body_yields_is_403_and_no_upstream_call(bus_client, method, path, body):  # noqa: F811
    """The grant is gone before the last body byte: 403, and taOSmd is never called."""
    cid, token = await _make_agent(bus_client._app)
    evt = asyncio.Event()
    ctx, client = _mock_bus_post({"ok": True})
    with patch("tinyagentos.routes.a2a_bus_inbox.httpx.AsyncClient", return_value=ctx):
        async with _bare(bus_client._app) as bare:
            revoke = bus_client._app.state.agent_grants.revoke_grant
            task = asyncio.ensure_future(
                bare.request(
                    method,
                    path,
                    content=_body_taken_away(evt, revoke, cid, _body_for(path)),
                    headers={"Authorization": f"Bearer {token}"},
                )
            )
            await asyncio.sleep(0)
            evt.set()
            resp = await asyncio.wait_for(task, 15)
    assert resp.status_code == 403, resp.text
    assert resp.json()["detail"] == "the right to read this inbox was taken away"
    assert client.post.call_count == 0


@pytest.mark.asyncio
@pytest.mark.parametrize("method,path,body", _FOUR)
async def test_grant_kept_still_forwards_once(bus_client, method, path, body):  # noqa: F811
    """With the grant still held, the same request forwards exactly once."""
    _cid, token = await _make_agent(bus_client._app)
    ctx, client = _mock_bus_post({"ok": True})
    with patch("tinyagentos.routes.a2a_bus_inbox.httpx.AsyncClient", return_value=ctx):
        async with _bare(bus_client._app) as bare:
            resp = await asyncio.wait_for(
                bare.request(
                    method,
                    path,
                    content=json.dumps(body).encode(),
                    headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json"},
                ),
                15,
            )
    assert resp.status_code == 200, resp.text
    assert client.post.call_count == 1


@pytest.mark.asyncio
async def test_a_body_that_is_not_json_is_still_400(bus_client):  # noqa: F811
    """A non-JSON body is still a 400, before any right re-check."""
    _cid, token = await _make_agent(bus_client._app)
    ctx, client = _mock_bus_post({"ok": True})
    with patch("tinyagentos.routes.a2a_bus_inbox.httpx.AsyncClient", return_value=ctx):
        async with _bare(bus_client._app) as bare:
            resp = await bare.request(
                "POST",
                "/api/a2a/bus/link/claim",
                content=b"not json at all",
                headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json"},
            )
    assert resp.status_code == 400, resp.text
    assert client.post.call_count == 0
