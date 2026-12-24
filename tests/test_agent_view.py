"""Red-first tests for the per-person agent view (tsk-ply434).

Covers: two people never see or change each other's view; agent/device/local
tokens get 403; stale revision 409 changes nothing; a mid-call layout error
leaves the old layout; deleting a group keeps its agents; unnamed agents keep
their place; name/label/colour rules; deleting a label leaves the agents; the
registry row, handle and grants are byte-identical before and after; a restart
keeps the view; /api/agents/view is not swallowed by /api/agents/{name}.
"""
from __future__ import annotations

import copy
import json

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient
from taos_test_csrf import csrf_event_hooks

from tinyagentos.agent_registry_store import mint_registry_token


# ---------------------------------------------------------------------------
# Fixtures / helpers
# ---------------------------------------------------------------------------

@pytest_asyncio.fixture
async def view_client(app, tmp_data_dir):
    """Admin session client with the agent view store initialised."""
    for attr in ("agent_view", "agent_registry", "project_store", "device_store", "agent_grants"):
        store = getattr(app.state, attr, None)
        if store is not None and store._db is None:
            await store.init()
    app.state.auth.setup_user("admin", "Test Admin", "", "testpass")
    record = app.state.auth.find_user("admin")
    uid = record["id"] if record else ""
    token = app.state.auth.create_session(user_id=uid, long_lived=True)
    app.state._startup_complete = True

    transport = ASGITransport(app=app)
    async with AsyncClient(
        transport=transport,
        base_url="http://test",
        cookies={"taos_session": token},
        event_hooks=csrf_event_hooks(),
    ) as c:
        c._app = app
        c._test_admin_uid = uid
        yield c

    for attr in ("agent_view", "agent_registry", "project_store", "device_store", "agent_grants"):
        store = getattr(app.state, attr, None)
        if store is not None and store._db is not None:
            await store.close()


async def _member_client(app, username="member2", password="memberpass12345"):
    auth_mgr = app.state.auth
    if not auth_mgr.find_user(username):
        invite_code = auth_mgr.add_user_invite(username, "admin")
        auth_mgr.complete_invite(username, invite_code, "Test Member", "", password)
    record = auth_mgr.find_user(username)
    uid = record["id"] if record else ""
    token = auth_mgr.create_session(user_id=uid, long_lived=True)
    client = AsyncClient(
        transport=ASGITransport(app=app),
        base_url="http://test",
        cookies={"taos_session": token},
        event_hooks=csrf_event_hooks(),
    )
    client._member_uid = uid
    return client


def _bare(app) -> AsyncClient:
    return AsyncClient(transport=ASGITransport(app=app), base_url="http://test")


async def _register_agent(app, *, display_name, handle="", user_id="owner-1"):
    registry = app.state.agent_registry
    priv, _pub = app.state.agent_registry_keypair
    rec = await registry.register(
        framework="taosmd",
        display_name=display_name,
        user_id=user_id,
        origin="taos-deployed",
        handle=handle,
    )
    cid = rec["canonical_id"]
    # Make the agent a deployed config agent so per-agent local tokens and
    # the directory resolve it (pre-existing taOS requirement).
    app.state.config.agents.append(
        {
            "name": handle.lstrip("@") or f"agent-{cid[-6:]}",
            "host": "127.0.0.1",
            "qmd_index": "test",
            "color": "#98fb98",
            "registry_canonical_id": cid,
        }
    )
    token = mint_registry_token(cid, priv, user_id="owner-1", framework="taosmd")
    return cid, token


async def _grant_world(view_client, owner_uid, member_uid, handle_owner="owner-1"):
    """Register an owner agent and a member agent; return ids.

    member_uid must be the member's real user id (not the username).
    """
    app = view_client._app
    cid_owner, _ = await _register_agent(
        app, display_name="Owner Agent", handle="@owneragent", user_id=owner_uid
    )
    cid_member, _ = await _register_agent(
        app, display_name="Member Agent", handle="@memberagent", user_id=member_uid
    )
    return {"owner": cid_owner, "member": cid_member}


