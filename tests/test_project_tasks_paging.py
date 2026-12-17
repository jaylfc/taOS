"""Project task list paging (limit, before cursor, updated_since) and counts route tests.

Tests for P01: controller paging and counts for cards.
"""
from __future__ import annotations

from types import SimpleNamespace

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient

from tinyagentos.agent_registry_store import mint_registry_token
from taos_test_csrf import csrf_event_hooks


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------

@pytest_asyncio.fixture
async def client_ctx(client):
    """Reuse the session-admin client and init agent registry + grants stores."""
    app = client._transport.app
    for attr in ("agent_registry", "agent_grants"):
        store = getattr(app.state, attr)
        if store._db is None:
            await store.init()
    uid = app.state.auth.find_user("admin")["id"]
    yield SimpleNamespace(client=client, app=app, uid=uid)
    for attr in ("agent_registry", "agent_grants"):
        store = getattr(app.state, attr)
        if store._db is not None:
            await store.close()


def _bare(app):
    """Cookieless client so requests carry only the Bearer header."""
    return AsyncClient(transport=ASGITransport(app=app), base_url="http://test")


async def _new_project(ctx, slug):
    resp = await ctx.client.post("/api/projects", json={"name": slug, "slug": slug})
    assert resp.status_code == 200, resp.text
    return resp.json()["id"]


async def _new_task(ctx, pid, title="T"):
    resp = await ctx.client.post(
        f"/api/projects/{pid}/tasks", json={"title": title}
    )
    assert resp.status_code == 200, resp.text
    return resp.json()["id"]


async def _mint_agent(ctx, project_id, scopes=("project_tasks",), handle="@grok"):
    registry = ctx.app.state.agent_registry
    grants = ctx.app.state.agent_grants
    priv, _pub = ctx.app.state.agent_registry_keypair
    rec = await registry.register(
        framework="grok",
        display_name="Grok",
        origin="external-selfjoin",
        handle=handle,
    )
    cid = rec["canonical_id"]
    await registry.set_status(cid, "active")
    for scope in scopes:
        await grants.add_grant(cid, scope, project_id=project_id)
    token = mint_registry_token(
        cid, priv, user_id="u", framework="grok", project_id=project_id
    )
    return cid, token


def _hdr(token):
    return {"Authorization": f"Bearer {token}"}


# ---------------------------------------------------------------------------
# Tests: counts route
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_counts_route(client_ctx):
    """The /tasks/counts route returns counts by status for session auth."""
    pid = await _new_project(client_ctx, "counts-test")
    await _new_task(client_ctx, pid, "task 1")
    await _new_task(client_ctx, pid, "task 2")
    await _new_task(client_ctx, pid, "task 3")

    resp = await client_ctx.client.get(f"/api/projects/{pid}/tasks/counts")
    assert resp.status_code == 200, resp.text
    data = resp.json()
    assert data["open"] == 3
    assert data["claimed"] == 0
    assert data["closed"] == 0


@pytest.mark.asyncio
async def test_counts_route_with_status_filter(client_ctx):
    """The /tasks/counts route supports optional status filter."""
    pid = await _new_project(client_ctx, "counts-filter-test")
    t1 = await _new_task(client_ctx, pid, "open task")
    t2 = await _new_task(client_ctx, pid, "claimed task")
    # claim t2
    store = client_ctx.app.state.project_task_store
    await store.claim_task(t2, "worker-1")
    t3 = await _new_task(client_ctx, pid, "closed task")
    await store.close_task(t3, "admin")

    # Filter by open status
    resp = await client_ctx.client.get(
        f"/api/projects/{pid}/tasks/counts", params={"status": "open"}
    )
    assert resp.status_code == 200, resp.text
    data = resp.json()
    assert data["open"] == 1
    assert data["claimed"] == 0
    assert data["closed"] == 0

    # Filter by claimed status
    resp = await client_ctx.client.get(
        f"/api/projects/{pid}/tasks/counts", params={"status": "claimed"}
    )
    assert resp.status_code == 200, resp.text
    data = resp.json()
    assert data["open"] == 0
    assert data["claimed"] == 1
    assert data["closed"] == 0


