"""tsk-jn37rt: append-only card history events.

Every task mutation writes one event per changed field into ``task_events``
(never updated, never deleted), the history is readable newest-first through
``GET /api/projects/{id}/tasks/{tid}/history``, and ``POST .../revert``
restores a field's before value as a NEW event owned by the reverter.
Existing databases upgrade in place and their pre-existing cards get one
``imported`` event each.
"""
from __future__ import annotations

import contextlib
import json
import sqlite3

import pytest

from tinyagentos.projects.task_store import ProjectTaskStore


async def _store(tmp_path, **kw):
    s = ProjectTaskStore(tmp_path / "projects.db", **kw)
    await s.init()
    return s


async def _events(s, task_id):
    async with s._read(
        "SELECT * FROM task_events WHERE task_id = ? ORDER BY ts ASC, id ASC",
        (task_id,),
    ) as cur:
        rows = await cur.fetchall()
        keys = [d[0] for d in cur.description]
    return [dict(zip(keys, r)) for r in rows]


async def _claim_then_release(s, t):
    """Claim then release: release only acts on a claimed card."""
    assert await s.claim_task(t["id"], "bob")
    return await s.release_task(t["id"], "bob", strike=False)


# ---------------------------------------------------------------- schema + create


@pytest.mark.asyncio
async def test_create_writes_one_created_event(tmp_path):
    s = await _store(tmp_path)
    t = await s.create_task("prj-1", "Fix the thing", "alice")
    evs = await _events(s, t["id"])
    assert len(evs) == 1
    e = evs[0]
    assert e["action"] == "task.created"
    assert e["task_id"] == t["id"]
    assert e["project_id"] == "prj-1"
    assert e["actor_id"] == "alice"
    assert e["actor_kind"] == "human"
    assert e["field"] is None
    assert json.loads(e["after_json"]) == {"title": "Fix the thing"}
    assert e["before_json"] is None
    await s.close()


@pytest.mark.asyncio
async def test_update_writes_one_event_per_changed_field(tmp_path):
    s = await _store(tmp_path)
    t = await s.create_task("prj-1", "Old title", "alice", body="old body", priority=0)
    await s.update_task(
        t["id"], title="New title", body="new body", priority=3,
        labels=["bug"], assignee_id="bob",
    )
    evs = [e for e in await _events(s, t["id"]) if e["action"] == "task.updated"]
    by_field = {e["field"]: e for e in evs}
    assert set(by_field) == {"title", "body", "priority", "labels", "assignee_id"}
    assert by_field["title"]["before_json"] is not None
    assert json.loads(by_field["title"]["before_json"]) == "Old title"
    assert json.loads(by_field["title"]["after_json"]) == "New title"
    assert json.loads(by_field["body"]["before_json"]) == "old body"
    assert json.loads(by_field["body"]["after_json"]) == "new body"
    assert json.loads(by_field["priority"]["before_json"]) == 0
    assert json.loads(by_field["priority"]["after_json"]) == 3
    assert json.loads(by_field["labels"]["before_json"]) == []
    assert json.loads(by_field["labels"]["after_json"]) == ["bug"]
    assert json.loads(by_field["assignee_id"]["before_json"]) is None
    assert json.loads(by_field["assignee_id"]["after_json"]) == "bob"
    for e in evs:
        # Store-level calls carry no verified identity: the default actor is
        # 'system' (routes pass the resolved actor explicitly).
        assert e["actor_id"] == "system"
    await s.close()


@pytest.mark.asyncio
async def test_body_patch_records_old_body(tmp_path):
    s = await _store(tmp_path)
    t = await s.create_task("prj-1", "T", "alice", body="v1")
    await s.update_task(t["id"], body="v2")
    body_evs = [
        e for e in await _events(s, t["id"])
        if e["field"] == "body"
    ]
    assert len(body_evs) == 1
    assert json.loads(body_evs[0]["before_json"]) == "v1"
    assert json.loads(body_evs[0]["after_json"]) == "v2"
    await s.close()


