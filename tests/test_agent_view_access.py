"""Who may call the agent view, and whose rows a call may touch."""
from __future__ import annotations

import asyncio

import pytest

pytest_plugins = ["agent_view_helpers"]

from agent_view_helpers import (
    _bare,
    _by_id,
    _grant_world,
    _group_id,
    _member_client,
    _owned_world,
    _register_agent,
    _view,
    dump_view_db,
)
from tinyagentos.agent_registry_store import mint_registry_token
from tinyagentos.native_agent_identity import NATIVE_AGENT_ORIGIN


@pytest.mark.asyncio
async def test_tokens_never_succeed_and_change_nothing(view_client):
    app = view_client._app
    world = await _owned_world(view_client)
    cid = world["owner"]
    renamed = await view_client.patch(f"/api/agents/view/agents/{cid}", json={"shown_name": "Kept"})
    assert renamed.status_code == 200, renamed.text
    before = await dump_view_db(app.state.agent_view)
    priv, _pub = app.state.agent_registry_keypair
    device = await app.state.device_store.register(
        user_id=view_client._test_admin_uid, platform="test", scopes=["agents:read"],
    )
    native_id, native_token = await _register_agent(
        app, display_name="Built In", handle="@builtin",
        user_id=view_client._test_admin_uid, origin=NATIVE_AGENT_ORIGIN,
    )
    assert native_id
    tokens = [
        mint_registry_token(cid, priv, user_id="x"),
        device["scoped_token"],
        app.state.auth.mint_agent_local_token("owneragent", cid),
        native_token,
    ]
    calls = (
        ("get", "/api/agents/view", None),
        ("patch", f"/api/agents/view/agents/{cid}", {"shown_name": "Hacked"}),
        ("put", "/api/agents/view/layout", {"revision": 0, "groups": [], "ungrouped": [cid]}),
        ("post", "/api/agents/view/groups", {"name": "Nope"}),
    )
    async with _bare(app) as bare:
        for tok in tokens:
            headers = {"Authorization": f"Bearer {tok}"}
            for method, url, body in calls:
                kwargs = {"headers": headers}
                if body is not None:
                    kwargs["json"] = body
                r = await getattr(bare, method)(url, **kwargs)
                assert r.status_code in (401, 403), (method, r.status_code, r.text)
    assert await dump_view_db(app.state.agent_view) == before


@pytest.mark.asyncio
async def test_session_with_stale_bearer_still_works(view_client):
    headers = {"Authorization": "Bearer taosdev_not-a-real-device-token"}
    r = await view_client.get("/api/agents/view", headers=headers)
    assert r.status_code == 200, r.text
    assert "revision" in r.json()


@pytest.mark.asyncio
async def test_patch_and_delete_view_do_not_change_agent_named_view(view_client):
    app = view_client._app
    cid, token = await _register_agent(
        app, display_name="View Agent", handle="@view", user_id=view_client._test_admin_uid,
    )
    _nid, native = await _register_agent(
        app, display_name="Built In", handle="@builtin2",
        user_id=view_client._test_admin_uid, origin=NATIVE_AGENT_ORIGIN,
    )
    before_row = await app.state.agent_registry.get(cid)
    before_cfg = [dict(a) for a in app.state.config.agents if a.get("name") == "view"]
    assert before_cfg
    async with _bare(app) as bare:
        for tok in (token, native):
            headers = {"Authorization": f"Bearer {tok}"}
            patched = await bare.patch("/api/agents/view", json={"shown_name": "Hacked"}, headers=headers)
            deleted = await bare.delete("/api/agents/view", headers=headers)
            assert patched.status_code != 200, patched.text
            assert deleted.status_code != 200, deleted.text
            assert patched.status_code in (401, 403, 405)
            assert deleted.status_code in (401, 403, 405)
    after_row = await app.state.agent_registry.get(cid)
    after_cfg = [dict(a) for a in app.state.config.agents if a.get("name") == "view"]
    assert after_row["status"] == before_row["status"] == "active"
    assert after_row["display_name"] == before_row["display_name"]
    assert after_cfg == before_cfg


@pytest.mark.asyncio
class TestIsolation:
    async def test_two_people_never_see_or_change_each_other(self, view_client):
        app = view_client._app
        async with await _member_client(app) as member:
            world = await _grant_world(view_client, view_client._test_admin_uid, member._member_uid)
            r = await view_client.patch(
                f"/api/agents/view/agents/{world['owner']}", json={"shown_name": "Owner Renamed"}
            )
            assert r.status_code == 200, r.text
            member_view = await _view(member)
            assert "Owner Renamed" not in str(member_view)
            r2 = await member.patch(
                f"/api/agents/view/agents/{world['member']}", json={"shown_name": "Member Renamed"}
            )
            assert r2.status_code == 200, r2.text
            owner_by_id = _by_id(await _view(view_client))
            assert owner_by_id[world["owner"]]["shown_name"] == "Owner Renamed"
            assert owner_by_id[world["member"]]["shown_name"] == "Member Agent"

    async def test_member_cannot_edit_owner_agent(self, view_client):
        app = view_client._app
        async with await _member_client(app) as member:
            world = await _grant_world(view_client, view_client._test_admin_uid, member._member_uid)
            r = await member.patch(
                f"/api/agents/view/agents/{world['owner']}", json={"shown_name": "Hacked"}
            )
            assert r.status_code in (403, 404), r.text
            assert _by_id(await _view(view_client))[world["owner"]]["shown_name"] == "Owner Agent"

    async def test_groups_and_labels_stay_with_their_person(self, view_client):
        app = view_client._app
        async with await _member_client(app) as member:
            world = await _grant_world(view_client, view_client._test_admin_uid, member._member_uid)
            owner_group = await view_client.post(
                "/api/agents/view/groups", json={"name": "Owners", "agents": [world["owner"]]}
            )
            assert owner_group.status_code == 200, owner_group.text
            owner_label = await view_client.post("/api/agents/view/labels", json={"text": "otag", "colour": "red"})
            assert owner_label.status_code == 200, owner_label.text
            member_group = await member.post(
                "/api/agents/view/groups", json={"name": "Members", "agents": [world["member"]]}
            )
            assert member_group.status_code == 200, member_group.text
            member_label = await member.post("/api/agents/view/labels", json={"text": "mtag", "colour": "blue"})
            assert member_label.status_code == 200, member_label.text
            owner_view = await _view(view_client)
            member_view = await _view(member)
            assert [g["name"] for g in owner_view["groups"]] == ["Owners"]
            assert [g["name"] for g in member_view["groups"]] == ["Members"]
            assert [l["text"] for l in owner_view["labels"]] == ["otag"]
            assert [l["text"] for l in member_view["labels"]] == ["mtag"]


