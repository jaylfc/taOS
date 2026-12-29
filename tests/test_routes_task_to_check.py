"""The to-check and send-back routes of a claimed card."""
from __future__ import annotations

import pytest

from test_routes_projects_agent_tasks import (  # noqa: F401 - ctx is a fixture
    _bare,
    _hdr,
    _mint_agent,
    _new_project,
    _new_task,
    ctx,
)


async def _held_card(ctx):  # noqa: F811
    pid = await _new_project(ctx, "alpha")
    tid = await _new_task(ctx, pid)
    cid, token = await _mint_agent(ctx, pid)
    async with _bare(ctx.app) as bare:
        resp = await bare.post(
            f"/api/projects/{pid}/tasks/{tid}/claim", json={"claimer_id": cid}, headers=_hdr(token)
        )
    assert resp.status_code == 200, resp.text
    return f"/api/projects/{pid}/tasks/{tid}", pid, tid, cid, token


@pytest.mark.asyncio
async def test_the_holder_marks_it_and_every_answer_carries_it(ctx):  # noqa: F811
    card, pid, tid, cid, token = await _held_card(ctx)
    queue = await ctx.app.state.project_event_broker.subscribe(pid)
    async with _bare(ctx.app) as bare:
        resp = await bare.post(f"{card}/to-check", headers=_hdr(token))
        assert resp.status_code == 200, resp.text
        listed = (await bare.get(f"/api/projects/{pid}/tasks", headers=_hdr(token))).json()
    assert resp.json()["to_check_at"] > 0 and resp.json()["status"] == "claimed"
    assert listed["items"][0]["to_check_at"] == resp.json()["to_check_at"]
    event = queue.get_nowait()
    while event.kind != "task.updated":
        event = queue.get_nowait()
    assert event.payload == {"id": tid, "patch": {"to_check_at": resp.json()["to_check_at"]}}
    history = await ctx.app.state.board_audit.history(tid)
    assert [h["actor"] for h in history if h["event"] == "task.to_check"] == [cid]


@pytest.mark.asyncio
async def test_the_owner_sends_it_back_with_a_comment(ctx):  # noqa: F811
    card, _pid, tid, _cid, _token = await _held_card(ctx)
    assert (await ctx.client.post(f"{card}/to-check")).status_code == 200
    resp = await ctx.client.post(f"{card}/send-back", json={"comment": "Try the other size."})
    assert resp.status_code == 200, resp.text
    assert resp.json()["to_check_at"] is None and resp.json()["status"] == "claimed"
    comments = (await ctx.client.get(f"{card}/comments")).json()["items"]
    assert [(c["author_id"], c["body"]) for c in comments] == [(ctx.uid, "Try the other size.")]
    history = await ctx.app.state.board_audit.history(tid)
    assert [h["actor"] for h in history if h["event"] == "task.sent_back"] == [ctx.uid]


@pytest.mark.asyncio
async def test_the_holder_may_send_it_back_without_a_comment(ctx):  # noqa: F811
    card, _pid, _tid, _cid, token = await _held_card(ctx)
    async with _bare(ctx.app) as bare:
        await bare.post(f"{card}/to-check", headers=_hdr(token))
        resp = await bare.post(f"{card}/send-back", headers=_hdr(token))
    assert resp.status_code == 200, resp.text
    assert resp.json()["to_check_at"] is None


@pytest.mark.asyncio
async def test_another_agent_may_not_mark_or_send_back(ctx):  # noqa: F811
    card, pid, tid, _cid, token = await _held_card(ctx)
    other, other_token = await _mint_agent(ctx, pid, handle="@other")
    await ctx.app.state.project_store.add_member(pid, other, "native")
    await ctx.app.state.project_store.set_lead(pid, other)
    async with _bare(ctx.app) as bare:
        mark = await bare.post(f"{card}/to-check", headers=_hdr(other_token))
        await bare.post(f"{card}/to-check", headers=_hdr(token))
        back = await bare.post(f"{card}/send-back", json={"comment": "no"}, headers=_hdr(other_token))
        nobody = await bare.post(f"{card}/send-back")
    assert (mark.status_code, back.status_code, nobody.status_code) == (403, 403, 401)
    store = ctx.app.state.project_task_store
    assert (await store.get_task(tid))["to_check_at"] > 0
    assert await store.list_comments(tid) == []