@pytest.mark.asyncio
async def test_noop_update_writes_no_event(tmp_path):
    s = await _store(tmp_path)
    t = await s.create_task("prj-1", "T", "alice")
    n0 = len(await _events(s, t["id"]))
    await s.update_task(t["id"])  # nothing sent
    assert len(await _events(s, t["id"])) == n0
    await s.close()


# ---------------------------------------------------------------- lifecycle events


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "mutate,action",
    [
        (lambda s, t: s.claim_task(t["id"], "bob"), "task.claimed"),
        # Release needs a claimed card: claim first, then release (strike=False
        # so the auto-quarantine path does not fire).
        (
            lambda s, t: _claim_then_release(s, t),
            "task.released",
        ),
        (lambda s, t: s.close_task(t["id"], "bob"), "task.closed"),
        (lambda s, t: s.quarantine_task(t["id"], "lead"), "task.quarantined"),
    ],
)
async def test_lifecycle_mutations_write_events(tmp_path, mutate, action):
    s = await _store(tmp_path)
    t = await s.create_task("prj-1", "T", "alice")
    ok = await mutate(s, t)
    assert ok
    evs = await _events(s, t["id"])
    assert any(e["action"] == action for e in evs), [e["action"] for e in evs]
    # The lifecycle actor is recorded on the event.
    lifev = [e for e in evs if e["action"] == action][0]
    assert lifev["actor_id"] in ("bob", "lead")
    await s.close()


@pytest.mark.asyncio
async def test_reopen_writes_event(tmp_path):
    s = await _store(tmp_path)
    t = await s.create_task("prj-1", "T", "alice")
    await s.close_task(t["id"], "bob")
    await s.reopen_task(t["id"], "carol")
    evs = await _events(s, t["id"])
    assert any(e["action"] == "task.reopened" for e in evs)
    await s.close()


@pytest.mark.asyncio
async def test_unquarantine_writes_event(tmp_path):
    s = await _store(tmp_path)
    t = await s.create_task("prj-1", "T", "alice")
    await s.quarantine_task(t["id"], "lead")
    await s.unquarantine_task(t["id"], "lead")
    evs = await _events(s, t["id"])
    assert any(e["action"] == "task.unquarantined" for e in evs)
    await s.close()


# ---------------------------------------------------------------- comment + relationship events


@pytest.mark.asyncio
async def test_comment_writes_event(tmp_path):
    s = await _store(tmp_path)
    t = await s.create_task("prj-1", "T", "alice")
    c = await s.add_comment(t["id"], "bob", "a comment")
    evs = await _events(s, t["id"])
    assert any(
        e["action"] == "comment.added" and json.loads(e["after_json"] or "{}").get("id") == c["id"]
        for e in evs
    ), [e["action"] for e in evs]
    await s.close()


@pytest.mark.asyncio
async def test_relationship_add_remove_write_events(tmp_path):
    s = await _store(tmp_path)
    a = await s.create_task("prj-1", "A", "alice")
    b = await s.create_task("prj-1", "B", "alice")
    rel = await s.add_relationship("prj-1", a["id"], b["id"], "blocks", "alice")
    evs = await _events(s, a["id"])
    assert any(e["action"] == "relationship.added" for e in evs), [e["action"] for e in evs]
    await s.remove_relationship(rel["id"])
    evs = await _events(s, a["id"])
    assert any(e["action"] == "relationship.removed" for e in evs), [e["action"] for e in evs]
    await s.close()


@pytest.mark.asyncio
async def test_element_move_writes_event(tmp_path):
    s = await _store(tmp_path)
    t = await s.create_task("prj-1", "T", "alice")
    await s.update_task(t["id"], element_id="el-1")
    evs = await _events(s, t["id"])
    el = [e for e in evs if e["field"] == "element_id"]
    assert len(el) == 1
    assert json.loads(el[0]["before_json"]) is None
    assert json.loads(el[0]["after_json"]) == "el-1"
    await s.close()


# ---------------------------------------------------------------- append-only