@pytest.mark.asyncio
async def test_missing_or_foreign_group_and_label_are_404(view_client):
    app = view_client._app
    from tinyagentos.events.bus import EventBus

    if getattr(app.state, "event_bus", None) is None:
        app.state.event_bus = EventBus()
    bus = app.state.event_bus
    owner = view_client._test_admin_uid
    async with await _member_client(app) as member:
        world = await _grant_world(view_client, owner, member._member_uid)
        made_g = await member.post("/api/agents/view/groups", json={"name": "Theirs"})
        made_l = await member.post("/api/agents/view/labels", json={"text": "theirs"})
        assert made_g.status_code == 200 and made_l.status_code == 200
        foreign_g = _group_id(made_g.json(), "Theirs")
        foreign_l = made_l.json()["labels"][0]["id"]
        before = await dump_view_db(app.state.agent_view)
        queue = await bus.subscribe(f"user:{owner}")
        calls = [
            view_client.patch(f"/api/agents/view/groups/{foreign_g}", json={"name": "Stolen"}),
            view_client.delete(f"/api/agents/view/groups/{foreign_g}"),
            view_client.patch("/api/agents/view/groups/999999", json={"name": "Missing"}),
            view_client.delete("/api/agents/view/groups/999999"),
            view_client.patch(f"/api/agents/view/labels/{foreign_l}", json={"text": "stolen"}),
            view_client.delete(f"/api/agents/view/labels/{foreign_l}"),
            view_client.patch("/api/agents/view/labels/999999", json={"text": "missing"}),
            view_client.delete("/api/agents/view/labels/999999"),
            view_client.patch(
                f"/api/agents/view/agents/{world['owner']}", json={"labels": [foreign_l]}
            ),
            view_client.patch(
                f"/api/agents/view/agents/{world['owner']}", json={"labels": [999999]}
            ),
            # An id SQLite cannot hold is a missing one too, not a server error.
            view_client.patch(f"/api/agents/view/groups/{2**63}", json={"name": "Missing"}),
            view_client.delete(f"/api/agents/view/groups/{2**63}"),
            view_client.patch(f"/api/agents/view/labels/{2**63}", json={"text": "missing"}),
            view_client.delete(f"/api/agents/view/labels/{2**63}"),
            view_client.patch(
                f"/api/agents/view/agents/{world['owner']}", json={"labels": [2**63]}
            ),
        ]
        for call in calls:
            r = await call
            assert r.status_code == 404, r.text
        assert await dump_view_db(app.state.agent_view) == before
        got = []
        for _ in range(5):
            try:
                ev = await asyncio.wait_for(queue.get(), timeout=0.1)
            except asyncio.TimeoutError:
                break
            if ev.kind == "agents.view.changed":
                got.append(ev)
        assert got == []
        await bus.unsubscribe(f"user:{owner}", queue)


@pytest.mark.asyncio
async def test_event_published_to_owner_only(view_client):
    from tinyagentos.events.bus import EventBus

    app = view_client._app
    if getattr(app.state, "event_bus", None) is None:
        app.state.event_bus = EventBus()
    bus = app.state.event_bus
    async with await _member_client(app) as member:
        member_uid = member._member_uid
        world = await _grant_world(view_client, view_client._test_admin_uid, member_uid)
        owner = view_client._test_admin_uid
        owner_q = await bus.subscribe(f"user:{owner}")
        member_q = await bus.subscribe(f"user:{member_uid}")
        r = await view_client.patch(
            f"/api/agents/view/agents/{world['owner']}", json={"colour": "green"}
        )
        assert r.status_code == 200
        got_owner, got_member = [], []
        for _ in range(20):
            try:
                ev = await asyncio.wait_for(owner_q.get(), timeout=2)
            except asyncio.TimeoutError:
                break
            if ev.kind == "agents.view.changed":
                got_owner.append(ev)
        for _ in range(20):
            try:
                ev = await asyncio.wait_for(member_q.get(), timeout=0.2)
            except asyncio.TimeoutError:
                break
            if ev.kind == "agents.view.changed":
                got_member.append(ev)
        assert len(got_owner) == 1, got_owner
        assert got_owner[0].payload["revision"] == r.json()["revision"]
        assert got_member == []
        await bus.unsubscribe(f"user:{owner}", owner_q)
        await bus.unsubscribe(f"user:{member_uid}", member_q)