# ---------------------------------------------------------------------------
# Tests: before cursor paging
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_before_cursor_pages_closed(client_ctx):
    """The 'before' cursor parameter returns tasks created before the given task."""
    pid = await _new_project(client_ctx, "before-test")
    t1 = await _new_task(client_ctx, pid, "first")
    t2 = await _new_task(client_ctx, pid, "second")
    t3 = await _new_task(client_ctx, pid, "third")

    # Pass 'before' with t2's id - should return tasks created before t2 (only t1)
    resp = await client_ctx.client.get(
        f"/api/projects/{pid}/tasks", params={"before": t2}
    )
    assert resp.status_code == 200, resp.text
    items = resp.json()["items"]
    assert len(items) == 1
    assert items[0]["id"] == t1

    # Pass 'before' with t3's id - should return t1 and t2
    resp = await client_ctx.client.get(
        f"/api/projects/{pid}/tasks", params={"before": t3}
    )
    assert resp.status_code == 200, resp.text
    items = resp.json()["items"]
    assert len(items) == 2
    ids = [t["id"] for t in items]
    assert t1 in ids
    assert t2 in ids


@pytest.mark.asyncio
async def test_before_cursor_with_limit(client_ctx):
    """The 'before' cursor works together with limit."""
    pid = await _new_project(client_ctx, "before-limit-test")
    for i in range(5):
        await _new_task(client_ctx, pid, f"task {i}")

    # Get last task id
    resp = await client_ctx.client.get(f"/api/projects/{pid}/tasks")
    all_tasks = resp.json()["items"]
    last_task = all_tasks[-1]["id"]

    # Use before with limit=2
    resp = await client_ctx.client.get(
        f"/api/projects/{pid}/tasks", params={"before": last_task, "limit": 2}
    )
    assert resp.status_code == 200, resp.text
    items = resp.json()["items"]
    assert len(items) == 2


# ---------------------------------------------------------------------------
# Tests: limit parameter
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_limit_parameter(client_ctx):
    """The 'limit' parameter caps the number of returned tasks."""
    pid = await _new_project(client_ctx, "limit-test")
    for i in range(5):
        await _new_task(client_ctx, pid, f"task {i}")

    resp = await client_ctx.client.get(
        f"/api/projects/{pid}/tasks", params={"limit": 2}
    )
    assert resp.status_code == 200, resp.text
    items = resp.json()["items"]
    assert len(items) == 2


@pytest.mark.asyncio
async def test_limit_with_status_filter(client_ctx):
    """Limit works together with status filter."""
    pid = await _new_project(client_ctx, "limit-status-test")
    for i in range(3):
        await _new_task(client_ctx, pid, f"open {i}")
    t_claimed = await _new_task(client_ctx, pid, "claimed")
    store = client_ctx.app.state.project_task_store
    await store.claim_task(t_claimed, "worker-1")

    resp = await client_ctx.client.get(
        f"/api/projects/{pid}/tasks", params={"status": "open", "limit": 2}
    )
    assert resp.status_code == 200, resp.text
    items = resp.json()["items"]
    assert len(items) == 2
    assert all(t["status"] == "open" for t in items)


# ---------------------------------------------------------------------------
# Tests: updated_since parameter
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_updated_since_parameter(client_ctx):
    """The 'updated_since' parameter filters tasks by update time."""
    import time

    pid = await _new_project(client_ctx, "updated-test")
    t1 = await _new_task(client_ctx, pid, "old task")
    # Small delay to ensure different timestamps
    time.sleep(0.01)
    now = time.time()
    t2 = await _new_task(client_ctx, pid, "new task")

    # Filter for tasks updated since just before t2 was created
    resp = await client_ctx.client.get(
        f"/api/projects/{pid}/tasks", params={"updated_since": now}
    )
    assert resp.status_code == 200, resp.text
    items = resp.json()["items"]
    ids = [t["id"] for t in items]
    assert t2 in ids
    assert t1 not in ids


@pytest.mark.asyncio
async def test_updated_since_with_limit(client_ctx):
    """updated_since works together with limit."""
    import time

    pid = await _new_project(client_ctx, "updated-limit-test")
    for i in range(3):
        await _new_task(client_ctx, pid, f"old {i}")
    time.sleep(0.01)
    now = time.time()
    for i in range(3):
        await _new_task(client_ctx, pid, f"new {i}")

    resp = await client_ctx.client.get(
        f"/api/projects/{pid}/tasks", params={"updated_since": now, "limit": 2}
    )
    assert resp.status_code == 200, resp.text
    items = resp.json()["items"]
    assert len(items) == 2
    # All returned tasks should have updated_at > now
    for task in items:
        assert task["updated_at"] > now


