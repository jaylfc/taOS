"""HTTP-route tests for the task-history endpoints (tsk-jn37rt round-4 split).

Verbatim move out of ``test_task_history.py`` to keep that module under the
file-size baseline. These tests drive the REAL app over ASGI (``_routes_app``);
they use only the HTTP client, no store helpers, so they are self-contained.
"""
from __future__ import annotations

import contextlib

import pytest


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


@contextlib.asynccontextmanager
async def _member_app(tmp_path):
    """App with a NON-admin session that is a member of the seeded project.

    Returns (member_client, pid, tid, other_pid, other_tid, app). The member
    owns NOTHING and is a human member of the first project only; a second
    project is created by the admin and the member is NOT a member of it.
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
        admin = AsyncClient(
            transport=ASGITransport(app=app),
            base_url="http://test",
            cookies={"taos_session": token},
            event_hooks=csrf_event_hooks(),
        )
        # Admin seeds project A (pid) + a card, then project B (other_pid) + a card.
        r = await admin.post("/api/projects", json={"name": "Hist", "slug": f"hist-{tmp_path.name}"})
        assert r.status_code == 200, r.text
        pid = r.json()["id"]
        r = await admin.post(f"/api/projects/{pid}/tasks", json={"title": "Hist card", "body": "seed"})
        assert r.status_code == 200, r.text
        tid = r.json()["id"]
        r = await admin.post("/api/projects", json={"name": "Other", "slug": f"other-{tmp_path.name}"})
        assert r.status_code == 200, r.text
        other_pid = r.json()["id"]
        r = await admin.post(f"/api/projects/{other_pid}/tasks", json={"title": "Other card"})
        assert r.status_code == 200, r.text
        other_tid = r.json()["id"]
        # Create a NON-admin user and make them a human member of project A only.
        code = app.state.auth.add_user_invite("member", "admin")
        app.state.auth.complete_invite("member", code, "Mem", "", "memberpass123")
        mrec = app.state.auth.find_user("member")
        muid = mrec["id"]
        r = await admin.post(
            f"/api/projects/{pid}/members",
            json={"mode": "human", "contact_id": muid, "role": "member"},
        )
        assert r.status_code == 200, r.text
        mtoken = app.state.auth.create_session(user_id=muid, long_lived=True)
        member = AsyncClient(
            transport=ASGITransport(app=app),
            base_url="http://test",
            cookies={"taos_session": mtoken},
            event_hooks=csrf_event_hooks(),
        )
        try:
            yield member, pid, tid, other_pid, other_tid, app
        finally:
            await member.aclose()
            await admin.aclose()


@pytest.mark.asyncio
async def test_search_non_admin_sees_only_own_projects(tmp_path):
    """Blocker 2 (tsk-jn37rt r4): a non-admin member's cross-project search is
    scoped to the projects they own or belong to -- never another project's
    history, even with no filter."""
    async with _member_app(tmp_path) as (member, pid, tid, other_pid, other_tid, app):
        r = await member.get("/api/history/search")
        assert r.status_code == 200, r.text
        items = r.json()["items"]
        # The member is a member of project A only: every event is from project
        # A; nothing from the admin's other project leaks through.
        assert items, "member search returned nothing for their own project"
        assert all(e["project_id"] == pid for e in items)
        assert not any(e["project_id"] == other_pid for e in items)


@pytest.mark.asyncio
async def test_search_non_admin_other_project_id_is_empty(tmp_path):
    """Blocker 2: ?project_id=<a project the member cannot see> -> []."""
    async with _member_app(tmp_path) as (member, pid, tid, other_pid, other_tid, app):
        r = await member.get(f"/api/history/search?project_id={other_pid}")
        assert r.status_code == 200, r.text
        assert r.json()["items"] == []


@pytest.mark.asyncio
async def test_search_non_admin_other_task_id_is_empty(tmp_path):
    """Blocker 2: ?task_id=<a task in a project the member cannot see> -> empty."""
    async with _member_app(tmp_path) as (member, pid, tid, other_pid, other_tid, app):
        r = await member.get(f"/api/history/search?task_id={other_tid}")
        assert r.status_code == 200, r.text
        assert r.json()["items"] == []

