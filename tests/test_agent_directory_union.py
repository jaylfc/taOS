"""Tests for One Agent List 2/8 (tsk-4tkejj): unified GET /api/agents/directory.

Covers design sections 2, 4, 9 of one-agent-list-20261223.md plus Jay's
2026-12-31 amendment:
- Admin "My agents" = own + unclaimed; another person's agents are absent and
  counted in other_owners_count (no names leaked).
- Member sees only their own agents.
- Join strictly by registry_canonical_id (never by name); config agent without
  registry row appears as "config:<id>"; duplicate names stay two rows.
- ?include=archived,revoked adds archived and revoked rows with their status.
- Personal view fields (shown_name, colour, labels, group_id, position, hidden,
  groups, revision, hidden_count) are attached for human callers and omitted
  for agent JWT callers.
- One unreadable store -> HTTP 200 with incomplete=[...]; both -> HTTP 503.
- Strictly read-only: registry and view SQLite DB files are byte-identical
  before and after the call.
"""
from __future__ import annotations

from unittest.mock import AsyncMock, patch

import pytest

pytest_plugins = ["test_agent_directory"]
from test_agent_directory import _member_client, _register_agent


async def _dump_db_rows(db) -> dict[str, list[tuple]]:
    """WAL-safe snapshot of every table's rows in *db*."""
    async with db.execute(
        "SELECT name FROM sqlite_master WHERE type='table' ORDER BY name"
    ) as cur:
        tables = [r[0] for r in await cur.fetchall()]
    snap: dict[str, list[tuple]] = {}
    for t in tables:
        async with db.execute(f'SELECT * FROM "{t}"') as cur:
            snap[t] = sorted(tuple(r) for r in await cur.fetchall())
    return snap


async def _seed_union_fixture(app, admin_uid: str, member_uid: str):
    """Build the section-9 + 2026-12-31 amendment fixture on *app*."""
    if getattr(app.state.agent_view, "_db", None) is None:
        await app.state.agent_view.init()
    # 1. Admin-owned deployed agent with registry row
    cid_dep_own, _ = await _register_agent(
        app, display_name="Deploy Own", handle="@depown", user_id=admin_uid,
    )
    # 2. Unclaimed deployed agent with registry row (user_id="")
    cid_dep_unclaimed, _ = await _register_agent(
        app, display_name="Deploy Unclaimed", handle="@depunclaimed", user_id="",
    )
    # 3. Orphan taos-deployed registry row with NO config agent
    cid_orphan, _ = await _register_agent(
        app, display_name="Orphan Deployed", handle="@orphan", user_id="",
    )
    # 4 & 5. Duplicate names in registry (same display_name, distinct canonical_ids)
    cid_dup1, _ = await _register_agent(
        app, display_name="kilo-build", handle="@kilobuild1", user_id=admin_uid,
    )
    cid_dup2, _ = await _register_agent(
        app, display_name="kilo-build", handle="@kilobuild2", user_id="",
    )
    # 6. Revoked registry row (owned by admin)
    cid_revoked, _ = await _register_agent(
        app, display_name="Revoked Bot", handle="@revokedbot", user_id=admin_uid,
    )
    await app.state.agent_registry.revoke(cid_revoked)
    # 7. Member-owned registry agent (must NOT appear in admin's My agents)
    cid_member, tok_member = await _register_agent(
        app, display_name="Member Secret Agent", handle="@membersecret", user_id=member_uid,
    )

    # Config agents:
    # - dep-own linked to cid_dep_own
    # - dep-unclaimed linked to cid_dep_unclaimed
    # - cfg-noreg with NO registry_canonical_id -> must appear as "config:cfg-noreg"
    # - cfg-member owned by member_uid -> must NOT appear for admin
    app.state.config.agents = [
        {
            "id": "dep-own",
            "name": "dep-own",
            "framework": "openclaw",
            "status": "running",
            "owner_user_id": admin_uid,
            "registry_canonical_id": cid_dep_own,
        },
        {
            "id": "dep-unclaimed",
            "name": "dep-unclaimed",
            "framework": "hermes",
            "status": "stopped",
            "registry_canonical_id": cid_dep_unclaimed,
        },
        {
            "id": "cfg-noreg",
            "name": "cfg-noreg",
            "framework": "openclaw",
            "status": "running",
        },
        {
            "id": "cfg-member",
            "name": "cfg-member",
            "framework": "openclaw",
            "status": "running",
            "owner_user_id": member_uid,
        },
    ]
    app.state.config.archived_agents = [
        {
            "id": "arch-1",
            "archived_slug": "arch-1",
            "original": {
                "id": "arch-1",
                "name": "arch-old",
                "framework": "openclaw",
                "owner_user_id": admin_uid,
            },
        }
    ]
    return {
        "cid_dep_own": cid_dep_own,
        "cid_dep_unclaimed": cid_dep_unclaimed,
        "cid_orphan": cid_orphan,
        "cid_dup1": cid_dup1,
        "cid_dup2": cid_dup2,
        "cid_revoked": cid_revoked,
        "cid_member": cid_member,
        "tok_member": tok_member,
    }