# ---------------------------------------------------------------------------
# Isolation
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
class TestIsolation:
    async def test_two_people_never_see_or_change_each_other(self, view_client):
        app = view_client._app
        async with await _member_client(app) as member:
            member_uid = member._member_uid if hasattr(member, "_member_uid") else None
            world = await _grant_world(view_client, view_client._test_admin_uid, member_uid)
        async with await _member_client(app) as member:
            # Owner renames their agent; member must not see it.
            r = await view_client.patch(
                f"/api/agents/view/agents/{world['owner']}", json={"shown_name": "Owner Renamed"}
            )
            assert r.status_code == 200, r.text
            member_view = (await member.get("/api/agents/view")).json()
            by_id = {a["agent_id"]: a for a in member_view["agents"]}
            assert "Owner Renamed" not in json.dumps(member_view)
            # Member renames their own; owner's view is unchanged.
            r2 = await member.patch(
                f"/api/agents/view/agents/{world['member']}", json={"shown_name": "Member Renamed"}
            )
            assert r2.status_code == 200, r2.text
            owner_view = (await view_client.get("/api/agents/view")).json()
            owner_by_id = {a["agent_id"]: a for a in owner_view["agents"]}
            # The owner sees their own rename and NOT the member's private rename.
            assert owner_by_id[world["owner"]]["shown_name"] == "Owner Renamed"
            assert owner_by_id[world["member"]]["shown_name"] == "Member Agent"

    async def test_member_cannot_edit_owner_agent(self, view_client):
        app = view_client._app
        world = await _grant_world(view_client, view_client._test_admin_uid, "member2")
        async with await _member_client(app) as member:
            r = await member.patch(
                f"/api/agents/view/agents/{world['owner']}", json={"shown_name": "Hacked"}
            )
            assert r.status_code in (403, 404), r.text
            view = (await view_client.get("/api/agents/view")).json()
            by_id = {a["agent_id"]: a for a in view["agents"]}
            assert by_id[world["owner"]]["shown_name"] == "Owner Agent"


# ---------------------------------------------------------------------------
# Token kinds -> 403
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
class TestTokenKinds:
    async def test_agent_device_local_tokens_get_403(self, view_client):
        app = view_client._app
        world = await _grant_world(view_client, view_client._test_admin_uid, "member2")
        priv, _pub = app.state.agent_registry_keypair
        cid_owner = world["owner"]

        async with _bare(app) as bare:
            # Registry agent token (belongs to owner; owner is admin in tests but
            # the token is an agent token, which must be refused).
            r = await bare.patch(
                f"/api/agents/view/agents/{cid_owner}", json={"shown_name": "Agent Token"},
                headers={"Authorization": f"Bearer {mint_registry_token(cid_owner, priv, user_id='x')}"},
            )
            assert r.status_code == 403, r.text

            # Device token.
            device = await app.state.device_store.register(
                user_id=view_client._test_admin_uid,
                platform="test",
                scopes=["agents:read"],
            )
            r2 = await bare.patch(
                f"/api/agents/view/agents/{cid_owner}", json={"shown_name": "Device Token"},
                headers={"Authorization": f"Bearer {device['scoped_token']}"},
            )
            assert r2.status_code == 403, r2.text

            # Per-agent local token bound to an agent (via=agent_token) -> 403.
            agent_local = app.state.auth.mint_agent_local_token(
                "owneragent", cid_owner
            )
            r3 = await bare.patch(
                f"/api/agents/view/agents/{cid_owner}", json={"shown_name": "Local Token"},
                headers={"Authorization": f"Bearer {agent_local}"},
            )
            assert r3.status_code == 403, r3.text


