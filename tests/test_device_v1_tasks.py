"""GET /api/device/v1/tasks: the read-only task list for small devices, and the
``tasks:read`` right that only the signed-in owner can switch on."""
from __future__ import annotations

import time

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient

from taos_test_csrf import csrf_event_hooks

PLAIN = "http://testserver:6969"
TLS = "https://testserver:6974"
LIST = "/api/device/v1/tasks"


def _bearer(tok):
    return {"Authorization": f"Bearer {tok}"}


class Rig:
    def __init__(self, app, admin):
        self.app, self.admin = app, admin
        self.admin_id = app.state.auth.find_user("admin")["id"]
        self.projects = app.state.project_store
        self.tasks = app.state.project_task_store

    def person(self, name):
        auth = self.app.state.auth
        code = auth.add_user_invite(name, "admin")
        auth.complete_invite(name, code, name.title(), "", "testpass123")
        uid = auth.find_user(name)["id"]
        token = auth.create_session(user_id=uid, long_lived=True)
        return uid, AsyncClient(
            transport=ASGITransport(app=self.app), base_url=PLAIN,
            cookies={"taos_session": token}, event_hooks=csrf_event_hooks())

    async def project(self, owner, name):
        return (await self.projects.create_project(
            name=name, slug=name.lower().replace(" ", "-"), created_by=owner, user_id=owner))["id"]

    async def task(self, pid, title, **kw):
        return (await self.tasks.create_task(pid, title, created_by="someone", **kw))["id"]

    async def sql(self, sql, *params):
        await self.tasks._db.execute(sql, params)
        await self.tasks._db.commit()

    async def device(self, uid, *, right=True, platform="embedded"):
        from tinyagentos.device_scopes import default_scopes

        scopes = set(default_scopes(platform)) | ({"tasks:read"} if right else set())
        return await self.app.state.device_store.register(
            user_id=uid, platform=platform, scopes=scopes)

    async def get(self, device, query="", base=TLS):
        async with AsyncClient(transport=ASGITransport(app=self.app), base_url=base) as c:
            return await c.get(LIST + query, headers=_bearer(device["scoped_token"]))

    async def titles(self, device):
        r = await self.get(device)
        assert r.status_code == 200, r.text
        return [t["title"] for t in r.json()["tasks"]]


@pytest_asyncio.fixture
async def rig(app, client):
    return Rig(app, client)


@pytest.mark.asyncio
async def test_a_second_user_and_an_admin_see_only_their_own(rig):
    bob_id, bob = rig.person("bob")
    async with bob:
        await rig.task(await rig.project(bob_id, "Bobs private"), "bob secret")
    await rig.task(await rig.project(rig.admin_id, "Mine"), "admin own")
    # a project from before projects had owners: nobody's, so no device sees it
    await rig.task((await rig.projects.create_project(
        name="Legacy", slug="legacy", created_by="x"))["id"], "ownerless")
    assert await rig.titles(await rig.device(rig.admin_id)) == ["admin own"]
    assert await rig.titles(await rig.device(bob_id)) == ["bob secret"]


@pytest.mark.asyncio
async def test_a_person_without_projects_gets_an_empty_list(rig):
    bob_id, bob = rig.person("bob")
    async with bob:
        await rig.task(await rig.project(rig.admin_id, "Mine"), "admin own")
        r = await rig.get(await rig.device(bob_id))
    body = r.json()
    assert (body["tasks"], body["truncated"], body["next"]) == ([], False, None)


@pytest.mark.asyncio
@pytest.mark.parametrize("platform", ["embedded", "ios", "android", "watchos", "wearos", "linux"])
async def test_no_device_has_the_right_without_being_given_it(rig, platform):
    device = await rig.app.state.device_store.register(user_id=rig.admin_id, platform=platform)
    r = await rig.get(device)
    assert r.status_code == 403, r.text
    assert r.json()["detail"] == {"error": "device_scope_missing", "scope": "tasks:read"}