@pytest.mark.asyncio
async def test_events_are_never_updated_or_deleted(tmp_path):
    s = await _store(tmp_path)
    t = await s.create_task("prj-1", "T", "alice")
    await s.update_task(t["id"], title="T2")
    await s.claim_task(t["id"], "bob")
    await s.release_task(t["id"], "bob", strike=False)
    before = await _events(s, t["id"])
    assert before
    # A full mutation sweep must leave every existing row byte-identical.
    await s.update_task(t["id"], title="T3", priority=2)
    await s.close_task(t["id"], "bob")
    after = await _events(s, t["id"])
    assert len(after) >= len(before)
    by_id = {e["id"]: e for e in after}
    for e in before:
        assert e["id"] in by_id, "an event row disappeared"
        assert by_id[e["id"]] == e, "an event row was modified"
    await s.close()


@pytest.mark.asyncio
async def test_no_update_or_delete_sql_targets_task_events(tmp_path):
    # Static guard: the only statements touching task_events are the INSERT
    # inside _record_event and the SELECTs that read history.
    import re
    from pathlib import Path

    src = Path("tinyagentos/projects/task_store.py").read_text()
    stmts = re.findall(
        r"(?:UPDATE|DELETE\s+FROM)\s+task_events", src, re.IGNORECASE
    )
    assert stmts == [], f"task_events must never be updated or deleted: {stmts}"


# ---------------------------------------------------------------- history read + revert


@pytest.mark.asyncio
async def test_list_history_newest_first_with_parsed_json(tmp_path):
    s = await _store(tmp_path)
    t = await s.create_task("prj-1", "T", "alice")
    await s.update_task(t["id"], title="T2", labels=["x"])
    items = await s.list_history(t["id"])
    assert items, "history empty"
    # Newest first: the update events come before the create event.
    assert items[0]["action"] == "task.updated"
    assert items[-1]["action"] == "task.created"
    # before_json/after_json are parsed, not raw strings.
    title_evs = [i for i in items if i["field"] == "title"]
    assert title_evs
    assert title_evs[0]["before_json"] == "T"
    assert title_evs[0]["after_json"] == "T2"
    await s.close()


@pytest.mark.asyncio
async def test_revert_restores_field_and_records_new_event(tmp_path):
    s = await _store(tmp_path)
    t = await s.create_task("prj-1", "Original", "alice", body="v1")
    await s.update_task(t["id"], title="Changed", body="v2")
    evs = await _events(s, t["id"])
    title_ev = next(e for e in evs if e["field"] == "title")
    await s.revert_event(t["id"], title_ev["id"], "bob")
    # The field is restored.
    t2 = await s.get_task(t["id"])
    assert t2["title"] == "Original"
    # A NEW event records the revert: actor = reverter, action = reverted,
    # ref = the reverted event id.
    rev = [e for e in await _events(s, t["id"]) if e["action"] == "task.reverted"]
    assert len(rev) == 1
    r = rev[0]
    assert r["actor_id"] == "bob"
    assert r["field"] == "title"
    envelope = json.loads(r["after_json"])
    assert envelope["value"] == "Original"
    assert envelope["reverts"] == title_ev["id"]
    # The original event is untouched (append-only).
    assert json.loads(title_ev["after_json"]) == "Changed"
    await s.close()


@pytest.mark.asyncio
async def test_revert_of_unknown_event_raises(tmp_path):
    s = await _store(tmp_path)
    t = await s.create_task("prj-1", "T", "alice")
    with pytest.raises(ValueError):
        await s.revert_event(t["id"], "evt-nope", "bob")
    await s.close()


@pytest.mark.asyncio
async def test_revert_of_comment_event_is_refused(tmp_path):
    s = await _store(tmp_path)
    t = await s.create_task("prj-1", "T", "alice")
    await s.add_comment(t["id"], "bob", "hello")
    cmt = next(e for e in await _events(s, t["id"]) if e["action"] == "comment.added")
    with pytest.raises(ValueError):
        await s.revert_event(t["id"], cmt["id"], "bob")
    await s.close()


# ---------------------------------------------------------------- upgrade path