# ---------------------------------------------------------------------------
# Revision / layout
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
class TestLayout:
    async def test_stale_revision_409_changes_nothing(self, view_client):
        view = (await view_client.get("/api/agents/view")).json()
        r = await view_client.put(
            "/api/agents/view/layout",
            json={
                "revision": view["revision"] + 1,
                "groups": [{"id": 999, "agents": []}],
                "ungrouped": [],
            },
        )
        assert r.status_code == 409
        # Body carries the current view so the client can resync.
        assert "current" in r.json()

    async def test_mid_call_error_leaves_old_layout(self, view_client):
        # Create two groups, put agent A in group 1 and B in group 2, then a
        # layout that names an unknown agent: must be 400 and leave the layout
        # exactly as it was.
        world = await _grant_world(view_client, view_client._test_admin_uid, "member2")
        created = (await view_client.post(
            "/api/agents/view/groups", json={"name": "G1", "agents": [world["owner"]]}
        )).json()
        g1 = created["groups"][0]["id"]
        view = (await view_client.get("/api/agents/view")).json()
        before = json.dumps(view["agents"], sort_keys=True)

        r = await view_client.put(
            "/api/agents/view/layout",
            json={
                "revision": view["revision"],
                "groups": [{"id": g1, "agents": [world["owner"], "not-an-agent"]}],
                "ungrouped": [],
            },
        )
        assert r.status_code == 400
        after = json.dumps((await view_client.get("/api/agents/view")).json()["agents"], sort_keys=True)
        assert before == after

    async def test_duplicate_id_in_layout_is_400(self, view_client):
        world = await _grant_world(view_client, view_client._test_admin_uid, "member2")
        created = (await view_client.post(
            "/api/agents/view/groups", json={"name": "G1"}
        )).json()
        g1 = created["groups"][0]["id"]
        view = (await view_client.get("/api/agents/view")).json()
        r = await view_client.put(
            "/api/agents/view/layout",
            json={
                "revision": view["revision"],
                "groups": [{"id": g1, "agents": [world["owner"], world["owner"]]}],
                "ungrouped": [],
            },
        )
        assert r.status_code == 400

    async def test_group_of_another_person_is_404(self, view_client):
        app = view_client._app
        world = await _grant_world(view_client, view_client._test_admin_uid, "member2")
        async with await _member_client(app) as member:
            # Owner creates a group; member tries to lay it out with it.
            created = (await view_client.post(
                "/api/agents/view/groups", json={"name": "Owner G"}
            )).json()
            gid = created["groups"][0]["id"]
            view = (await member.get("/api/agents/view")).json()
            r = await member.put(
                "/api/agents/view/layout",
                json={
                    "revision": view["revision"],
                    "groups": [{"id": gid, "agents": [world["member"]]}],
                    "ungrouped": [],
                },
            )
            assert r.status_code == 404

    async def test_unnamed_agents_keep_their_place(self, view_client):
        world = await _grant_world(view_client, view_client._test_admin_uid, "member2")
        created = (await view_client.post(
            "/api/agents/view/groups", json={"name": "G1", "agents": [world["owner"]]}
        )).json()
        g1 = created["groups"][0]["id"]
        view = (await view_client.get("/api/agents/view")).json()
        # Move owner to group 1 explicitly, then a layout that only names member
        # in group 1: owner must keep group 1 (not be dropped) and member stays ungrouped.
        r = await view_client.put(
            "/api/agents/view/layout",
            json={
                "revision": view["revision"],
                "groups": [{"id": g1, "agents": [world["member"]]}],
                "ungrouped": [],
            },
        )
        assert r.status_code == 200, r.text
        after = {a["agent_id"]: a for a in r.json()["agents"]}
        assert after[world["owner"]]["group_id"] == g1
        assert after[world["member"]]["group_id"] == g1

    async def test_delete_group_keeps_agents(self, view_client):
        world = await _grant_world(view_client, view_client._test_admin_uid, "member2")
        created = (await view_client.post(
            "/api/agents/view/groups", json={"name": "G1", "agents": [world["owner"], world["member"]]}
        )).json()
        gid = created["groups"][0]["id"]
        r = await view_client.delete(f"/api/agents/view/groups/{gid}")
        assert r.status_code == 200, r.text
        after = {a["agent_id"]: a for a in r.json()["agents"]}
        assert after[world["owner"]]["group_id"] is None
        assert after[world["member"]]["group_id"] is None