# ---------------------------------------------------------------------------
# Tests: no-argument call stays byte-identical
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_no_args_call_unchanged(client_ctx):
    """Calling /tasks with no paging params returns identical results."""
    pid = await _new_project(client_ctx, "noargs-test")
    t1 = await _new_task(client_ctx, pid, "task 1")
    t2 = await _new_task(client_ctx, pid, "task 2")

    resp1 = await client_ctx.client.get(f"/api/projects/{pid}/tasks")
    resp2 = await client_ctx.client.get(f"/api/projects/{pid}/tasks")

    assert resp1.status_code == 200
    assert resp2.status_code == 200
    # Byte-identical response
    assert resp1.content == resp2.content
    items = resp1.json()["items"]
    assert len(items) == 2
    ids = [t["id"] for t in items]
    assert t1 in ids
    assert t2 in ids


# ---------------------------------------------------------------------------
# Tests: registry token refusal on counts route
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_registry_token_refused_on_counts_route(client_ctx):
    """A registry JWT must be REFUSED on the new counts route until P10.

    The route uses session-only auth, so a registry token gets 401.
    """
    pid = await _new_project(client_ctx, "counts-token-test")
    await _new_task(client_ctx, pid, "task 1")

    cid, token = await _mint_agent(client_ctx, pid)
    async with _bare(client_ctx.app) as bare:
        resp = await bare.get(
            f"/api/projects/{pid}/tasks/counts", headers=_hdr(token)
        )

    # Registry token must NOT be allowed on counts route yet
    assert resp.status_code == 401, f"Expected 401, got {resp.status_code}: {resp.text}"


# ---------------------------------------------------------------------------
# Tests: registry token still works on list_tasks (regression)
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_registry_token_still_works_on_list_tasks(client_ctx):
    """Registry tokens with project_tasks scope still work on list_tasks."""
    pid = await _new_project(client_ctx, "token-list-test")
    await _new_task(client_ctx, pid, "task 1")

    cid, token = await _mint_agent(client_ctx, pid)
    async with _bare(client_ctx.app) as bare:
        resp = await bare.get(
            f"/api/projects/{pid}/tasks", headers=_hdr(token)
        )

    assert resp.status_code == 200, resp.text
    items = resp.json()["items"]
    assert len(items) == 1


# ---------------------------------------------------------------------------
# Tests: before cursor returns N rows immediately before cursor (finding 2)
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_before_cursor_returns_nearest_not_oldest(client_ctx):
    """With before+limit, return the N rows immediately before the cursor.

    This is the fix-forward for PR #4653 finding 2: the previous query used
    ASC+LIMIT which returned the oldest N rows before the cursor, skipping the
    rows nearest the cursor.
    """
    pid = await _new_project(client_ctx, "before-nearest-test")
    t1 = await _new_task(client_ctx, pid, "t1")
    t2 = await _new_task(client_ctx, pid, "t2")
    t3 = await _new_task(client_ctx, pid, "t3")
    t4 = await _new_task(client_ctx, pid, "t4")
    t5 = await _new_task(client_ctx, pid, "t5")

    # before t5, limit 2 => the 2 immediately before t5 are t3,t4 (in order)
    resp = await client_ctx.client.get(
        f"/api/projects/{pid}/tasks", params={"before": t5, "limit": 2}
    )
    assert resp.status_code == 200, resp.text
    items = resp.json()["items"]
    assert [t["id"] for t in items] == [t3, t4]

    # before t4, limit 2 => t2,t3
    resp = await client_ctx.client.get(
        f"/api/projects/{pid}/tasks", params={"before": t4, "limit": 2}
    )
    assert resp.status_code == 200, resp.text
    items = resp.json()["items"]
    assert [t["id"] for t in items] == [t2, t3]

    # before t3, limit 1 => t2 only
    resp = await client_ctx.client.get(
        f"/api/projects/{pid}/tasks", params={"before": t3, "limit": 1}
    )
    assert resp.status_code == 200, resp.text
    items = resp.json()["items"]
    assert [t["id"] for t in items] == [t2]