@pytest.mark.asyncio
async def test_old_db_upgrades_and_existing_cards_get_imported_event(tmp_path):
    path = tmp_path / "projects.db"
    # 1. Build a store, create cards, then DROP the history table to emulate
    #    a database created before this feature existed.
    s = ProjectTaskStore(path)
    await s.init()
    t1 = await s.create_task("prj-1", "Legacy card", "alice")
    t2 = await s.create_task("prj-1", "Legacy card 2", "bob")
    await s.close()
    con = sqlite3.connect(path)
    con.execute("DROP TABLE task_events")
    con.commit()
    con.close()
    # 2. Re-open: the schema upgrade recreates the table and stamps one
    #    'imported' event per pre-existing card.
    s2 = ProjectTaskStore(path)
    await s2.init()
    evs1 = await _events(s2, t1["id"])
    evs2 = await _events(s2, t2["id"])
    assert len(evs1) == 1 and evs1[0]["action"] == "imported"
    assert len(evs2) == 1 and evs2[0]["action"] == "imported"
    # The imported event is attributed to the card's creator (the owner rule:
    # "every change is recorded when it happens, by whoever made it").
    assert evs1[0]["actor_id"] == "alice"
    assert evs2[0]["actor_id"] == "bob"
    # 3. Mutations still work on the upgraded database.
    await s2.update_task(t1["id"], title="Edited after upgrade")
    assert any(
        e["field"] == "title" for e in await _events(s2, t1["id"])
    )
    await s2.close()


@pytest.mark.asyncio
async def test_imported_event_written_once(tmp_path):
    path = tmp_path / "projects.db"
    s = ProjectTaskStore(path)
    await s.init()
    await s.create_task("prj-1", "Legacy", "alice")
    await s.close()
    con = sqlite3.connect(path)
    con.execute("DROP TABLE task_events")
    con.commit()
    con.close()
    s2 = ProjectTaskStore(path)
    await s2.init()
    # A second init must not duplicate the imported events.
    await s2.close()
    s3 = ProjectTaskStore(path)
    await s3.init()
    async with s3._read(
        "SELECT COUNT(*) FROM task_events WHERE action = 'imported'"
    ) as cur:
        (n,) = await cur.fetchone()
    assert n == 1
    await s3.close()


# ---------------------------------------------------------------- routes


@contextlib.asynccontextmanager
async def _routes_app(tmp_path):
    """One REAL app over one event loop, with one owner session client.

    The client is yielded OPEN (the fixture creates the project + card
    inside), so tests must not re-enter ``async with client``.
    """
    from httpx import ASGITransport, AsyncClient
    from taos_test_csrf import csrf_event_hooks

    from tinyagentos.app import create_app

    app = create_app(data_dir=tmp_path)
    async with app.router.lifespan_context(app):
        app.state.auth.setup_user("admin", "Test Admin", "", "testpass")
        record = app.state.auth.find_user("admin")
        uid = record["id"] if record else ""
        token = app.state.auth.create_session(user_id=uid, long_lived=True)
        client = AsyncClient(
            transport=ASGITransport(app=app),
            base_url="http://test",
            cookies={"taos_session": token},
            event_hooks=csrf_event_hooks(),
        )
        r = await client.post("/api/projects", json={"name": "Hist", "slug": f"hist-{tmp_path.name}"})
        assert r.status_code == 200, r.text
        pid = r.json()["id"]
        r = await client.post(
            f"/api/projects/{pid}/tasks",
            json={"title": "Hist card", "body": "seed"},
        )
        assert r.status_code == 200, r.text
        tid = r.json()["id"]
        try:
            yield client, pid, tid, app
        finally:
            await client.aclose()


@pytest.mark.asyncio
async def test_history_route_reads_newest_first(tmp_path):
    async with _routes_app(tmp_path) as (client, pid, tid, app):
        r = await client.patch(
            f"/api/projects/{pid}/tasks/{tid}",
            json={"title": "Renamed"},
        )
        assert r.status_code == 200, r.text
        r = await client.get(f"/api/projects/{pid}/tasks/{tid}/history")
        assert r.status_code == 200, r.text
        items = r.json()["items"]
        # Newest first: the rename precedes the creation.
        assert items[0]["field"] == "title"
        assert items[0]["before"] == "Hist card"
        assert items[0]["after"] == "Renamed"
        assert items[1]["action"] == "task.created"
        # actor_kind recorded: a session caller is a human.
        assert items[0]["actor_kind"] == "human"