@pytest.mark.asyncio
async def test_admin_union_own_plus_unclaimed_and_hides_other_owners(directory_client):
    app = directory_client._app
    admin_uid = directory_client._test_admin_uid
    member = await _member_client(app)
    fx = await _seed_union_fixture(app, admin_uid, member._member_uid)

    # Set a personal view override for admin on cid_dep_own
    vstore = app.state.agent_view
    grp_id = await vstore.create_group_with_members(admin_uid, "Build", "blue", [])
    lbl_id, _ = await vstore.create_label_and_bump(admin_uid, "core", "green")
    await vstore.patch_agent(
        admin_uid,
        fx["cid_dep_own"],
        {"shown_name": "My Deployer", "colour": "teal", "group_id": grp_id, "hidden": 1},
        [lbl_id],
    )

    reg_before = await _dump_db_rows(app.state.agent_registry._db)
    view_before = await _dump_db_rows(app.state.agent_view._db)

    with patch("tinyagentos.agent_directory._last_seen", new=AsyncMock(return_value={})):
        resp = await directory_client.get("/api/agents/directory")
    assert resp.status_code == 200, resp.text
    data = resp.json()

    ids = [a["id"] for a in data["agents"]]
    # Each id appears once
    assert len(ids) == len(set(ids))
    expected_admin_ids = {
        fx["cid_dep_own"],
        fx["cid_dep_unclaimed"],
        fx["cid_orphan"],
        fx["cid_dup1"],
        fx["cid_dup2"],
        "config:cfg-noreg",
    }
    assert set(ids) == expected_admin_ids

    # Another owner's agents (cid_member + config:cfg-member) are absent, only counted
    assert fx["cid_member"] not in ids
    assert "config:cfg-member" not in ids
    assert "Member Secret Agent" not in resp.text
    assert data["other_owners_count"] == 2
    assert data["incomplete"] == []
    assert data["hidden_count"] == 1
    assert data["revision"] >= 1
    assert len(data["groups"]) == 1

    # Check additive & view fields on joined deployed agent
    by_id = {a["id"]: a for a in data["agents"]}
    dep = by_id[fx["cid_dep_own"]]
    assert dep["canonical_id"] == fx["cid_dep_own"]
    assert dep["deployed"] is True
    assert dep["name"] == "dep-own"
    assert dep["shown_name"] == "My Deployer"
    assert dep["colour"] == "teal"
    assert dep["group_id"] == grp_id
    assert dep["hidden"] is True
    assert dep["labels"] == [lbl_id]
    assert "start" in dep["actions"] and "stop" in dep["actions"]

    # Outside agent has no start/stop
    dup = by_id[fx["cid_dup1"]]
    assert dup["deployed"] is False
    assert "start" not in dup["actions"]
    assert "stop" not in dup["actions"]

    # Config-only agent without registry_canonical_id
    noreg = by_id["config:cfg-noreg"]
    assert noreg["deployed"] is True
    assert noreg["name"] == "cfg-noreg"

    # Strictly read-only (WAL-safe row comparison across every table)
    assert await _dump_db_rows(app.state.agent_registry._db) == reg_before
    assert await _dump_db_rows(app.state.agent_view._db) == view_before


@pytest.mark.asyncio
async def test_member_sees_only_own_agents(directory_client):
    app = directory_client._app
    admin_uid = directory_client._test_admin_uid
    member = await _member_client(app)
    fx = await _seed_union_fixture(app, admin_uid, member._member_uid)

    with patch("tinyagentos.agent_directory._last_seen", new=AsyncMock(return_value={})):
        async with member:
            resp = await member.get("/api/agents/directory")
    assert resp.status_code == 200, resp.text
    ids = {a["id"] for a in resp.json()["agents"]}
    assert ids == {fx["cid_member"], "config:cfg-member"}


@pytest.mark.asyncio
async def test_include_archived_and_revoked(directory_client):
    app = directory_client._app
    admin_uid = directory_client._test_admin_uid
    member = await _member_client(app)
    fx = await _seed_union_fixture(app, admin_uid, member._member_uid)

    with patch("tinyagentos.agent_directory._last_seen", new=AsyncMock(return_value={})):
        resp = await directory_client.get("/api/agents/directory?include=archived,revoked")
    assert resp.status_code == 200, resp.text
    by_id = {a["id"]: a for a in resp.json()["agents"]}
    assert fx["cid_revoked"] in by_id
    assert by_id[fx["cid_revoked"]]["status"] == "revoked"
    assert "config:arch-1" in by_id
    assert by_id["config:arch-1"]["status"] == "archived"


