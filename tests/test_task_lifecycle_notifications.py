"""tsk-76z7rt: the task lifecycle notifications, through real HTTP routes.

These are the route-hook tests the lead ruled must stay real HTTP tests with an
agent's sign-in (17641 item 5, 17646). The store-layer contract lives in
tests/projects/test_task_notify*.py; here we pin the end-to-end behaviour:

* one agent claim over HTTP = exactly one bell row per person in the audience,
  named after the agent (17629 item 3);
* a hand actor (the session user acting on a task, or a ``claimer_id`` that is
  not a registered agent) posts the webhook but writes NO bell row (17629
  item 1, 17646);
* a muted source produces no entry (17629 item 4).
"""
from __future__ import annotations

from types import SimpleNamespace

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient

from tinyagentos.agent_registry_store import mint_registry_token


@pytest_asyncio.fixture
async def ctx(client):
    """Reuse the session-admin `client` app and additionally init the agent
    registry + grants stores so a real agent token can be minted."""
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


async def _new_task(ctx, pid, title="T1"):
    resp = await ctx.client.post(f"/api/projects/{pid}/tasks", json={"title": title})
    assert resp.status_code == 200, resp.text
    return resp.json()["id"]


async def _mint_agent(ctx, project_id, scopes=("project_tasks",), handle="@grok"):
    """Register an agent on *project_id* and return (canonical_id, token)."""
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


async def _rows(ctx, user_id, source):
    resp = await ctx.client.get("/api/notifications")
    assert resp.status_code == 200
    return [n for n in resp.json() if n["source"] == source]


@pytest.mark.asyncio
async def test_agent_claim_over_http_writes_one_row_per_person(ctx):
    """17641 item 5: one agent claim over HTTP = exactly one row per person,
    named after the agent, not its id."""
    pid = await _new_project(ctx, "a")
    tid = await _new_task(ctx, pid)
    cid, token = await _mint_agent(ctx, pid)
    async with _bare(ctx.app) as bare:
        resp = await bare.post(
            f"/api/projects/{pid}/tasks/{tid}/claim",
            json={"claimer_id": cid},
            headers=_hdr(token),
        )
    assert resp.status_code == 200, resp.text

    # The session admin owns the project, so is the audience. Exactly one row.
    claimed = await _rows(ctx, ctx.uid, "task.claimed")
    assert len(claimed) == 1, f"expected exactly one row, got {len(claimed)}"
    # The entry names the agent (registered handle), not the bare canonical id.
    assert "@grok" in claimed[0]["message"], claimed[0]["message"]
    assert "'T1'" in claimed[0]["message"], claimed[0]["message"]


@pytest.mark.asyncio
async def test_hand_actor_claim_writes_no_row(ctx):
    """17629 item 1: what the owner does by hand never notifies the owner. A
    session caller claiming with a non-agent ``claimer_id`` is a hand actor."""
    pid = await _new_project(ctx, "b")
    tid = await _new_task(ctx, pid)
    resp = await ctx.client.post(
        f"/api/projects/{pid}/tasks/{tid}/claim", json={"claimer_id": "agent-1"}
    )
    assert resp.status_code == 200, resp.text

    claimed = await _rows(ctx, ctx.uid, "task.claimed")
    assert claimed == [], "a hand actor must not write a bell row"


@pytest.mark.asyncio
async def test_hand_actor_close_writes_no_row(ctx):
    """A hand actor closing a task writes no bell row (17629 item 1)."""
    pid = await _new_project(ctx, "c")
    tid = await _new_task(ctx, pid)
    # Claim and close as the session user (hand actor).
    assert (await ctx.client.post(
        f"/api/projects/{pid}/tasks/{tid}/claim", json={"claimer_id": "owner"}
    )).status_code == 200
    resp = await ctx.client.post(
        f"/api/projects/{pid}/tasks/{tid}/close",
        json={"closed_by": "owner", "reason": "done"},
    )
    assert resp.status_code == 200, resp.text

    closed = await _rows(ctx, ctx.uid, "task.closed")
    assert closed == [], "a hand actor must not write a bell row"


@pytest.mark.asyncio
async def test_muted_source_suppresses_entry(ctx):
    """17629 item 4: the per-source mute works. A muted ``task.claimed``
    produces no entry for that person."""
    pid = await _new_project(ctx, "d")
    tid = await _new_task(ctx, pid)
    resp = await ctx.client.put(
        "/api/notifications/prefs/task.claimed", json={"muted": True}
    )
    assert resp.status_code == 200

    # An AGENT claim (so a row would normally be written) but the source is
    # muted for the session admin, the only audience member.
    cid, token = await _mint_agent(ctx, pid)
    async with _bare(ctx.app) as bare:
        resp = await bare.post(
            f"/api/projects/{pid}/tasks/{tid}/claim",
            json={"claimer_id": cid},
            headers=_hdr(token),
        )
    assert resp.status_code == 200, resp.text

    claimed = await _rows(ctx, ctx.uid, "task.claimed")
    assert claimed == [], "a muted source must produce no entry"