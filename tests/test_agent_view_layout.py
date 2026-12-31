from __future__ import annotations

import asyncio
import pytest

pytest_plugins = ["agent_view_helpers"]
from agent_view_helpers import (
    _by_id,
    _group_id,
    _owned_world,
    _register_agent,
    _view,
    dump_view_db,
    is_agent_view_row_write,
)


async def _put(client, revision, groups, ungrouped):
    return await client.put(
        "/api/agents/view/layout",
        json={"revision": revision, "groups": groups, "ungrouped": ungrouped},
    )


async def _two_owned(view_client):
    """Register two agents visible to view_client (owner + unclaimed)."""
    app = view_client._app
    uid = view_client._test_admin_uid
    a, _ = await _register_agent(app, display_name="Owner One", handle="@ownerone", user_id=uid)
    b, _ = await _register_agent(app, display_name="Owner Two", handle="@ownertwo", user_id="")
    return a, b


@pytest.mark.asyncio
class TestLayout:
    async def test_stale_revision_409_changes_nothing(self, view_client):
        view = await _view(view_client)
        r = await _put(view_client, view["revision"] + 1, [{"id": 999, "agents": []}], [])
        assert r.status_code == 409
        assert "current" in r.json()

    async def test_stale_revision_keeps_the_arranged_view(self, view_client):
        a, b = await _two_owned(view_client)
        created = await view_client.post("/api/agents/view/groups", json={"name": "G1"})
        gid = _group_id(created.json(), "G1")
        view = await _view(view_client)
        first = await _put(view_client, view["revision"], [{"id": gid, "agents": [a]}], [b])
        assert first.status_code == 200, first.text
        arranged = first.json()
        stale = await _put(view_client, view["revision"], [{"id": gid, "agents": [b]}], [a])
        assert stale.status_code == 409, stale.text
        assert stale.json()["current"] == arranged
        assert await _view(view_client) == arranged

    async def test_mid_call_error_leaves_old_layout(self, view_client):
        world = await _owned_world(view_client)
        created = await view_client.post(
            "/api/agents/view/groups", json={"name": "G1", "agents": [world["owner"]]}
        )
        g1 = _group_id(created.json(), "G1")
        view = await _view(view_client)
        before = view["agents"]
        r = await _put(
            view_client, view["revision"],
            [{"id": g1, "agents": [world["owner"], "not-an-agent"]}], [],
        )
        assert r.status_code == 400
        assert (await _view(view_client))["agents"] == before

    async def test_duplicate_id_in_layout_is_400(self, view_client):
        world = await _owned_world(view_client)
        created = await view_client.post("/api/agents/view/groups", json={"name": "G1"})
        g1 = _group_id(created.json(), "G1")
        view = await _view(view_client)
        r = await _put(
            view_client, view["revision"],
            [{"id": g1, "agents": [world["owner"], world["owner"]]}], [],
        )
        assert r.status_code == 400

    async def test_group_of_another_person_is_404(self, view_client):
        from agent_view_helpers import _member_client

        app = view_client._app
        world = await _owned_world(view_client)
        async with await _member_client(app) as member:
            created = await view_client.post("/api/agents/view/groups", json={"name": "Owner G"})
            gid = _group_id(created.json(), "Owner G")
            view = await _view(member)
            r = await _put(member, view["revision"], [{"id": gid, "agents": [world["member"]]}], [])
            assert r.status_code == 404

    async def test_unnamed_agents_keep_their_place(self, view_client):
        a, b = await _two_owned(view_client)
        created = await view_client.post(
            "/api/agents/view/groups", json={"name": "G1", "agents": [a]}
        )
        g1 = _group_id(created.json(), "G1")
        view = await _view(view_client)
        r = await _put(view_client, view["revision"], [{"id": g1, "agents": [b]}], [])
        assert r.status_code == 200, r.text
        after = _by_id(r.json())
        assert after[a]["group_id"] == g1
        assert after[b]["group_id"] == g1

    async def test_unnamed_agent_keeps_a_nonzero_position(self, view_client):
        owner, other = await _two_owned(view_client)
        created = await view_client.post(
            "/api/agents/view/groups", json={"name": "G1", "agents": [owner]}
        )
        g1 = _group_id(created.json(), "G1")
        store = view_client._app.state.agent_view
        uid = view_client._test_admin_uid
        await store._db.execute(
            "UPDATE agent_view SET position = 4 WHERE user_id = ? AND agent_id = ?",
            (uid, owner),
        )
        await store._db.commit()
        view = await _view(view_client)
        r = await _put(view_client, view["revision"], [{"id": g1, "agents": [other]}], [])
        assert r.status_code == 200, r.text
        kept = _by_id(r.json())[owner]
        assert kept["group_id"] == g1
        assert kept["position"] == 4

    async def test_drag_out_of_a_group_clears_it(self, view_client):
        world = await _owned_world(view_client)
        owner = world["owner"]
        created = await view_client.post(
            "/api/agents/view/groups", json={"name": "G1", "agents": [owner]}
        )
        g1 = _group_id(created.json(), "G1")
        view = await _view(view_client)
        assert _by_id(view)[owner]["group_id"] == g1
        r = await _put(view_client, view["revision"], [{"id": g1, "agents": []}], [owner])
        assert r.status_code == 200, r.text
        assert _by_id(r.json())[owner]["group_id"] is None

    async def test_delete_group_keeps_agents(self, view_client):
        a, b = await _two_owned(view_client)
        created = await view_client.post(
            "/api/agents/view/groups",
            json={"name": "G1", "agents": [a, b]},
        )
        gid = _group_id(created.json(), "G1")
        r = await view_client.delete(f"/api/agents/view/groups/{gid}")
        assert r.status_code == 200, r.text
        after = _by_id(r.json())
        assert after[a]["group_id"] is None
        assert after[b]["group_id"] is None