# ---------------------------------------------------------------------------
# Tests: (created_at, id) cursor tiebreaker (finding 3)
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_before_cursor_tiebreaks_on_id(client_ctx):
    """Rows sharing the same created_at are not dropped at page boundaries.

    Uses a (created_at, id) cursor so identical timestamps do not skip rows.
    """
    pid = await _new_project(client_ctx, "before-tie-test")
    t1 = await _new_task(client_ctx, pid, "t1")
    t2 = await _new_task(client_ctx, pid, "t2")
    t3 = await _new_task(client_ctx, pid, "t3")
    t4 = await _new_task(client_ctx, pid, "t4")

    # Force identical created_at for all four so ordering must fall back to id.
    store = client_ctx.app.state.project_task_store
    same_ts = 1700000000.0
    async with store._tx() as db:
        await db.execute(
            "UPDATE project_tasks SET created_at = ? WHERE project_id = ?",
            (same_ts, pid),
        )

    # Read back in the documented ASC order (created_at ASC, id ASC).
    resp = await client_ctx.client.get(f"/api/projects/{pid}/tasks")
    assert resp.status_code == 200, resp.text
    ordered = [t["id"] for t in resp.json()["items"]]
    assert len(ordered) == 4
    assert set(ordered) == {t1, t2, t3, t4}
    # Verify we actually forced the tie (all same created_at).
    assert all(t["created_at"] == same_ts for t in resp.json()["items"])

    # Page by 2 using before cursor; must walk the full list with no drops/dupes.
    last = ordered[-1]
    resp = await client_ctx.client.get(
        f"/api/projects/{pid}/tasks", params={"before": last, "limit": 2}
    )
    assert resp.status_code == 200, resp.text
    page = [t["id"] for t in resp.json()["items"]]
    # Immediately before last in ASC order are ordered[-3], ordered[-2].
    assert page == ordered[-3:-1]

    # Walk one more page back from the first item of that page.
    resp = await client_ctx.client.get(
        f"/api/projects/{pid}/tasks", params={"before": page[0], "limit": 2}
    )
    assert resp.status_code == 200, resp.text
    page2 = [t["id"] for t in resp.json()["items"]]
    assert page2 == ordered[:1]
    # Union of pages plus the cursor covers every row exactly once.
    seen = page2 + page + [last]
    assert seen == ordered


# ---------------------------------------------------------------------------
# Tests: unknown before id -> 400 (finding 4)
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_unknown_before_id_returns_400(client_ctx):
    """An unknown 'before' cursor id must return 400, not the whole list."""
    pid = await _new_project(client_ctx, "before-unknown-test")
    await _new_task(client_ctx, pid, "t1")

    resp = await client_ctx.client.get(
        f"/api/projects/{pid}/tasks", params={"before": "tsk-does-not-exist"}
    )
    assert resp.status_code == 400, resp.text
    body = resp.json()
    assert "error" in body
    assert "before" in body["error"].lower() or "unknown" in body["error"].lower()


# ---------------------------------------------------------------------------
# Tests: limit bounds 1..500 (finding 5)
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_limit_bounds(client_ctx):
    """limit must be between 1 and 500 inclusive."""
    pid = await _new_project(client_ctx, "limit-bounds-test")
    await _new_task(client_ctx, pid, "t1")

    for bad in (0, -1, 501, 999):
        resp = await client_ctx.client.get(
            f"/api/projects/{pid}/tasks", params={"limit": bad}
        )
        assert resp.status_code == 400, f"limit={bad} should be 400: {resp.text}"
        body = resp.json()
        assert "error" in body

    for good in (1, 500):
        resp = await client_ctx.client.get(
            f"/api/projects/{pid}/tasks", params={"limit": good}
        )
        assert resp.status_code == 200, f"limit={good} should be 200: {resp.text}"


# ---------------------------------------------------------------------------
# Tests: unknown parameter handling (extra=allow)
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_unknown_param_ignored(client_ctx):
    """Unknown query parameters are silently ignored (extra=allow)."""
    pid = await _new_project(client_ctx, "unknown-param-test")
    await _new_task(client_ctx, pid, "task 1")

    # Pass a completely unknown parameter - should not crash
    resp = await client_ctx.client.get(
        f"/api/projects/{pid}/tasks", params={"unknown_param": "value"}
    )
    assert resp.status_code == 200, resp.text
    items = resp.json()["items"]
    assert len(items) == 1
