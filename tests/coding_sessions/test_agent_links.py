"""Which machine an agent runs on: who may say so, and what a device sees."""
from __future__ import annotations

import asyncio

import pytest
import pytest_asyncio
from test_container_requests import _register_active, _wire

from tinyagentos.coding_live import link_agent as command
from tinyagentos.coding_live.agent_sessions import link_agent, link_new_container, sessions_with_agents

from .conftest import full, row
from .test_worker_containers import _UUID, _cred, _fetch, _paired, _take, hub_dir  # noqa: F401

pytestmark = pytest.mark.asyncio

LINKS = "/api/coding-sessions/collector/agent-links"


@pytest_asyncio.fixture
async def agents(live):
    registry = live.app.state.agent_registry
    if registry._db is None:
        await registry.init()

    async def make(name="builder", owner=None, origin="taos-internal"):
        return (await registry.register(
            framework="claude", display_name=name, handle=f"@{name}",
            user_id=owner or live.admin_id, origin=origin))["canonical_id"]

    return make


async def _seen(live, user_id=None):
    r = await live.get_list(await live.device(user_id or live.admin_id))
    assert r.status_code == 200, r.text
    return r.json()["sessions"]


async def _container(live, name="leads"):
    """A managed container that sends its list: its record's id, its credential."""
    key = await _paired(live)
    rid = (await _take(live, container=name)).json()["id"]
    return rid, _cred(await _fetch(live, key, rid, instance=_UUID)), key


async def test_one_agent_and_one_session_on_a_machine_belong_together(live, agents):
    agent = await agents()
    made = await live.collector(live.admin)
    await live.sync(made["credential"], full(row()))
    assert [(s["agent_id"], s["agents"]) for s in await _seen(live)] == [(None, [])]
    r = await live.admin.put(f"{LINKS}/{agent}", json={"machine": "workbench"})
    assert r.status_code == 200, r.text
    assert [(s["agent_id"], s["agents"]) for s in await _seen(live)] == [(agent, [agent])]


async def test_with_several_nobody_guesses(live, agents):
    one, two = await agents("one"), await agents("two")
    made = await live.collector(live.admin)
    await live.sync(made["credential"], full(row("1"), row("2")))
    await live.admin.put(f"{LINKS}/{one}", json={"machine": "workbench"})
    assert [(s["agent_id"], s["agents"]) for s in await _seen(live)] == [(None, [one])] * 2
    await live.sync(made["credential"], full(row("1")))
    await live.admin.put(f"{LINKS}/{two}", json={"machine": "workbench"})
    assert [(s["agent_id"], s["agents"]) for s in await _seen(live)] == [(None, sorted([one, two]))]


async def test_nobody_links_what_is_not_theirs(live, agents):
    other_id, other = live.person("mallory")
    mine, theirs = await agents("mine"), await agents("theirs", owner=other_id)
    await live.collector(live.admin, "workbench")
    await live.collector(other, "laptop")
    rid, _, _ = await _container(live)
    for who, agent, body in (
        (other, mine, {"machine": "laptop"}), (other, theirs, {"machine": "workbench"}),
        (other, theirs, {"container_id": rid}), (live.admin, theirs, {"container_id": rid}),
        (live.admin, mine, {"machine": "laptop"}), (live.admin, "nobody", {"machine": "workbench"}),
        (live.admin, mine, {"machine": "workbench", "container_id": rid}),
    ):
        assert (await who.put(f"{LINKS}/{agent}", json=body)).status_code == 404, body
    assert await live.app.state.coding_live_store.agent_links(live.admin_id) == {}
    async with live.anon() as c:
        assert (await c.put(f"{LINKS}/{mine}", json={"machine": "workbench"})).status_code == 401
        token = {"Authorization": f"Bearer {live.app.state.auth.get_local_token()}"}
        assert (await c.put(f"{LINKS}/{mine}", json={"machine": "workbench"},
                            headers=token)).status_code == 403


async def test_a_machine_cannot_claim_an_agent(live, agents):
    agent = await agents()
    made = await live.collector(live.admin)
    for extra in ({"agent_id": agent}, {"agents": [agent]}, {"canonical_id": agent}):
        assert (await live.sync(made["credential"], full(row(**extra)))).status_code == 422
    # Nor by a name that is the same.
    await live.sync(made["credential"], full(row(project="builder")))
    assert [s["agent_id"] for s in await _seen(live)] == [None]


