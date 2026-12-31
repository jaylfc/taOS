from unittest.mock import AsyncMock, patch
import pytest

pytest_plugins = ["test_agent_directory"]
from test_agent_directory import _member_client, _register_agent

LS = "tinyagentos.agent_directory._last_seen"

async def _get(c, q="", seen=None):
    with patch(LS, new=AsyncMock(return_value=seen or {})):
        r = await c.get("/api/agents/directory" + q)
    assert r.status_code == 200, r.text
    return r.json()

async def _world(c):
    app = c._app
    if getattr(app.state.agent_view, "_db", None) is None:
        await app.state.agent_view.init()
    m = await _member_client(app)
    app.state.config.agents = []; app.state.config.archived_agents = []
    return app, c._test_admin_uid, m._member_uid

@pytest.mark.asyncio
async def test_p1_revoked_identity_of_member_not_unclaimed(directory_client):
    app, a, m = await _world(directory_client)
    cid, _ = await _register_agent(app, display_name="Mem Bot", handle="@membot", user_id=m)
    app.state.config.agents = [{"id": "membot", "name": "membot", "status": "running", "registry_canonical_id": cid}]
    await app.state.agent_registry.revoke(cid)
    d = await _get(directory_client)
    assert "membot" not in str(d["agents"]), d["agents"]

@pytest.mark.asyncio
async def test_p2_registry_down_member_agent_not_shown_to_admin(directory_client):
    app, a, m = await _world(directory_client)
    cid, _ = await _register_agent(app, display_name="Mem Bot", handle="@membot", user_id=m)
    app.state.config.agents = [{"id": "membot", "name": "membot", "status": "running", "registry_canonical_id": cid}]
    with patch.object(app.state.agent_registry, "list_all", new=AsyncMock(side_effect=RuntimeError("x"))):
        d = await _get(directory_client)
    assert "membot" not in str(d["agents"]), d["agents"]

@pytest.mark.asyncio
async def test_p2b_registry_down_keeps_the_id(directory_client):
    app, a, m = await _world(directory_client)
    cid, _ = await _register_agent(app, display_name="Own Bot", handle="@ownbot", user_id=a)
    app.state.config.agents = [{"id": "ownbot", "name": "ownbot", "status": "running", "registry_canonical_id": cid}]
    with patch.object(app.state.agent_registry, "list_all", new=AsyncMock(side_effect=RuntimeError("x"))):
        d = await _get(directory_client)
    assert all(not r["id"].startswith("config:") for r in d["agents"]), [r["id"] for r in d["agents"]]

@pytest.mark.asyncio
async def test_p3_archived_of_member_not_unclaimed(directory_client):
    app, a, m = await _world(directory_client)
    cid, _ = await _register_agent(app, display_name="Old Mem", handle="@oldmem", user_id=m)
    await app.state.agent_registry.revoke(cid)
    app.state.config.archived_agents = [{"id": "oldmem-1", "archived_slug": "oldmem-1", "original": {"name": "oldmem", "registry_canonical_id": cid}}]
    d = await _get(directory_client, "?include=archived")
    assert "oldmem" not in str(d["agents"]), d["agents"]

def test_p4_colours_stay_when_an_agent_joins():
    """Joining "dora" moves quickfix and stanley today. Adapt the call if the order comes from the join date."""
    from tinyagentos.agent_directory import _assign_colours
    ids = ["taos-dev", "taOS-agy-dev", "quickfix", "slate-dev", "loki", "stanley"]
    before, now = _assign_colours(ids, {}), _assign_colours([*ids, "dora"], {})
    assert [k for k in ids if before[k] != now[k]] == []


@pytest.mark.asyncio
async def test_p5_same_display_name_is_not_seen_for_both(directory_client):
    app, a, m = await _world(directory_client)
    c1, _ = await _register_agent(app, display_name="kilo-build", handle="@kilobuild", user_id=a)
    c2, _ = await _register_agent(app, display_name="kilobuild", handle="@other", user_id=a)
    import time
    d = await _get(directory_client, seen={"kilobuild": time.time()})
    s = {r["id"]: r["state"] for r in d["agents"]}
    assert s[c1] == "online" and s[c2] == "offline", s

@pytest.mark.asyncio
async def test_p6_view_page_says_incomplete(directory_client):
    app, a, m = await _world(directory_client)
    with patch.object(app.state.agent_registry, "list_all", new=AsyncMock(side_effect=RuntimeError("x"))), patch(LS, new=AsyncMock(return_value={})):
        r = await directory_client.get("/api/agents/view")
    assert r.status_code == 200 and r.json().get("incomplete"), (r.status_code, r.text)