@pytest.mark.asyncio
async def test_history_route_hides_foreign_tasks(tmp_path):
    async with _routes_app(tmp_path) as (client, pid, tid, app):
        r = await client.post("/api/projects", json={"name": "Other", "slug": f"other-{tmp_path.name}"})
        other_pid = r.json()["id"]
        r = await client.get(f"/api/projects/{other_pid}/tasks/{tid}/history")
        assert r.status_code == 404


@pytest.mark.asyncio
async def test_revert_route_restores_and_records(tmp_path):
    async with _routes_app(tmp_path) as (client, pid, tid, app):
        r = await client.patch(
            f"/api/projects/{pid}/tasks/{tid}",
            json={"title": "Renamed"},
        )
        assert r.status_code == 200, r.text
        hist = await client.get(f"/api/projects/{pid}/tasks/{tid}/history")
        ev = hist.json()["items"][0]
        assert ev["field"] == "title"
        r = await client.post(
            f"/api/projects/{pid}/tasks/{tid}/revert",
            json={"event_id": ev["id"]},
        )
        assert r.status_code == 200, r.text
        new_ev = r.json()
        assert new_ev["action"] == "task.reverted"
        assert new_ev["actor_kind"] == "human"
        # The title is back to the before value.
        task = await client.get(f"/api/projects/{pid}/tasks/{tid}")
        assert task.json()["title"] == "Hist card"
        # The revert is itself a history event (append-only).
        hist2 = await client.get(f"/api/projects/{pid}/tasks/{tid}/history")
        items = hist2.json()["items"]
        assert items[0]["action"] == "task.reverted"
        assert items[0]["after"]["reverts"] == ev["id"]


@pytest.mark.asyncio
async def test_revert_route_rejects_unknown_event(tmp_path):
    async with _routes_app(tmp_path) as (client, pid, tid, app):
        r = await client.post(
            f"/api/projects/{pid}/tasks/{tid}/revert",
            json={"event_id": "evt-nonexistent"},
        )
        assert r.status_code == 404


@pytest.mark.asyncio
async def test_revert_route_refuses_comment_events(tmp_path):
    async with _routes_app(tmp_path) as (client, pid, tid, app):
        r = await client.post(
            f"/api/projects/{pid}/tasks/{tid}/comments",
            json={"author_id": "admin", "body": "a note"},
        )
        assert r.status_code == 200, r.text
        hist = await client.get(f"/api/projects/{pid}/tasks/{tid}/history")
        cmt_ev = next(e for e in hist.json()["items"] if e["action"] == "comment.added")
        r = await client.post(
            f"/api/projects/{pid}/tasks/{tid}/revert",
            json={"event_id": cmt_ev["id"]},
        )
        assert r.status_code == 409


# ---------------------------------------------------------------- fix round: per-event context (tsk-jn37rt AMENDMENT)


@pytest.mark.asyncio
async def test_event_carries_denormalised_project_context(tmp_path):
    """project_name/project_slug are written at event time, not looked up."""
    from tinyagentos.projects.project_store import ProjectStore

    pstore = ProjectStore(tmp_path / "projects.db")
    await pstore.init()
    s = ProjectTaskStore(tmp_path / "projects.db", project_store=pstore)
    await s.init()
    p = await pstore.create_project("Hist", f"hist-{tmp_path.name}", "alice")
    t = await s.create_task(p["id"], "Ctx card", "alice")
    evs = await _events(s, t["id"])
    assert len(evs) == 1
    e = evs[0]
    assert e["project_name"] == "Hist"
    assert e["project_slug"] == f"hist-{tmp_path.name}"
    await s.close()
    await pstore.close()


@pytest.mark.asyncio
async def test_event_carries_actor_via_and_origin(tmp_path):
    """context={via, origin_host, trace_id} rides on the event; actor_handle too."""
    s = await _store(tmp_path)
    t = await s.create_task(
        "prj-1", "Via card", "alice",
        context={"via": "registry_jwt", "origin_host": "host-1", "trace_id": "tr-1"},
        actor_handle="taOS-quickfix",
    )
    evs = await _events(s, t["id"])
    e = evs[0]
    assert json.loads(e["context_json"]) == {
        "via": "registry_jwt",
        "origin_host": "host-1",
        "trace_id": "tr-1",
    }
    assert e["actor_handle"] == "taOS-quickfix"
    await s.close()


