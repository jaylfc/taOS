"""Agent registry events reach only the people allowed to see that agent.

Drives the real start-up wiring (app lifespan), the real admin lifecycle route
and both real SSE route handlers, with an admin and two ordinary members.
User B must receive nothing about user A's agent, live or from the replay
buffer on reconnect.
"""
import asyncio
import json
from types import SimpleNamespace
from unittest.mock import patch

import pytest
from httpx import ASGITransport, AsyncClient

from taos_test_csrf import csrf_event_hooks
from tinyagentos.app import create_app
from tinyagentos.events.bus import SystemEvent
from tinyagentos.routes.event_stream import events_stream
from tinyagentos.routes.os_events import os_events

MARKER = "test.marker"


def _member(auth, name: str) -> str:
    code = auth.add_user_invite(name, "admin")
    return auth.complete_invite(name, code, name, f"{name}@example.com", "password-1234")["id"]


async def _open(app, route, user_id: str):
    async def _connected():
        return False

    request = SimpleNamespace(
        app=app,
        state=SimpleNamespace(user_id=user_id),
        query_params={},
        is_disconnected=_connected,
    )
    return (await route(request)).body_iterator


async def _drain(app, stream, user_id: str) -> list[dict]:
    """Every frame queued for *stream*, up to the markers on both its channels."""
    mine = set()
    for channel in (f"user:{user_id}", "broadcast"):
        marker = SystemEvent(kind=MARKER, source="test", targets=[channel], payload={})
        mine.add(marker.trace_id)
        await app.state.event_bus.publish_to(channel, marker)
    frames = []
    while mine:
        chunk = await asyncio.wait_for(anext(stream), timeout=5.0)
        for line in chunk.splitlines():
            if not line.startswith("data: "):
                continue
            frame = json.loads(line[len("data: "):])
            if (frame.get("type") or frame.get("kind")) == MARKER:
                mine.discard(frame["id"])
            else:
                frames.append(frame)
    return frames


def _kinds(frames: list[dict]) -> list[str]:
    return [f.get("type") or f.get("kind") for f in frames]


@pytest.mark.asyncio
@pytest.mark.parametrize("route", [events_stream, os_events], ids=["events_stream", "os_events"])
async def test_only_owner_and_admin_hear_about_an_agent(tmp_data_dir, route):
    app = create_app(data_dir=tmp_data_dir)
    async with app.router.lifespan_context(app):
        auth = app.state.auth
        admin = auth.setup_user("admin", "Admin", "admin@example.com", "password-1234")["id"]
        alice, bob = _member(auth, "alice"), _member(auth, "bob")
        store = app.state.agent_registry
        users = (admin, alice, bob)
        live = {u: await _open(app, route, u) for u in users}
        # Start every generator so its subscriptions exist before the mutations.
        for u in users:
            await _drain(app, live[u], u)

        row = await store.register(framework="openclaw", display_name="Alice Helper", user_id=alice)
        cid = row["canonical_id"]
        async with AsyncClient(
            transport=ASGITransport(app=app),
            base_url="http://test",
            cookies={"taos_session": auth.create_session(user_id=admin)},
            event_hooks=csrf_event_hooks(),
        ) as client:
            resp = await client.post(f"/api/agents/registry/{cid}/suspend")
        assert resp.status_code == 200, resp.text
        assert await store.revert_activation(cid) is False  # suspended: no change, no event
        await store.delete(cid)
        adopted = "adopted-20260101-000000"
        await store.adopt(
            canonical_id=adopted, framework="openclaw",
            created_ts="2026-01-01T00:00:00+00:00", user_id=alice,
        )
        await store.set_status(adopted, "suspended")
        await store.set_status(adopted, "active")
        assert await store.revert_activation(adopted) is True

        expected = [
            "agent.created", "agent.status_changed", "agent.deleted",
            "agent.created", "agent.status_changed", "agent.status_changed",
            "agent.status_changed",
        ]
        reconnect = {u: await _open(app, route, u) for u in users}
        for label, streams in (("live", live), ("reconnect", reconnect)):
            seen = {u: await _drain(app, streams[u], u) for u in users}
            agent_frames = {
                u: [f for f in seen[u] if str(f.get("type") or f.get("kind")).startswith("agent.")]
                for u in users
            }
            assert agent_frames[bob] == [], f"{label}: user B heard about user A's agent"
            assert _kinds(agent_frames[alice]) == expected, label
            assert _kinds(agent_frames[admin]) == expected, label
            # The frame says "refetch" and nothing else.
            for u in (alice, admin):
                assert [f.get("payload", {}) for f in agent_frames[u]] == [{}] * len(expected), label
        for stream in (*live.values(), *reconnect.values()):
            await stream.aclose()


@pytest.mark.asyncio
async def test_deploy_announces_again_once_the_agent_is_listed(tmp_data_dir):
    """``register`` fires before the deploy adds the config entry that
    ``GET /api/agents`` reads, so a later frame must follow the entry."""
    async def _fake_deploy(req):
        return {"success": False, "error": "no container in tests", "steps": []}

    app = create_app(data_dir=tmp_data_dir)
    async with app.router.lifespan_context(app):
        auth = app.state.auth
        admin = auth.setup_user("admin", "Admin", "admin@example.com", "password-1234")["id"]
        bus = app.state.event_bus
        listed_at_publish = []
        publish_to = bus.publish_to

        async def _spy(channel, event):
            if event.kind == "agent.created" and channel == f"user:{admin}":
                listed_at_publish.append(
                    any(a["name"] == "deployed-one" for a in app.state.config.agents)
                )
            await publish_to(channel, event)

        bus.publish_to = _spy
        with patch("tinyagentos.deployer.deploy_agent", _fake_deploy):
            async with AsyncClient(
                transport=ASGITransport(app=app),
                base_url="http://test",
                cookies={"taos_session": auth.create_session(user_id=admin)},
                event_hooks=csrf_event_hooks(),
            ) as client:
                resp = await client.post(
                    "/api/agents/deploy", json={"name": "deployed-one", "framework": "none"}
                )
        assert resp.status_code == 200, resp.text
        assert listed_at_publish == [False, True]