@pytest.mark.asyncio
async def test_an_earlier_paired_device_gets_it_only_from_its_owner(rig):
    store = rig.app.state.device_store
    device = await rig.device(rig.admin_id, right=False, platform="ios")
    await store._db.execute("UPDATE devices SET scopes = NULL WHERE device_id = ?",
                            (device["device_id"],))
    await store._db.commit()
    assert (await rig.get(device)).status_code == 403
    url = f"/api/devices/{device['device_id']}/tasks-read"
    bob_id, bob = rig.person("bob")
    async with bob:
        assert (await bob.put(url, json={"enabled": True})).status_code == 404
    auth = rig.app.state.auth
    for token in (auth.get_local_token(), auth.mint_agent_local_token("helper"),
                  device["scoped_token"]):
        async with AsyncClient(transport=ASGITransport(app=rig.app), base_url=PLAIN) as c:
            r = await c.put(url, json={"enabled": True}, headers=_bearer(token))
        assert r.status_code in (401, 403), r.text
    assert (await rig.get(device)).status_code == 403

    from tinyagentos.device_scopes import LEGACY_SCOPES
    r = await rig.admin.put(url, json={"enabled": True})
    assert r.status_code == 200, r.text
    assert r.json() == {"device_id": device["device_id"], "tasks_read": True,
                        "scopes": sorted(LEGACY_SCOPES | {"tasks:read"})}
    assert (await rig.get(device)).status_code == 200
    r = await rig.admin.put(url, json={"enabled": False})
    assert r.json()["scopes"] == sorted(LEGACY_SCOPES)
    assert (await rig.get(device)).status_code == 403


@pytest.mark.asyncio
async def test_embedded_needs_the_tls_listener(rig):
    device = await rig.device(rig.admin_id)
    r = await rig.get(device, base=PLAIN)
    assert r.json()["detail"] == {"error": "device_tls_required"}


@pytest.mark.asyncio
async def test_states_mine_agents_and_exact_fields(rig):
    pid = await rig.project(rig.admin_id, "Alpha")
    registry = rig.app.state.agent_registry
    await registry.init()
    rig.app.state.config.agents = [{"name": "builder"}]
    record = await registry.register(framework="openclaw", display_name="Reg Agent",
                                     user_id=rig.admin_id)
    blocker = await rig.task(pid, "the blocker", body="sentinel body")
    await rig.task(pid, "waits", labels=[f"blocked-on:{blocker}"])
    mine = await rig.task(pid, "for me " + "x" * 200, assignee_id=rig.admin_id)
    for title, who in (("by registry agent", record["canonical_id"]),
                       ("by named agent", "builder"), ("by a stranger", "other-person-id"),
                       ("by me", rig.admin_id)):
        await rig.tasks.claim_task(await rig.task(pid, title), who)
    await rig.sql("UPDATE project_tasks SET status = 'parked' WHERE id = ?",
                  await rig.task(pid, "parked one"))
    await rig.sql("UPDATE project_tasks SET status = 'quarantined' WHERE id = ?",
                  await rig.task(pid, "quarantined one"))
    await rig.sql("UPDATE project_tasks SET status = 'cancelled' WHERE id = ?",
                  await rig.task(pid, "cancelled one"))
    fresh = await rig.task(pid, "done today", assignee_id=rig.admin_id)
    await rig.tasks.close_task(fresh, "someone")
    old = await rig.task(pid, "done long ago")
    await rig.tasks.close_task(old, "someone")
    await rig.sql("UPDATE project_tasks SET closed_at = ? WHERE id = ?", time.time() - 90000, old)

    r = await rig.get(await rig.device(rig.admin_id))
    await registry.close()
    assert r.status_code == 200, r.text
    body = r.json()
    assert set(body) == {"tasks", "server_time", "truncated", "next"}
    assert abs(body["server_time"] - time.time()) < 60 and body["truncated"] is False
    got = {t["title"][:20]: (t["state"], t["agent"], t["mine"], t["blocked_by"]) for t in body["tasks"]}
    assert got == {
        "the blocker": ("todo", None, False, None),
        "waits": ("blocked", None, False, "the blocker"),
        "for me " + "x" * 13: ("todo", None, True, None),
        "by registry agent": ("doing", "Reg Agent", False, None),
        "by named agent": ("doing", "builder", False, None),
        "by a stranger": ("doing", None, False, None),
        "by me": ("doing", None, True, None),
        "parked one": ("blocked", None, False, "parked"),
        "quarantined one": ("blocked", None, False, "quarantined"),
        "done today": ("done", None, False, None),
    }
    first = next(t for t in body["tasks"] if t["id"] == mine)
    assert set(first) == {"id", "title", "project_id", "project_name", "state", "agent",
                          "mine", "updated_at", "blocked_by"}
    assert len(first["title"]) == 120 and first["project_id"] == pid
    assert first["project_name"] == "Alpha" and type(first["updated_at"]) is int
    assert "sentinel" not in r.text and "other-person-id" not in r.text