@pytest.mark.asyncio
async def test_group_order_is_saved_and_survives_restart(view_client):
    await _owned_world(view_client)
    ids = []
    for name in ("A", "B", "C"):
        created = await view_client.post("/api/agents/view/groups", json={"name": name})
        ids.append(_group_id(created.json(), name))
    a, b, c = ids
    view = await _view(view_client)
    r = await _put(
        view_client, view["revision"],
        [{"id": c, "agents": []}, {"id": a, "agents": []}], [],
    )
    assert r.status_code == 200, r.text
    assert [g["name"] for g in r.json()["groups"]] == ["C", "A", "B"]
    assert [g["position"] for g in r.json()["groups"]] == [0, 1, 2]
    store = view_client._app.state.agent_view
    await store.close()
    await store.init()
    again = await _view(view_client)
    assert [g["name"] for g in again["groups"]] == ["C", "A", "B"]


@pytest.mark.asyncio
async def test_loose_agents_keep_call_order_and_a_new_agent_is_last(view_client):
    app = view_client._app
    uid = view_client._test_admin_uid
    new_id, _ = await _register_agent(app, display_name="Newcomer", handle="@newcomer", user_id=uid)
    amy, _ = await _register_agent(app, display_name="Amy", handle="@amy", user_id=uid)
    zed, _ = await _register_agent(app, display_name="Zed", handle="@zed", user_id=uid)
    view = await _view(view_client)
    r = await _put(view_client, view["revision"], [], [zed, amy])
    assert r.status_code == 200, r.text
    order = [a["agent_id"] for a in r.json()["agents"] if a["agent_id"] in {amy, zed, new_id}]
    assert order == [zed, amy, new_id], order


@pytest.mark.asyncio
@pytest.mark.parametrize("change", [{"shown_name": "Aaa"}, {"colour": "blue"}, {"hidden": True}])
async def test_changing_an_agent_that_was_never_arranged_does_not_move_it(view_client, change):
    app = view_client._app
    uid = view_client._test_admin_uid
    amy, _ = await _register_agent(app, display_name="Amy", handle="@amy4", user_id=uid)
    zed, _ = await _register_agent(app, display_name="Zed", handle="@zed4", user_id=uid)
    new_id, _ = await _register_agent(app, display_name="Newcomer", handle="@newcomer4", user_id=uid)
    view = await _view(view_client)
    assert (await _put(view_client, view["revision"], [], [zed, amy])).status_code == 200
    r = await view_client.patch(f"/api/agents/view/agents/{new_id}", json=change)
    assert r.status_code == 200, r.text
    order = [a["agent_id"] for a in r.json()["agents"] if a["agent_id"] in {amy, zed, new_id}]
    assert order == [zed, amy, new_id], order
    assert _by_id(r.json())[new_id]["position"] is None


@pytest.mark.asyncio
async def test_create_group_assigns_positions_in_call_order(view_client):
    app = view_client._app
    uid = view_client._test_admin_uid
    amy, _ = await _register_agent(app, display_name="Amy", handle="@amy2", user_id=uid)
    zed, _ = await _register_agent(app, display_name="Zed", handle="@zed2", user_id=uid)
    r = await view_client.post("/api/agents/view/groups", json={"name": "Squad", "agents": [zed, amy]})
    assert r.status_code == 200, r.text
    rows = {row["agent_id"]: row for row in await app.state.agent_view.all_rows(uid)}
    assert rows[zed]["position"] == 0
    assert rows[amy]["position"] == 1
    assert rows[zed]["group_id"] == rows[amy]["group_id"]
    order = [a["agent_id"] for a in r.json()["agents"] if a["agent_id"] in {amy, zed}]
    assert order == [zed, amy]


