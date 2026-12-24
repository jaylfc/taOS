"""Shared fixtures for the per-person agent view tests."""
from __future__ import annotations

import re

import pytest_asyncio
from httpx import ASGITransport, AsyncClient
from taos_test_csrf import csrf_event_hooks

from tinyagentos.agent_registry_store import mint_registry_token

# Mutations of agent_view and agent_view_meta only. agent_view_group and
# agent_view_label share the prefix; a group position rewrite to the same
# number does not show up in a row dump, so a rollback test that fails on
# that statement never sees a real write undone.
_ROW_WRITE = re.compile(
    r"(?i)(?:INSERT\s+INTO|UPDATE|DELETE\s+FROM)\s+agent_view(?:_meta)?(?=[\s(])"
)


def is_agent_view_row_write(sql: str) -> bool:
    """True when sql mutates agent_view or agent_view_meta."""
    return bool(sql) and bool(_ROW_WRITE.search(sql))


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


async def _register_agent(app, *, display_name, handle="", user_id="owner-1", origin="taos-deployed"):
    registry = app.state.agent_registry
    priv, _pub = app.state.agent_registry_keypair
    rec = await registry.register(
        framework="taos-native" if origin == "taos-native" else "taosmd",
        display_name=display_name,
        user_id=user_id,
        origin=origin,
        handle=handle,
        allow_reserved=True,
    )
    cid = rec["canonical_id"]
    app.state.config.agents.append(
        {
            "name": handle.lstrip("@") or f"agent-{cid[-6:]}",
            "host": "127.0.0.1",
            "qmd_index": "test",
            "color": "#98fb98",
            "registry_canonical_id": cid,
        }
    )
    token = mint_registry_token(cid, priv, user_id=user_id, framework=rec.get("framework") or "taosmd")
    return cid, token


async def _grant_world(view_client, owner_uid, member_uid):
    """Register an owner agent and a member agent. member_uid is the user id."""
    app = view_client._app
    cid_owner, _ = await _register_agent(
        app, display_name="Owner Agent", handle="@owneragent", user_id=owner_uid
    )
    cid_member, _ = await _register_agent(
        app, display_name="Member Agent", handle="@memberagent", user_id=member_uid
    )
    return {"owner": cid_owner, "member": cid_member, "member_uid": member_uid}


async def _owned_world(view_client):
    """World whose member agent belongs to the member's real user id."""
    app = view_client._app
    async with await _member_client(app) as member:
        member_uid = member._member_uid
    return await _grant_world(view_client, view_client._test_admin_uid, member_uid)


async def _view(client):
    r = await client.get("/api/agents/view")
    assert r.status_code == 200, r.text
    return r.json()


def _by_id(view):
    return {a["agent_id"]: a for a in view["agents"]}


def _group_id(view, name):
    return next(g["id"] for g in view["groups"] if g["name"] == name)


async def dump_view_db(store):
    """Every view-store row, for before/after comparisons."""

    async def q(sql):
        async with store._db.execute(sql) as cur:
            return [tuple(r) for r in await cur.fetchall()]

    return {
        "view": await q(
            "SELECT user_id, agent_id, shown_name, colour, group_id, position, hidden "
            "FROM agent_view ORDER BY user_id, agent_id"
        ),
        "group": await q(
            "SELECT id, user_id, name, colour, position, collapsed "
            "FROM agent_view_group ORDER BY id"
        ),
        "label": await q(
            "SELECT id, user_id, text, colour, position FROM agent_view_label ORDER BY id"
        ),
        "link": await q(
            "SELECT user_id, agent_id, label_id FROM agent_view_agent_label ORDER BY 1, 2, 3"
        ),
        "meta": await q("SELECT user_id, revision FROM agent_view_meta ORDER BY user_id"),
    }