@pytest.mark.asyncio
async def test_p6b_layout_save_refused_503_when_incomplete(directory_client):
    app, a, m = await _world(directory_client)
    with patch.object(app.state.agent_registry, "list_all", new=AsyncMock(side_effect=RuntimeError("x"))), patch(LS, new=AsyncMock(return_value={})):
        r = await directory_client.put(
            "/api/agents/view/layout",
            json={"revision": 0, "groups": [], "ungrouped": []},
        )
    assert r.status_code == 503, (r.status_code, r.text)


@pytest.mark.asyncio
async def test_p7_last_seen_receives_controller_bus_headers(directory_client):
    app, a, m = await _world(directory_client)
    seen_mock = AsyncMock(return_value={})
    with (
        patch("tinyagentos.agent_directory._controller_service_token", return_value="svc-tok-123"),
        patch(LS, new=seen_mock),
    ):
        r = await directory_client.get("/api/agents/directory")
    assert r.status_code == 200, r.text
    assert seen_mock.await_count == 1
    _args, _kwargs = seen_mock.call_args
    assert len(_args) >= 2 and _args[1] == {"Authorization": "Bearer svc-tok-123"}, _args


@pytest.mark.asyncio
async def test_p8_agent_caller_ignores_include_and_hides_foreign_runtime_fields(directory_client):
    from httpx import ASGITransport, AsyncClient

    app, a, m = await _world(directory_client)
    pid = "prj-shared"

    c_admin, tok_admin = await _register_agent(app, display_name="Lead Bot", handle="@leadbot", user_id=a)
    c_rev, _ = await _register_agent(app, display_name="Revoked Lead", handle="@revlead", user_id=a)
    await app.state.agent_registry.revoke(c_rev)
    c_mem, _ = await _register_agent(app, display_name="Member Peer", handle="@mempeer", user_id=m)
    await app.state.agent_registry.set_sponsorship(c_admin, pid, "contact-a")
    await app.state.agent_registry.set_sponsorship(c_mem, pid, "contact-m")

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as bare:
        with patch(LS, new=AsyncMock(return_value={"mempeer": 1700000000.0, "leadbot": 1700000000.0})):
            r = await bare.get(
                "/api/agents/directory?include=revoked,archived",
                headers={"Authorization": f"Bearer {tok_admin}"},
            )
    assert r.status_code == 200, r.text
    by_id = {row["id"]: row for row in r.json()["agents"]}
    # ?include=revoked ignored for agent callers
    assert c_rev not in by_id
    # Own agent has machine, last_seen, state
    assert "state" in by_id[c_admin] and "last_seen" in by_id[c_admin] and "machine" in by_id[c_admin]
    # Shared-project agent of another owner omits machine, last_seen, state
    assert c_mem in by_id
    for hidden_field in ("state", "last_seen", "machine"):
        assert hidden_field not in by_id[c_mem], by_id[c_mem]


@pytest.mark.asyncio
async def test_q1_running_agent_with_revoked_identity_stays_visible_to_its_owner(directory_client):
    app, a, m = await _world(directory_client)
    cid, _ = await _register_agent(app, display_name="Own Bot", handle="@ownbot", user_id=a)
    app.state.config.agents = [{"id": "ownbot", "name": "ownbot", "status": "running", "registry_canonical_id": cid}]
    await app.state.agent_registry.revoke(cid)
    d = await _get(directory_client)
    rows = {r["id"]: r for r in d["agents"]}
    assert cid in rows and rows[cid]["status"] == "revoked", (list(rows), d["incomplete"])
    assert rows[cid]["actions"] == ["view", "permissions", "stop"]


@pytest.mark.asyncio
async def test_q2_one_dangling_id_does_not_block_sorting(directory_client):
    app, a, m = await _world(directory_client)
    cid, _ = await _register_agent(app, display_name="Own Bot", handle="@ownbot", user_id=a)
    app.state.config.agents = [{"id": "ghost", "name": "ghost", "status": "running", "registry_canonical_id": "ghost-no-row"}]
    d = await _get(directory_client)
    assert d["incomplete"] == []
    assert d["unresolved_count"] == 1
    with patch(LS, new=AsyncMock(return_value={})):
        v = (await directory_client.get("/api/agents/view")).json()
        r = await directory_client.put("/api/agents/view/layout", json={"revision": v["revision"], "groups": [], "ungrouped": [cid]})
    assert r.status_code == 200, (r.status_code, r.text)