@pytest.mark.asyncio
async def test_equal_positions_sort_by_shown_name_then_id(view_client):
    app = view_client._app
    uid = view_client._test_admin_uid
    amy, _ = await _register_agent(app, display_name="Amy", handle="@amy3", user_id=uid)
    zed, _ = await _register_agent(app, display_name="Zed", handle="@zed3", user_id=uid)
    view = await _view(view_client)
    placed = await _put(view_client, view["revision"], [], [amy, zed])
    assert placed.status_code == 200, placed.text
    assert (await view_client.patch(
        f"/api/agents/view/agents/{amy}", json={"shown_name": "Zed"}
    )).status_code == 200
    assert (await view_client.patch(
        f"/api/agents/view/agents/{zed}", json={"shown_name": "Amy"}
    )).status_code == 200
    store = app.state.agent_view
    await store._db.execute(
        "UPDATE agent_view SET position = 2 WHERE user_id = ? AND agent_id IN (?, ?)",
        (uid, amy, zed),
    )
    await store._db.commit()
    order = [a["agent_id"] for a in (await _view(view_client))["agents"] if a["agent_id"] in {amy, zed}]
    assert order == [zed, amy], order

@pytest.mark.asyncio
async def test_layout_second_write_failure_rolls_back_every_row(view_client, monkeypatch):
    a, b = await _two_owned(view_client)
    created = await view_client.post("/api/agents/view/groups", json={"name": "G1", "agents": [a]})
    gid = _group_id(created.json(), "G1")
    store = view_client._app.state.agent_view
    before = await dump_view_db(store)
    real = store._db.execute
    state = {"writes": 0}

    def wrapped(sql, *args, **kwargs):
        text = sql if isinstance(sql, str) else ""
        if is_agent_view_row_write(text):
            state["writes"] += 1
            if state["writes"] == 2:
                raise RuntimeError("forced second write failure")
        return real(sql, *args, **kwargs)

    monkeypatch.setattr(store._db, "execute", wrapped)
    view = await _view(view_client)
    failed = False
    try:
        r = await _put(view_client, view["revision"], [{"id": gid, "agents": [b]}], [a])
    except Exception:
        failed = True
    else:
        failed = r.status_code >= 500
    monkeypatch.undo()
    assert failed
    assert state["writes"] == 2
    assert await dump_view_db(store) == before


@pytest.mark.asyncio
async def test_two_layouts_at_one_revision_one_wins(view_client):
    a, b = await _two_owned(view_client)
    view = await _view(view_client)
    rev = view["revision"]
    body_groups = []
    store = view_client._app.state.agent_view
    started = asyncio.Event()
    release = asyncio.Event()
    calls = {"n": 0}
    orig = store.apply_layout

    async def wrapped(*args, **kwargs):
        calls["n"] += 1
        if calls["n"] == 1:
            started.set()
            await release.wait()
        return await orig(*args, **kwargs)

    store.apply_layout = wrapped
    try:
        async def one(ungrouped):
            return await _put(view_client, rev, body_groups, ungrouped)

        first = asyncio.create_task(one([a, b]))
        await started.wait()
        second = asyncio.create_task(one([b, a]))
        for _ in range(200):
            if calls["n"] >= 2:
                break
            await asyncio.sleep(0.01)
        else:
            release.set()
            pytest.fail("second layout never reached the store")
        release.set()
        r1, r2 = await asyncio.gather(first, second)
    finally:
        store.apply_layout = orig
        release.set()
    codes = sorted(r.status_code for r in (r1, r2))
    assert codes == [200, 409], (r1.status_code, r1.text, r2.status_code, r2.text)
    assert (await _view(view_client))["revision"] == rev + 1


@pytest.mark.asyncio
async def test_the_view_and_its_revision_belong_together(view_client, monkeypatch):
    """A read during a layout write shows all of it with its revision, or none of it."""
    app = view_client._app
    owner = view_client._test_admin_uid
    first, _ = await _register_agent(app, display_name="First", handle="@first", user_id=owner)
    second, _ = await _register_agent(app, display_name="Second", handle="@second", user_id=owner)
    r = await _put(view_client, 0, [], [first, second])
    assert r.status_code == 200, r.text
    old = r.json()["revision"]

    store = app.state.agent_view
    written, go_on = asyncio.Event(), asyncio.Event()
    bump = store._bump_locked

    async def slow_bump(user_id):
        written.set()  # the new places are written, the revision is not
        await go_on.wait()
        return await bump(user_id)

    monkeypatch.setattr(store, "_bump_locked", slow_bump)
    put = asyncio.create_task(_put(view_client, old, [], [second, first]))
    await asyncio.wait_for(written.wait(), 10)
    get = asyncio.create_task(view_client.get("/api/agents/view"))
    await asyncio.wait({get}, timeout=1.5)
    go_on.set()
    assert (await put).status_code == 200
    seen = (await get).json()
    order = [a["agent_id"] for a in seen["agents"] if a["agent_id"] in (first, second)]
    assert (seen["revision"], order) in [(old, [first, second]), (old + 1, [second, first])]