async def test_taos_links_a_container_until_the_owner_decides(live, agents):
    agent, state = await agents(), live.app.state
    rid, credential, _ = await _container(live)
    await live.sync(credential, full(row()))
    assert await link_agent(state, agent, container_id=rid) == ""
    assert [s["agent_id"] for s in await _seen(live)] == [agent]
    # The owner takes it away: it stays away, whoever asks.
    assert (await live.admin.put(f"{LINKS}/{agent}", json={})).json() == {"linked": False}
    assert await link_agent(state, agent, container_id=rid) == "the owner has decided"
    assert [s["agent_id"] for s in await _seen(live)] == [None]
    # And back by the owner alone.
    await live.admin.put(f"{LINKS}/{agent}", json={"container_id": rid})
    assert [s["agent_id"] for s in await _seen(live)] == [agent]


async def test_taos_links_only_containers_and_only_of_the_same_owner(live, agents):
    other_id, _ = live.person("mallory")
    state = live.app.state
    rid, _, _ = await _container(live)
    await live.collector(live.admin)
    assert await link_agent(state, await agents("a", owner=other_id), container_id=rid) == "no such container"
    assert await link_agent(state, await agents("b"), machine="workbench") == "one container or one machine"
    gone = await agents("c")
    await state.agent_registry.revoke(gone)
    assert await link_agent(state, gone, container_id=rid) == "no such agent"


async def test_a_container_keeps_its_link_with_a_new_credential(live, agents):
    agent = await agents()
    rid, _, key = await _container(live)
    await live.admin.put(f"{LINKS}/{agent}", json={"container_id": rid})
    renewed = _cred(await _fetch(live, key, rid, instance=_UUID))
    await live.sync(renewed, full(row()))
    assert [s["agent_id"] for s in await _seen(live)] == [agent]


async def test_a_removed_machine_takes_its_link_along(live, agents):
    agent = await agents()
    made = await live.collector(live.admin)
    await live.admin.put(f"{LINKS}/{agent}", json={"machine": "workbench"})
    await live.admin.delete(f"/api/coding-sessions/collector/credentials/{made['collector_id']}")
    again = await live.collector(live.admin)  # another machine under the same name
    await live.sync(again["credential"], full(row()))
    assert [s["agent_id"] for s in await _seen(live)] == [None]


async def test_a_revoked_agent_is_linked_to_nothing(live, agents):
    agent = await agents()
    made = await live.collector(live.admin)
    await live.sync(made["credential"], full(row()))
    await live.admin.put(f"{LINKS}/{agent}", json={"machine": "workbench"})
    await live.app.state.agent_registry.revoke(agent)
    assert [(s["agent_id"], s["agents"]) for s in await _seen(live)] == [(None, [])]


async def test_a_new_container_is_linked_when_taos_makes_it(live, agents):
    agent, state = await agents(), live.app.state
    made = await state.app_containers.create(name="taos-agent-x", runtime="lxc", created_by="user")
    # As the creation hook records it here: under its own name, owned by nobody yet.
    await state.app_containers._db.execute(
        "UPDATE app_containers SET backend_ref = name WHERE id = ?", (made["id"],))
    assert await link_new_container(state, agent, "taos-agent-y") == "no such container"
    assert await link_new_container(state, agent, "taos-agent-x") == ""
    links = await state.coding_live_store.agent_links(live.admin_id)
    assert links[agent] == {"container_id": made["id"], "machine": "", "project": "", "set_by": "taos"}
    # By hand such a container is nobody's, so nothing can be linked to it.
    assert await link_agent(state, await agents("b"), container_id=made["id"]) == "no such container"


async def test_the_route_that_makes_a_container_links_its_agent(live, monkeypatch, tmp_path):
    env, state = await _wire(live.admin, monkeypatch, tmp_path), live.app.state

    async def create(self, *, name, image):  # as the creation hook does
        await state.app_containers.create(name=name, runtime="lxc", backend_ref=name, created_by="user")
        return {"success": True, "name": name}

    async def set_env(self, name, key, value):
        return {"success": True}

    monkeypatch.setattr("tinyagentos.routes.container_requests.LXCBackend.create_container", create)
    monkeypatch.setattr("tinyagentos.routes.container_requests.LXCBackend.set_env", set_env)
    try:
        agent = await _register_active(env)
        headers = {"Authorization": f"Bearer {env.agent_token(agent)}"}
        async with live.anon() as c:
            asked = await c.post("/api/containers/requests", headers=headers, json={"reason": "work"})
            made = await c.post(
                f"/api/containers/requests/{asked.json()['request_id']}/provision", headers=headers)
        assert made.status_code == 200, made.text
        record = (await state.app_containers.list(node="local"))[0]
        assert await state.coding_live_store.agent_links(live.admin_id) == {
            agent: {"container_id": record["id"], "machine": "", "project": "", "set_by": "taos"}}
    finally:
        await env.close()