# ---------------------------------------------------------------------------
# Name / label / colour rules
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
class TestRules:
    async def test_name_label_colour_rules(self, view_client):
        world = await _grant_world(view_client, view_client._test_admin_uid, "member2")
        cid = world["owner"]

        # shown_name over the 40-char limit -> 400.
        r = await view_client.patch(f"/api/agents/view/agents/{cid}", json={"shown_name": "x" * 41})
        assert r.status_code == 400
        # exactly 40 ok.
        r = await view_client.patch(f"/api/agents/view/agents/{cid}", json={"shown_name": "x" * 40})
        assert r.status_code == 200
        # bad colour -> 400.
        r = await view_client.patch(f"/api/agents/view/agents/{cid}", json={"colour": "chartreuse"})
        assert r.status_code == 400
        # empty shown_name clears it back to the real name.
        r = await view_client.patch(f"/api/agents/view/agents/{cid}", json={"shown_name": ""})
        assert r.status_code == 200
        view = (await view_client.get("/api/agents/view")).json()
        by_id = {a["agent_id"]: a for a in view["agents"]}
        assert by_id[cid]["shown_name"] == "Owner Agent"

        # label text over 16 -> 400.
        r = await view_client.post("/api/agents/view/labels", json={"text": "y" * 17})
        assert r.status_code == 400
        # bad label colour -> 400.
        r = await view_client.post("/api/agents/view/labels", json={"text": "ok", "colour": "neon"})
        assert r.status_code == 400
        # 5 labels per agent cap.
        ids = []
        for i in range(5):
            ids.append((await view_client.post("/api/agents/view/labels", json={"text": f"l{i}"})).json()["labels"][-1]["id"])
        r = await view_client.patch(f"/api/agents/view/agents/{cid}", json={"labels": ids})
        assert r.status_code == 200
        r6 = await view_client.post("/api/agents/view/labels", json={"text": "sixth"})
        assert r6.status_code == 200
        r = await view_client.patch(
            f"/api/agents/view/agents/{cid}", json={"labels": ids + [r6.json()["labels"][-1]["id"]]},
        )
        assert r.status_code == 400

    async def test_control_and_bidi_chars_rejected(self, view_client):
        world = await _grant_world(view_client, view_client._test_admin_uid, "member2")
        cid = world["owner"]
        r = await view_client.patch(f"/api/agents/view/agents/{cid}", json={"shown_name": "a\u202eb"})
        assert r.status_code == 400
        r = await view_client.post("/api/agents/view/labels", json={"text": "a\x00b"})
        assert r.status_code == 400


# ---------------------------------------------------------------------------
# Label delete keeps agents, registry untouched, restart keeps view
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
class TestLabelsAndIntegrity:
    async def test_delete_label_leaves_agents(self, view_client):
        world = await _grant_world(view_client, view_client._test_admin_uid, "member2")
        cid = world["owner"]
        lab = (await view_client.post("/api/agents/view/labels", json={"text": "tag"})).json()["labels"][0]
        r = await view_client.patch(f"/api/agents/view/agents/{cid}", json={"labels": [lab["id"]]})
        assert r.status_code == 200
        assert lab["id"] in next(a for a in r.json()["agents"] if a["agent_id"] == cid)["labels"]
        r = await view_client.delete(f"/api/agents/view/labels/{lab['id']}")
        assert r.status_code == 200
        after = next(a for a in r.json()["agents"] if a["agent_id"] == cid)
        assert lab["id"] not in after["labels"]

    async def test_registry_handle_and_grants_byte_identical(self, view_client):
        app = view_client._app
        world = await _grant_world(view_client, view_client._test_admin_uid, "member2")
        registry = app.state.agent_registry
        grants = app.state.agent_grants

        async def snap():
            rows = {}
            for cid in (world["owner"], world["member"]):
                rec = await registry.get(cid)
                rows[cid] = {
                    k: rec.get(k)
                    for k in ("canonical_id", "display_name", "handle", "user_id",
                              "status", "capabilities", "role", "title")
                }
                rows[cid]["grants"] = await grants.list_grants(cid)
            return rows

        before = await snap()
        cid = world["owner"]
        await view_client.patch(f"/api/agents/view/agents/{cid}", json={"shown_name": "Renamed", "colour": "red"})
        await view_client.post("/api/agents/view/groups", json={"name": "G", "agents": [cid]})
        await view_client.post("/api/agents/view/labels", json={"text": "t"})
        await view_client.put("/api/agents/view/layout", json={
            "revision": (await view_client.get("/api/agents/view")).json()["revision"],
            "groups": [], "ungrouped": [cid],
        })
        after = await snap()
        assert before == after

    async def test_restart_keeps_the_view(self, view_client):
        world = await _grant_world(view_client, view_client._test_admin_uid, "member2")
        cid = world["owner"]
        await view_client.patch(f"/api/agents/view/agents/{cid}", json={"shown_name": "Persisted"})
        # Re-init the store on the same data dir (simulates restart) and re-read.
        store = view_client._app.state.agent_view
        await store.close()
        await store.init()
        view = (await view_client.get("/api/agents/view")).json()
        by_id = {a["agent_id"]: a for a in view["agents"]}
        assert by_id[cid]["shown_name"] == "Persisted"
