@pytest.mark.asyncio
async def test_event_carries_task_title(tmp_path):
    """task_title denormalised at write time."""
    s = await _store(tmp_path)
    t = await s.create_task("prj-1", "Title carrier", "alice")
    evs = await _events(s, t["id"])
    assert evs[0]["task_title"] == "Title carrier"
    await s.close()


@pytest.mark.asyncio
async def test_event_without_context_keeps_columns_null(tmp_path):
    """A bare store call records no context: columns stay NULL, no empty objects."""
    s = await _store(tmp_path)
    t = await s.create_task("prj-1", "Bare card", "alice")
    evs = await _events(s, t["id"])
    e = evs[0]
    assert e["context_json"] is None
    assert e["actor_handle"] is None
    await s.close()


@pytest.mark.asyncio
async def test_archive_mirror_carries_the_same_fields(tmp_path):
    """The taOSmd mirror gets project_name/slug, task_title, via/origin/trace, handle."""
    class FakeArchive:
        def __init__(self):
            self.records = []

        async def record(self, event_type, data, agent_name=None, summary="", project=None):
            self.records.append((event_type, data, summary))

    s = await _store(tmp_path)
    fake = FakeArchive()
    s.set_memory_archive(fake)
    await s.create_task(
        "prj-1", "Mirror card", "alice",
        context={"via": "session", "origin_host": "host-2"},
    )
    # The mirror runs as a post-commit effect; yield once so it lands.
    import asyncio
    await asyncio.sleep(0)
    assert fake.records, "archive mirror never fired"
    event_type, data, summary = fake.records[0]
    assert event_type == "task_event"
    assert data["project_id"] == "prj-1"
    assert data["task_title"] == "Mirror card"
    assert data["context"] == {"via": "session", "origin_host": "host-2"}
    await s.close()


@pytest.mark.asyncio
async def test_denormalised_project_name_survives_rename(tmp_path):
    """A renamed project's OLD events keep the name from write time; new ones get the new name."""
    from tinyagentos.projects.project_store import ProjectStore

    pstore = ProjectStore(tmp_path / "projects.db")
    await pstore.init()
    s = ProjectTaskStore(tmp_path / "projects.db", project_store=pstore)
    await s.init()
    p = await pstore.create_project("Old Name", f"ren-{tmp_path.name}", "alice")
    t1 = await s.create_task(p["id"], "Card one", "alice")
    await pstore.update_project(p["id"], name="New Name")
    t2 = await s.create_task(p["id"], "Card two", "alice")
    e1 = (await _events(s, t1["id"]))[0]
    e2 = (await _events(s, t2["id"]))[0]
    # The event written before the rename still shows the OLD name; the one
    # written after shows the NEW name. Proves denormalisation, not a live join.
    assert e1["project_name"] == "Old Name"
    assert e2["project_name"] == "New Name"
    await s.close()
    await pstore.close()


# ---------------------------------------------------------------- fix round: history search (tsk-jn37rt AMENDMENT)


@pytest.mark.asyncio
async def test_search_route_filters_by_project(tmp_path):
    """GET /api/history/search?project_id= returns only that project's events."""
    async with _routes_app(tmp_path) as (client, pid, tid, app):
        r = await client.post(
            "/api/projects", json={"name": "Second", "slug": f"second-{tmp_path.name}"}
        )
        assert r.status_code == 200, r.text
        pid2 = r.json()["id"]
        r = await client.post(
            f"/api/projects/{pid2}/tasks", json={"title": "Second card"}
        )
        assert r.status_code == 200, r.text
        r = await client.get(f"/api/history/search?project_id={pid2}")
        assert r.status_code == 200, r.text
        items = r.json()["items"]
        assert items, "search by project returned nothing"
        assert all(e["project_id"] == pid2 for e in items)
        assert not any(e["project_id"] == pid for e in items)