async def test_the_owner_sees_agents_machines_and_who_set_what(live, agents):
    other_id, other = live.person("mallory")
    agent, _ = await agents("builder"), await agents("secret", owner=other_id)
    rid, _, _ = await _container(live)
    await live.collector(live.admin)
    await link_agent(live.app.state, agent, container_id=rid)
    body = (await live.admin.get(LINKS)).json()
    assert body["agents"] == [
        {"id": agent, "name": "builder", "container_id": rid, "machine": "", "project": "", "set_by": "taos"}]
    assert {(p["container_id"], p["machine"]) for p in body["places"]} == {(rid, ""), ("", "workbench")}
    assert (await other.get(LINKS)).json()["places"] == []


async def test_a_removed_person_leaves_no_link(live, agents):
    uid, person = live.person("mallory")
    agent = await agents("theirs", owner=uid)
    await live.collector(person)
    await person.put(f"{LINKS}/{agent}", json={"machine": "workbench"})
    store = live.app.state.coding_live_store
    assert await store.agent_links(uid)
    await store.remove_user(uid)
    assert await store.agent_links(uid) == {}


async def test_the_command_asks_the_same_questions(live, agents, capsys):
    other_id, _ = live.person("mallory")
    mine, theirs = await agents("mine"), await agents("theirs", owner=other_id)
    rid, _, _ = await _container(live)
    data = live.app.state.auth.data_dir
    assert await command.run(data, theirs, rid) == "no such container"
    assert await command.run(data, mine, rid) == ""
    assert (await live.app.state.coding_live_store.agent_links(live.admin_id))[mine]["set_by"] == "taos"
    await live.admin.put(f"{LINKS}/{mine}", json={})
    assert await command.run(data, mine, rid) == "the owner has decided"
    assert "not the data folder" in await command.run(data / "nothing", mine, rid)


async def test_an_agent_with_a_live_session_is_listed_without_a_message(live, agents, monkeypatch):
    import tinyagentos.device_agents as listed

    async def silent(since, headers=None):
        return []

    monkeypatch.setattr(listed, "_fetch_bus", silent)
    live.app.state.device_agent_seen = None
    agent = await agents()
    made = await live.collector(live.admin)
    await live.sync(made["credential"], full(row()))
    device = await live.device(live.admin_id)

    async def state():
        async with live.anon("https://testserver:6974") as c:
            r = await c.get("/api/device/v1/state",
                            headers={"Authorization": f"Bearer {device['scoped_token']}"})
        return [a for a in r.json()["agents"] if agent in a["ids"]]

    assert await state() == []
    await live.admin.put(f"{LINKS}/{agent}", json={"machine": "workbench"})
    assert [(a["name"], a["last_seen"]) for a in await state()] == [("builder", None)]

    async def broken(user_id):
        raise OSError("disk")

    monkeypatch.setattr(live.app.state.coding_live_store, "sessions_and_links", broken)
    async with live.anon("https://testserver:6974") as c:
        r = await c.get("/api/device/v1/state",
                        headers={"Authorization": f"Bearer {device['scoped_token']}"})
    assert r.status_code == 200


_SEATS = ("Work", "omp-strata", "taosmd", "website", "mobile", "tuiui")


async def _six(live, agents):
    """Six agents with a session each in one container, linked by taOS to their folders."""
    rid, credential, _ = await _container(live)
    ids = {p: await agents(f"seat-{i}") for i, p in enumerate(_SEATS)}
    for project, agent in ids.items():
        assert await link_agent(live.app.state, agent, container_id=rid, project=project) == ""
    rows = {p: row(str(i), project=p, tool_pid=100 + i, tool_started=5.0) for i, p in enumerate(_SEATS)}
    await live.sync(credential, full(*rows.values()))
    return rid, credential, ids, rows


async def _whose(live):
    return {s["project"]: s["agent_id"] for s in await _seen(live)}


