"""The whole device path in one run: pair by QR with both extra rights, get
every agent and coding session, unpair, pair again."""
from __future__ import annotations

import time

import pytest
import pytest_asyncio

from helpers.pair_qr import (
    _BASE,
    _ask,
    _at,
    _owner,
    _proof,
    _scan,
    _secret_of,
    _view,
)

_ADDRESS = "192.168.7.30"
_PLAIN = "http://testserver:6969"
_RIGHTS = ["sessions:read", "tasks:read"]


def _bearer(token):
    return {"Authorization": f"Bearer {token}"}


@pytest_asyncio.fixture
async def install(client, app, monkeypatch):
    """A deployed agent, an outside agent and one coding session."""
    from tinyagentos import device_agents

    await app.state.coding_live_store.init()
    app.state.device_tls_running = lambda: True  # set by the server runner
    if app.state.agent_registry._db is None:
        await app.state.agent_registry.init()
    owner = _owner(app)

    app.state.config.agents = [
        {"name": "deployed-one", "framework": "openclaw", "user_id": owner}
    ]
    rec = await app.state.agent_registry.register(
        framework="claude-code", display_name="seat", handle="seat",
        user_id=owner, origin="external-selfjoin",
    )
    if rec["status"] != "active":
        await app.state.agent_registry.set_status(rec["canonical_id"], "active")

    async def _fetch(since, headers=None):
        return [{"from": rec["canonical_id"], "ts": time.time()}]

    monkeypatch.setattr(device_agents, "_fetch_bus", _fetch)

    made = await client.post(
        "/api/coding-sessions/collector/credentials", json={"machine": "workbench"})
    assert made.status_code == 201, made.text
    made = made.json()
    approved = await client.post(
        f"/api/coding-sessions/collector/credentials/{made['collector_id']}/approve")
    assert approved.status_code == 200, approved.text
    async with _at(app, base=_PLAIN) as collector:
        synced = await collector.post(
            "/api/coding-sessions/collector/sync",
            headers=_bearer(made["credential"]),
            json={"full": True, "sessions": [{
                "instance": "main", "run": "run-a", "id": "1", "tool": "claude",
                "project": "myproject", "state": "working",
                "state_since": "2026-12-22T10:00:00Z",
            }]},
        )
    assert synced.status_code == 200, synced.text
    yield app
    await app.state.coding_live_store.close()


async def _pair(client, device, n):
    """Ask, scan the code on the owner's screen, approve in the dialog."""
    pid = await _ask(device, n)
    view = await _view(client, pid)
    scanned = await _scan(device, pid, _secret_of(view), n)
    assert scanned.status_code == 200, scanned.text
    r = await client.post(
        f"{_BASE}/{pid}/decision", json={"approve": True, "device_rights": _RIGHTS})
    assert r.status_code == 200, r.text
    got = (await device.get(f"{_BASE}/{pid}", headers=_proof(n))).json()
    return got["device"]["device_id"], got["scoped_token"]


async def _everything_arrives(device, token):
    state = await device.get("/api/device/v1/state", headers=_bearer(token))
    assert state.status_code == 200, state.text
    assert sorted(a["name"] for a in state.json()["agents"]) == ["deployed-one", "seat"]
    sessions = await device.get(
        "/api/device/v1/coding-sessions", headers=_bearer(token))
    assert sessions.status_code == 200, sessions.text
    assert len(sessions.json()["sessions"]) == 1
    tasks = await device.get("/api/device/v1/tasks", headers=_bearer(token))
    assert tasks.status_code == 200, tasks.text


@pytest.mark.asyncio
async def test_pair_receive_unpair_pair_again(client, install):
    async with _at(install, address=_ADDRESS) as device:
        first_id, first = await _pair(client, device, 0)
        await _everything_arrives(device, first)

        gone = await device.delete("/api/device/v1/self", headers=_bearer(first))
        assert gone.status_code == 204, gone.text
        for path in ("state", "coding-sessions", "tasks"):
            r = await device.get(f"/api/device/v1/{path}", headers=_bearer(first))
            assert r.status_code == 401, (path, r.text)

        second_id, second = await _pair(client, device, 1)
        assert second_id != first_id and second != first
        await _everything_arrives(device, second)