@pytest.mark.asyncio
async def test_search_route_filters_by_actor(tmp_path):
    """GET /api/history/search?actor_id= returns only that actor's events."""
    async with _routes_app(tmp_path) as (client, pid, tid, app):
        # The fixture acts as the admin session; take the real actor id from
        # an existing event rather than hardcoding a username.
        seed = await client.get(f"/api/history/search?project_id={pid}")
        assert seed.status_code == 200, seed.text
        items = seed.json()["items"]
        actor = items[0]["actor_id"]
        r = await client.get("/api/history/search?actor_id=" + actor)
        assert r.status_code == 200, r.text
        items = r.json()["items"]
        assert items, "search by actor returned nothing"
        assert all(e["actor_id"] == actor for e in items)
        r = await client.get("/api/history/search?actor_id=nosuchuser")
        assert r.status_code == 200, r.text
        assert r.json()["items"] == []


@pytest.mark.asyncio
async def test_search_route_free_text(tmp_path):
    """GET /api/history/search?q= matches free text in before/after payloads."""
    async with _routes_app(tmp_path) as (client, pid, tid, app):
        r = await client.get("/api/history/search?q=Hist+card")
        assert r.status_code == 200, r.text
        items = r.json()["items"]
        assert items, "free-text search returned nothing"
        assert any(e["task_id"] == tid for e in items)
        r = await client.get("/api/history/search?q=zzz-no-such-text")
        assert r.status_code == 200, r.text
        assert r.json()["items"] == []


# ------------------------------------------------- archive mirror (BLOCK round 3)


class _RecordingArchive:
    """Stand-in for the taOSmd archive writer; records every mirror call."""

    def __init__(self):
        self.calls: list = []

    async def record(self, **kwargs):
        self.calls.append(kwargs)


@pytest.mark.asyncio
async def test_rolled_back_event_is_not_mirrored_to_archive(tmp_path):
    """A mutation whose transaction rolls back must NOT reach the archive.

    The mirror used to fire through ``loop.create_task`` at event-record time,
    so an event whose transaction was still rolled back afterwards was already
    mirrored: the archive told a history that never happened. The mirror must
    be a post-commit effect instead (dropped with the transaction).

    The rollback is driven by making ``commit()`` itself fail: ``tx()`` catches
    any exception, rolls back, and drops its queued effects -- so a mirror that
    was scheduled eagerly (before the commit) is observable as a stray record,
    while a queued post-commit effect is discarded.
    """
    import asyncio
    import sqlite3

    s = await _store(tmp_path)
    assert s._db is not None
    t = await s.create_task("prj-1", "T", "alice")  # no archive bound yet

    archive = _RecordingArchive()
    s.set_memory_archive(archive)

    real_commit = s._db.commit

    async def _fail_commit(*a, **kw):
        raise sqlite3.OperationalError("commit boom")

    s._db.commit = _fail_commit
    try:
        with pytest.raises(sqlite3.OperationalError):
            await s.update_task(t["id"], title="T2")
    finally:
        s._db.commit = real_commit

    # Give any already-scheduled mirror task every chance to run.
    await asyncio.sleep(0.05)
    assert archive.calls == [], (
        "a rolled-back event was mirrored to the archive: "
        f"{[c.get('summary') for c in archive.calls]}"
    )
    await s.close()


@pytest.mark.asyncio
async def test_committed_event_mirrors_with_element_id(tmp_path):
    """A committed event mirrors once, carrying the element it belongs to.

    The mirror payload omitted ``element_id`` entirely (resolved for the event
    row, never passed on), so the archive copy could not be filtered by
    element the way the history endpoint can.
    """
    import asyncio

    archive = _RecordingArchive()
    s = await _store(tmp_path)
    s.set_memory_archive(archive)
    await s.create_task("prj-1", "T", "alice", element_id="el-7")
    # Sleep lets a detached mirror task (the pre-fix behaviour) run before the
    # assertion, so the RED reason is the missing element_id and not an
    # un-flushed task.  Post-fix the mirror is awaited by the commit flush and
    # has already run.
    await asyncio.sleep(0.05)
    created = [c for c in archive.calls if c["event_type"] == "task_event"]
    assert len(created) == 1, [c.get("summary") for c in archive.calls]
    assert "element_id" in created[0]["data"], (
        f"mirror payload lacks element_id: {sorted(created[0]['data'])}"
    )
    assert created[0]["data"]["element_id"] == "el-7"
    await s.close()