@pytest.mark.asyncio
async def test_q3_suspended_agent_is_not_lost_and_keeps_its_colour(directory_client):
    app, a, m = await _world(directory_client)
    c1, _ = await _register_agent(app, display_name="Own Bot", handle="@ownbot", user_id=a)
    c2, _ = await _register_agent(app, display_name="Second Bot", handle="@secbot", user_id=a)
    app.state.config.agents = [{"id": "ownbot", "name": "ownbot", "status": "running", "registry_canonical_id": c1}]
    before = {r["id"]: r["colour"] for r in (await _get(directory_client))["agents"]}

    reg = app.state.agent_registry
    await reg._db.execute("UPDATE agent_registry SET status='suspended' WHERE canonical_id=?", (c1,))
    await reg._db.commit()
    d = await _get(directory_client)
    rows = {r["id"]: r for r in d["agents"]}
    assert c1 in rows and rows[c1]["status"] == "suspended", d
    assert rows[c1]["actions"] == ["view", "permissions", "stop"]
    assert {k: rows[k]["colour"] for k in (c1, c2)} == {k: before[k] for k in (c1, c2)}

    await reg._db.execute("UPDATE agent_registry SET status='active' WHERE canonical_id=?", (c1,))
    await reg._db.commit()
    after = {r["id"]: r["colour"] for r in (await _get(directory_client))["agents"]}
    assert {k: after[k] for k in (c1, c2)} == {k: before[k] for k in (c1, c2)}


@pytest.mark.asyncio
async def test_r1_real_remove_route_archives_agent_in_directory(directory_client, monkeypatch):
    from fakes.remove_agent import every_agent_has_a_container

    app, a, m = await _world(directory_client)
    cid, _ = await _register_agent(app, display_name="Remove Bot", handle="@rembot", user_id=a)
    app.state.config.agents = [
        {"id": "rembot", "name": "rembot", "status": "stopped", "owner_user_id": a, "registry_canonical_id": cid}
    ]
    every_agent_has_a_container(monkeypatch, app)
    r_del = await directory_client.delete("/api/agents/rembot")
    assert r_del.status_code == 200, (r_del.status_code, r_del.text)

    default_rows = {r["id"]: r for r in (await _get(directory_client))["agents"]}
    assert cid not in default_rows, default_rows

    arch_rows = {r["id"]: r for r in (await _get(directory_client, "?include=archived"))["agents"]}
    assert cid in arch_rows, arch_rows
    assert arch_rows[cid]["status"] == "archived"
    assert arch_rows[cid]["name"] == "rembot"


@pytest.mark.asyncio
async def test_r2_inactive_row_gets_no_handle_activity(directory_client):
    import time

    app, a, m = await _world(directory_client)
    c_old, _ = await _register_agent(app, display_name="Old Bot", handle="@sharedh", user_id=a)
    await app.state.agent_registry.revoke(c_old)
    c_new, _ = await _register_agent(app, display_name="New Bot", handle="@sharedh", user_id=a)

    d = await _get(directory_client, "?include=revoked", seen={"sharedh": time.time()})
    states = {r["id"]: r["state"] for r in d["agents"]}
    assert states[c_new] == "online"
    assert states[c_old] == "offline"


@pytest.mark.asyncio
async def test_r3_explicit_colour_on_include_only_row_does_not_move_active_colours(directory_client):
    app, a, m = await _world(directory_client)
    c1, _ = await _register_agent(app, display_name="Bot One", handle="@botone", user_id=a)
    c2, _ = await _register_agent(app, display_name="Bot Two", handle="@bottwo", user_id=a)
    c_rev, _ = await _register_agent(app, display_name="Bot Rev", handle="@botrev", user_id=a)
    await app.state.agent_registry.revoke(c_rev)

    before = {r["id"]: r["colour"] for r in (await _get(directory_client))["agents"]}
    # Pick c1's exact default colour as an explicit override on the revoked row.
    await app.state.agent_view.patch_agent(a, c_rev, {"colour": before[c1]}, None)

    after = {r["id"]: r["colour"] for r in (await _get(directory_client, "?include=revoked"))["agents"]}
    assert after[c1] == before[c1]
    assert after[c2] == before[c2]


@pytest.mark.asyncio
async def test_r4_patch_override_and_group_create_503_when_incomplete(directory_client):
    app, a, m = await _world(directory_client)
    cid, _ = await _register_agent(app, display_name="Missing Bot", handle="@missbot", user_id=a)
    with patch.object(app.state.agent_registry, "list_all", new=AsyncMock(side_effect=RuntimeError("x"))), patch(LS, new=AsyncMock(return_value={})):
        r_patch = await directory_client.patch(f"/api/agents/view/agents/{cid}", json={"shown_name": "X"})
        r_grp = await directory_client.post("/api/agents/view/groups", json={"name": "G", "agents": [cid]})
    assert r_patch.status_code == 503, (r_patch.status_code, r_patch.text)
    assert r_grp.status_code == 503, (r_grp.status_code, r_grp.text)