async def test_six_agents_in_one_container_each_have_their_session(live, agents):
    rid, _, ids, _ = await _six(live, agents)
    assert await _whose(live) == ids
    # One more on the whole machine: now nobody can say.
    await live.admin.put(f"{LINKS}/{await agents('all')}", json={"container_id": rid})
    assert set((await _whose(live)).values()) == {None}


async def test_a_session_that_goes_to_another_folder_takes_no_page_along(live, agents):
    _, credential, ids, rows = await _six(live, agents)
    moved = {**rows["Work"], "project": "taosmd"}
    others = [r for p, r in rows.items() if p not in ("Work", "taosmd")]
    await live.sync(credential, full(moved, rows["taosmd"], *others))
    seen = await _seen(live)
    assert [s["agent_id"] for s in seen if s["project"] == "taosmd"] == [None, None]
    assert {s["agent_id"] for s in seen} == {None, *(ids[p] for p in _SEATS if p not in ("Work", "taosmd"))}
    # Also when the other one has ended, or when both change places.
    await live.sync(credential, full(moved, *others))
    assert (await _whose(live))["taosmd"] is None
    await live.sync(credential, full(moved, rows["taosmd"], *others))
    await live.sync(credential, full(moved, {**rows["taosmd"], "project": "Work"}, *others))
    assert (await _whose(live))["taosmd"] is None and (await _whose(live))["Work"] is None
    # A folder that is nobody's changes nothing, and another process is another session.
    await live.sync(credential, full({**rows["Work"], "project": "elsewhere"}, rows["taosmd"]))
    assert await _whose(live) == {"elsewhere": ids["Work"], "taosmd": ids["taosmd"]}
    await live.sync(credential, full({**moved, "tool_pid": 999}))
    assert await _whose(live) == {"taosmd": ids["taosmd"]}


async def test_a_session_from_nowhere_does_not_become_the_agents(live, agents):
    _, credential, ids, rows = await _six(live, agents)
    stranger = row("9", project="other", tool_pid=9, tool_started=5.0)
    await live.sync(credential, full(stranger))
    await live.sync(credential, full({**stranger, "project": "Work"}))
    assert [(s["agent_id"], s["agents"]) for s in await _seen(live)] == [(None, [ids["Work"]])]


async def test_a_project_makes_no_link(live, agents):
    agent = await agents("Work")
    rid, credential, _ = await _container(live)
    await live.sync(credential, full(row(project="Work")))
    assert [(s["agent_id"], s["agents"]) for s in await _seen(live)] == [(None, [])]
    for body in ({"project": "Work"}, {"container_id": rid, "project": "../x"},
                 {"container_id": rid, "project": "a" * 500}):
        assert (await live.admin.put(f"{LINKS}/{agent}", json=body)).status_code == 404, body
    assert await live.app.state.coding_live_store.agent_links(live.admin_id) == {}


async def test_the_owner_chooses_a_folder_where_several_run(live, agents):
    agent = await agents()
    made = await live.collector(live.admin)
    await live.sync(made["credential"], full(row("1", project="b")))

    async def projects():
        return (await live.admin.get(LINKS)).json()["places"][0]["projects"]

    assert await projects() == []
    await live.sync(made["credential"], full(
        row("1", project="b"), row("2", project="a"), row("3", project="a"), row("4", project=None)))
    assert await projects() == ["a", "b"]
    r = await live.admin.put(f"{LINKS}/{agent}", json={"machine": "workbench", "project": "b"})
    assert r.json() == {"linked": True}
    assert (await live.admin.get(LINKS)).json()["agents"][0]["project"] == "b"
    assert [s["agent_id"] for s in await _seen(live) if s["project"] == "b"] == [agent]
    # The whole machine again: the folder is forgotten.
    await live.admin.put(f"{LINKS}/{agent}", json={"machine": "workbench"})
    assert (await live.admin.get(LINKS)).json()["agents"][0]["project"] == ""


async def test_the_command_takes_a_project(live, agents):
    agent = await agents()
    rid, _, _ = await _container(live)
    data = live.app.state.auth.data_dir
    assert await command.run(data, agent, rid, "a/b") == "not a folder name"
    assert await command.run(data, agent, rid, "Work") == ""
    assert (await live.app.state.coding_live_store.agent_links(live.admin_id))[agent]["project"] == "Work"