@pytest.mark.asyncio
async def test_update_before_read_runs_inside_its_write_transaction(tmp_path):
    """The before-values read must run under the same transaction as the UPDATE.

    Read outside the transaction, a concurrent writer between the read and the
    UPDATE makes every event's ``before`` pair wrong: the history then describes
    a transition nobody made. The read and the UPDATE must be one atomic scope.

    The discriminator is the pre-read's distinctive column list (priority and
    the rest of the editable columns): the event-context read inside
    ``_record_event`` selects only ``title, element_id`` and must not be
    mistaken for it, so the test fails when the pre-read sits before the
    BEGIN and passes only when it runs inside the transaction.
    """
    log: list = []
    s = await _store(tmp_path)
    assert s._db is not None
    t = await s.create_task("prj-1", "T", "alice")

    real_execute = s._db.execute
    real_commit = s._db.commit

    def _recorded(sql, *a, **kw):
        log.append(" ".join(sql.split()))
        return real_execute(sql, *a, **kw)

    async def _logged_commit(*a, **kw):
        log.append("COMMIT")
        return await real_commit(*a, **kw)

    s._db.execute = _recorded
    s._db.commit = _logged_commit
    try:
        await s.update_task(t["id"], title="T2")
    finally:
        s._db.execute = real_execute
        s._db.commit = real_commit

    begin = max(i for i, x in enumerate(log) if x.upper().startswith("BEGIN"))
    commit = next(i for i, x in enumerate(log[begin:], begin) if x.upper().startswith("COMMIT"))
    # The before-read's signature: the full editable-column list, which the
    # event-context read (title, element_id only) never selects.
    before_reads = [
        i for i, x in enumerate(log)
        if x.upper().startswith("SELECT") and "priority" in x and "FROM project_tasks" in x
    ]
    assert before_reads, f"no before-read logged at all: {log}"
    for i in before_reads:
        assert i > begin, (
            f"before-read at {log[i]!r} runs BEFORE the write transaction "
            f"(BEGIN@{begin}): a concurrent writer between the read and the "
            "UPDATE corrupts the event's before pair"
        )
        assert i < commit, f"before-read at {log[i]!r} runs after the COMMIT@{commit}"
    await s.close()


def test_update_before_read_is_lexically_inside_the_transaction_block():
    """Source-structure guard for the same invariant (ast, not indentation).

    The comment above the read claimed it ran INSIDE the transaction while the
    read itself sat outside the ``async with self._tx():`` block. This pins the
    lexically nested position so the claim cannot drift from the code again.
    """
    import ast
    from pathlib import Path

    src = Path("tinyagentos/projects/task_store.py").read_text()
    tree = ast.parse(src)
    fn = next(
        n for n in ast.walk(tree)
        if isinstance(n, ast.AsyncFunctionDef) and n.name == "update_task"
    )
    tx_blocks = [
        node for node in ast.walk(fn)
        if isinstance(node, ast.AsyncWith)
        and any(
            isinstance(item.context_expr, ast.Call)
            and isinstance(item.context_expr.func, ast.Attribute)
            and item.context_expr.func.attr == "_tx"
            for item in node.items
        )
    ]
    assert tx_blocks, "update_task has no self._tx() block"
    reads = [
        node for node in ast.walk(fn)
        if isinstance(node, ast.AsyncWith)
        and any(
            isinstance(item.context_expr, ast.Call)
            and isinstance(item.context_expr.func, ast.Attribute)
            and item.context_expr.func.attr == "_read"
            and "FROM project_tasks" in (ast.get_source_segment(src, item.context_expr) or "")
            for item in node.items
        )
    ]
    assert reads, "update_task has no project_tasks before-read"
    for read in reads:
        assert any(
            read.lineno >= tx.lineno
            and (read.end_lineno or read.lineno) <= (tx.end_lineno or tx.lineno)
            for tx in tx_blocks
        ), (
            "the before-read is not lexically inside the self._tx() block "
            "(read-then-write gap: a concurrent writer between them corrupts "
            "the event's before pair)"
        )