@pytest.mark.asyncio
async def test_ten_thousand_tasks_come_in_pages_of_50_newest_first(rig):
    pid = await rig.project(rig.admin_id, "Big")
    now = time.time()
    await rig.tasks._db.executemany(
        "INSERT INTO project_tasks (id, project_id, title, created_by, created_at, updated_at) "
        "VALUES (?, ?, ?, 'x', ?, ?)",
        # pairs share a timestamp, so the page boundary falls inside a tie
        [(f"tsk-{i:05d}", pid, f"t{i}", now, now - (i + 1) // 2) for i in range(10_000)])
    await rig.tasks._db.commit()
    device = await rig.device(rig.admin_id)
    seen, stamps, query, pages = [], [], "", 0
    while True:
        r = await rig.get(device, query)
        assert r.status_code == 200, r.text
        body = r.json()
        assert len(body["tasks"]) <= 50 and len(r.content) < 32 * 1024
        seen += [t["id"] for t in body["tasks"]]
        stamps += [t["updated_at"] for t in body["tasks"]]
        pages += 1
        if not body["truncated"]:
            assert body["next"] is None
            break
        query = f"?next={body['next']}"
    assert pages == 200 and len(set(seen)) == 10_000 == len(seen)
    assert stamps == sorted(stamps, reverse=True)


@pytest.mark.asyncio
@pytest.mark.parametrize("bad", ["x", "1:", ":a", "nan:a", "1:a:b c"])
async def test_a_bad_cursor_is_refused(rig, bad):
    r = await rig.get(await rig.device(rig.admin_id), f"?next={bad}")
    assert r.status_code == 422, r.text


@pytest.mark.asyncio
async def test_each_blocker_is_looked_up_by_its_id(rig):
    from tinyagentos.device_tasks import _BLOCKERS_SQL

    cur = await rig.tasks._db.execute("EXPLAIN QUERY PLAN " + _BLOCKERS_SQL, ('["x"]',))
    steps = [row[-1] for row in await cur.fetchall()]
    blocker_steps = [s for s in steps if s.startswith(("SEARCH bt ", "SCAN bt"))]
    assert len(blocker_steps) == 2 and all("(id=?" in s for s in blocker_steps), steps


@pytest.mark.asyncio
async def test_long_project_and_agent_names_are_cut(rig):
    pid = await rig.project(rig.admin_id, "p" * 5001)
    rig.app.state.config.agents = [{"name": "a" * 500}]
    await rig.tasks.claim_task(await rig.task(pid, "one"), "a" * 500)
    await rig.app.state.agent_registry.init()
    r = await rig.get(await rig.device(rig.admin_id))
    await rig.app.state.agent_registry.close()
    task = r.json()["tasks"][0]
    assert (task["project_name"], task["agent"]) == ("p" * 120, "a" * 120)


@pytest.mark.asyncio
@pytest.mark.parametrize("status", ["archived", "deleted"])
async def test_tasks_of_a_project_that_is_put_away_are_not_shown(rig, status):
    pid = await rig.project(rig.admin_id, "Old")
    await rig.task(pid, "old work")
    device = await rig.device(rig.admin_id)
    assert await rig.titles(device) == ["old work"]
    await rig.projects.set_status(pid, status)
    assert await rig.titles(device) == []


@pytest.mark.asyncio
async def test_a_blocker_in_another_persons_project_is_not_named(rig):
    bob_id, bob = rig.person("bob")
    async with bob:
        theirs = await rig.task(await rig.project(bob_id, "Bobs"), "bob secret")
    mine = await rig.project(rig.admin_id, "Mine")
    await rig.task(mine, "by label", labels=[f"blocked-on:{theirs}"])
    linked = await rig.task(mine, "by link")
    await rig.sql(
        "INSERT INTO task_relationships (id, project_id, from_task_id, to_task_id, kind,"
        " created_by, created_at) VALUES ('rel-1', ?, ?, ?, 'blocks', 'x', 0)",
        mine, linked, theirs)
    r = await rig.get(await rig.device(rig.admin_id))
    assert [t["blocked_by"] for t in r.json()["tasks"]] == [None, None]
    assert "bob secret" not in r.text
    assert {t["title"]: t["state"] for t in r.json()["tasks"]}["by link"] == "blocked"


@pytest.mark.asyncio
async def test_switching_the_right_needs_the_csrf_token(rig):
    device = await rig.device(rig.admin_id, right=False)
    token = rig.app.state.auth.create_session(user_id=rig.admin_id, long_lived=True)
    async with AsyncClient(transport=ASGITransport(app=rig.app), base_url=PLAIN,
                           cookies={"taos_session": token}) as c:
        r = await c.put(f"/api/devices/{device['device_id']}/tasks-read", json={"enabled": True})
    assert r.status_code == 403, r.text
    assert (await rig.get(device)).status_code == 403