async def test_links_and_sessions_from_before_stay_as_they_were(live, agents):
    agent, store = await agents(), live.app.state.coding_live_store
    made = await live.collector(live.admin)
    await live.admin.put(f"{LINKS}/{agent}", json={"machine": "workbench"})
    await live.sync(made["credential"], full(row(project="Work")))
    await store._db.execute("ALTER TABLE coding_live_agent_links DROP COLUMN project")
    await store._db.execute("ALTER TABLE coding_live_sessions DROP COLUMN first_project")
    await store._post_init()
    await store._post_init()
    assert [s["agent_id"] for s in await _seen(live)] == [agent]
    assert (await store.agent_links(live.admin_id))[agent]["project"] == ""
    await live.admin.put(f"{LINKS}/{agent}", json={"machine": "workbench", "project": "Work"})
    assert [s["agent_id"] for s in await _seen(live)] == [agent]


async def test_a_session_from_a_home_folder_does_not_become_the_agents(live, agents):
    _, credential, ids, rows = await _six(live, agents)
    # A home folder has no name that is sent.
    began = row("9", project=None, tool_pid=9, tool_started=5.0)
    await live.sync(credential, full(began))
    await live.sync(credential, full({**began, "project": "Work"}))
    assert [(s["agent_id"], s["agents"]) for s in await _seen(live)] == [(None, [ids["Work"]])]


async def test_the_list_and_the_links_are_of_one_moment(live, agents, monkeypatch):
    _, _, ids, _ = await _six(live, agents)
    store = live.app.state.coding_live_store
    read, started = store._all, []

    async def change():
        await store._db.execute("DELETE FROM coding_live_sessions WHERE project = 'taosmd'")
        await store._db.execute(
            "UPDATE coding_live_sessions SET project = 'taosmd', first_project = 'taosmd' WHERE project = 'Work'")

    async def slow(sql, params=()):
        out = await read(sql, params)
        if "AS shown" in sql and not started:
            started.append(asyncio.ensure_future(store._write(change, what="test")))
            await asyncio.sleep(0.3)
        return out

    monkeypatch.setattr(store, "_all", slow)
    seen = {s["project"]: s["agent_id"] for s in await sessions_with_agents(live.app.state, live.admin_id)}
    await started[0]
    assert seen == ids  # as it was before, not half of each
    assert (await _whose(live))["taosmd"] == ids["taosmd"]


async def test_an_agent_that_joined_twice(live, agents, monkeypatch):
    old = await agents("builder")
    new = (await live.app.state.agent_registry.register(
        framework="claude", display_name="builder", handle="@builder-2",
        user_id=live.admin_id, origin="taos-internal"))["canonical_id"]
    await live.collector(live.admin)
    assert len((await live.admin.get(LINKS)).json()["agents"]) == 1
    # Asked under either id: the page shows what counts.
    for one in (old, new):
        await live.admin.put(f"{LINKS}/{one}", json={"machine": "workbench"})
        assert [a["machine"] for a in (await live.admin.get(LINKS)).json()["agents"]] == ["workbench"]
    # Both at the same moment: one of them holds the link, never none.
    store = live.app.state.coding_live_store
    write = store._write

    async def slow(work, *, what):
        out = await write(work, what=what)
        await asyncio.sleep(0.1)
        return out

    monkeypatch.setattr(store, "_write", slow)
    await asyncio.gather(*(live.admin.put(f"{LINKS}/{one}", json={"machine": "workbench"}) for one in (old, new)))
    assert sorted(v["machine"] for v in (await store.agent_links(live.admin_id)).values()) == ["", "workbench"]


async def test_the_time_of_a_step_stays_when_the_machines_clock_is_ahead(live, monkeypatch):
    made = await live.collector(live.admin)
    now = [1_800_000_000.0]
    monkeypatch.setattr("tinyagentos.coding_live.store._clock", lambda: now[0])
    ahead = {"activity": "edit", "activity_since": "2027-01-15T08:01:00Z"}  # a minute ahead

    async def since():
        rows = await live.app.state.coding_live_store.list_sessions(live.admin_id)
        return rows[0]["activity_since"]

    await live.sync(made["credential"], full(row(**ahead)))
    first = await since()
    assert first == "2027-01-15T08:00:00Z"
    for later in (20, 200):  # also once our own clock has passed it
        now[0] = 1_800_000_000.0 + later
        await live.sync(made["credential"], full(row(**ahead)))
        assert await since() == first
    await live.sync(made["credential"], full(row(**{**ahead, "activity_since": "2027-01-15T08:02:00Z"})))
    assert await since() == "2027-01-15T08:02:00Z"  # the next step
