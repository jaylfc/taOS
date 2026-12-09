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