@pytest.mark.asyncio
async def test_agent_caller_gets_no_view_fields(directory_client):
    app = directory_client._app
    admin_uid = directory_client._test_admin_uid
    member = await _member_client(app)
    fx = await _seed_union_fixture(app, admin_uid, member._member_uid)

    with patch("tinyagentos.agent_directory._last_seen", new=AsyncMock(return_value={})):
        resp = await directory_client.get(
            "/api/agents/directory",
            headers={"Authorization": f"Bearer {fx['tok_member']}"},
        )
    assert resp.status_code == 200, resp.text
    data = resp.json()
    assert "groups" not in data
    assert "revision" not in data
    assert "hidden_count" not in data
    for row in data["agents"]:
        for forbidden in ("shown_name", "colour", "labels", "group_id", "position", "hidden"):
            assert forbidden not in row


@pytest.mark.asyncio
async def test_unreadable_store_reports_incomplete_and_both_returns_503(directory_client):
    app = directory_client._app
    admin_uid = directory_client._test_admin_uid
    member = await _member_client(app)
    await _seed_union_fixture(app, admin_uid, member._member_uid)

    # 1. Registry unreadable -> 200 with incomplete=["registry"] and config agents still returned
    with (
        patch.object(app.state.agent_registry, "list_all", new=AsyncMock(side_effect=RuntimeError("db down"))),
        patch("tinyagentos.agent_directory._last_seen", new=AsyncMock(return_value={})),
    ):
        resp = await directory_client.get("/api/agents/directory")
    assert resp.status_code == 200, resp.text
    data = resp.json()
    assert "registry" in data["incomplete"]
    assert any(a["name"] == "cfg-noreg" for a in data["agents"])

    # 2. Both unreadable -> 503
    orig_config = app.state.config
    try:
        app.state.config = None
        with (
            patch.object(app.state.agent_registry, "list_all", new=AsyncMock(side_effect=RuntimeError("db down"))),
            patch("tinyagentos.agent_directory._last_seen", new=AsyncMock(return_value={})),
        ):
            resp = await directory_client.get("/api/agents/directory")
        assert resp.status_code == 503
    finally:
        app.state.config = orig_config


@pytest.mark.asyncio
async def test_distinct_default_colours_while_free_colours_remain(directory_client):
    """Two agents in one person's list never share a colour while free colours are left."""
    from tinyagentos.agent_view_schema import COLOURS

    app = directory_client._app
    admin_uid = directory_client._test_admin_uid
    if getattr(app.state.agent_view, "_db", None) is None:
        await app.state.agent_view.init()
    app.state.config.agents = []
    app.state.config.archived_agents = []

    cids = []
    for i in range(len(COLOURS)):
        cid, _ = await _register_agent(
            app, display_name=f"Agent {i}", handle=f"@agent{i}", user_id=admin_uid,
        )
        cids.append(cid)

    # Pin one agent to an explicit colour; the rest must still avoid duplicates.
    await app.state.agent_view.patch_agent(admin_uid, cids[0], {"colour": "teal"}, None)

    with patch("tinyagentos.agent_directory._last_seen", new=AsyncMock(return_value={})):
        r1 = await directory_client.get("/api/agents/directory")
        r2 = await directory_client.get("/api/agents/directory")
    assert r1.status_code == 200 and r2.status_code == 200

    by_id1 = {a["id"]: a["colour"] for a in r1.json()["agents"] if a["id"] in cids}
    by_id2 = {a["id"]: a["colour"] for a in r2.json()["agents"] if a["id"] in cids}
    assert by_id1 == by_id2
    assert by_id1[cids[0]] == "teal"
    assert all(c in COLOURS for c in by_id1.values())
    assert len(set(by_id1.values())) == len(cids)


@pytest.mark.asyncio
async def test_long_252_char_name_avatar_safe_and_config_only_display_name(directory_client):
    """252-char external agent name without handle never aborts directory; config-only keeps display_name."""
    app = directory_client._app
    admin_uid = directory_client._test_admin_uid
    if getattr(app.state.agent_view, "_db", None) is None:
        await app.state.agent_view.init()

    long_name = "a" * 252
    long_cid, _ = await _register_agent(
        app, display_name=long_name, handle="", user_id=admin_uid,
    )
    app.state.config.agents = [
        {"id": "cfg-1", "name": "cfg_bot", "display_name": "Config Bot", "owner_user_id": admin_uid},
        {"id": "cfg-2", "name": "named_only", "owner_user_id": admin_uid},
    ]
    app.state.config.archived_agents = []

    with patch("tinyagentos.agent_directory._last_seen", new=AsyncMock(return_value={})):
        r = await directory_client.get("/api/agents/directory")
    assert r.status_code == 200, r.text
    by_id = {a["id"]: a for a in r.json()["agents"]}
    assert long_cid in by_id
    assert by_id[long_cid]["picture"] == ""
    assert by_id["config:cfg-1"]["display_name"] == "Config Bot"
    assert by_id["config:cfg-2"]["display_name"] == "named_only"