@pytest.mark.asyncio
async def test_event_published_to_owner_only(view_client):
    import asyncio
    from tinyagentos.events.bus import SystemEvent

    app = view_client._app
    from tinyagentos.events.bus import EventBus

    if getattr(app.state, "event_bus", None) is None:
        app.state.event_bus = EventBus()
    bus = app.state.event_bus
    world = await _grant_world(view_client, view_client._test_admin_uid, "member2")
    owner = view_client._test_admin_uid

    # Subscribe to the owner channel and the member channel.
    owner_q = await bus.subscribe(f"user:{owner}")
    member_q = await bus.subscribe("user:member2-real")

    # Resolve the member's real uid to subscribe the right channel.
    async with await _member_client(app) as member:
        member_uid = member._member_uid
        # re-subscribe member with the real uid
        await bus.unsubscribe("user:member2-real", member_q)
        member_q = await bus.subscribe(f"user:{member_uid}")

        r = await view_client.patch(
            f"/api/agents/view/agents/{world['owner']}", json={"colour": "green"}
        )
        assert r.status_code == 200
        # Drain owner channel and collect the agents.view.changed event.
        got_owner = []
        got_member = []
        for _ in range(20):
            try:
                ev = await asyncio.wait_for(owner_q.get(), timeout=2)
                if ev.kind == "agents.view.changed":
                    got_owner.append(ev)
            except asyncio.TimeoutError:
                break
        for _ in range(20):
            try:
                ev = await asyncio.wait_for(member_q.get(), timeout=0.5)
                if ev.kind == "agents.view.changed":
                    got_member.append(ev)
            except asyncio.TimeoutError:
                break
        assert len(got_owner) == 1, got_owner
        assert got_owner[0].payload["revision"] == r.json()["revision"]
        assert got_member == [], got_member
        await bus.unsubscribe(f"user:{owner}", owner_q)
        await bus.unsubscribe(f"user:{member_uid}", member_q)


@pytest.mark.asyncio
async def test_group_name_cap_and_person_label_cap(view_client):
    world = await _grant_world(view_client, view_client._test_admin_uid, "member2")
    # Group name 24 ok, 25 -> 400.
    r = await view_client.post("/api/agents/view/groups", json={"name": "g" * 24})
    assert r.status_code == 200, r.text
    r = await view_client.post("/api/agents/view/groups", json={"name": "g" * 25})
    assert r.status_code == 400
    # 50 labels per person; the 51st is 400.
    for i in range(50):
        r = await view_client.post("/api/agents/view/labels", json={"text": f"l{i}"})
        assert r.status_code == 200, r.text
    r = await view_client.post("/api/agents/view/labels", json={"text": "one-too-many"})
    assert r.status_code == 400


@pytest.mark.asyncio
async def test_view_route_not_swallowed_by_agent_named_view(view_client):
    """An agent literally named 'view' must not capture /api/agents/view."""
    app = view_client._app
    # Register an agent whose canonical id / name could collide with the route.
    cid, _ = await _register_agent(
        app, display_name="View Agent", handle="@view", user_id=view_client._test_admin_uid
    )
    # The view endpoint still returns the view shape, not that agent's record.
    r = await view_client.get("/api/agents/view")
    assert r.status_code == 200, r.text
    body = r.json()
    assert "revision" in body and "agents" in body and "groups" in body and "labels" in body
    assert not (set(body) == {"canonical_id", "handle", "display_name"})
    # And the literal agent path still resolves via the registry route.
    r2 = await view_client.get(f"/api/agents/registry/{cid}")
    assert r2.status_code == 200
