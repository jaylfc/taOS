"""Reopening a card follows the rule of closing it, not mere board access."""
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


async def _post(ctx, pid, tid, action, token, body=None):  # noqa: F811
    async with _bare(ctx.app) as bare:
        return await bare.post(f"/api/projects/{pid}/tasks/{tid}/{action}",
                               json=body or {}, headers=_hdr(token))


async def _card(ctx, pid, tid):  # noqa: F811
    return (await ctx.client.get(f"/api/projects/{pid}/tasks/{tid}")).json()


async def _closed_by_owner(ctx, pid, tid):  # noqa: F811
    r = await ctx.client.post(f"/api/projects/{pid}/tasks/{tid}/close",
                              json={"closed_by": "user", "reason": "done"})
    assert r.status_code == 200, r.text


@pytest.mark.asyncio
async def test_an_agent_cannot_reopen_a_card_it_neither_wrote_nor_held(ctx):  # noqa: F811
    pid = await _new_project(ctx, "alpha")
    unclaimed, claimed = await _new_task(ctx, pid, "a"), await _new_task(ctx, pid, "b")
    holder, holder_token = await _mint_agent(ctx, pid, handle="@holder")
    other, token = await _mint_agent(ctx, pid, handle="@other")
    await _closed_by_owner(ctx, pid, unclaimed)
    assert (await _post(ctx, pid, claimed, "claim", holder_token, {"claimer_id": holder})).status_code == 200
    assert (await _post(ctx, pid, claimed, "close", holder_token, {"closed_by": holder})).status_code == 200
    before = [await _card(ctx, pid, t) for t in (unclaimed, claimed)]
    # Same answers as close gives; naming the holder does not help.
    for tid, body, code in ((unclaimed, {}, 403), (unclaimed, {"reopened_by": other}, 403),
                            (claimed, {"reopened_by": other}, 409),
                            (claimed, {"reopened_by": holder}, 403)):
        r = await _post(ctx, pid, tid, "reopen", token, body)
        assert r.status_code == code, r.text
    assert [await _card(ctx, pid, t) for t in (unclaimed, claimed)] == before


@pytest.mark.asyncio
async def test_the_holder_and_the_author_reopen_their_cards(ctx):  # noqa: F811
    pid = await _new_project(ctx, "alpha")
    cid, token = await _mint_agent(ctx, pid)
    held = await _new_task(ctx, pid)
    await _post(ctx, pid, held, "claim", token, {"claimer_id": cid})
    await _post(ctx, pid, held, "close", token, {"closed_by": cid})
    written = (await ctx.app.state.project_task_store.create_task(
        project_id=pid, title="mine", created_by=cid))["id"]
    await _closed_by_owner(ctx, pid, written)
    for tid in (held, written):
        r = await _post(ctx, pid, tid, "reopen", token, {"reopened_by": cid})
        assert r.status_code == 200, r.text
        assert r.json()["status"] == "open"


@pytest.mark.asyncio
async def test_the_lead_agent_and_the_owner_reopen_any_card(ctx):  # noqa: F811
    pid = await _new_project(ctx, "alpha")
    worker, worker_token = await _mint_agent(ctx, pid, handle="@worker")
    lead, lead_token = await _mint_agent(ctx, pid, handle="@lead")
    pstore = ctx.app.state.project_store
    await pstore.add_member(project_id=pid, member_id=lead, member_kind="native", role="lead")
    await pstore.set_lead(pid, lead)
    for claimed in (False, True):
        tid = await _new_task(ctx, pid, f"claimed {claimed}")
        if claimed:
            await _post(ctx, pid, tid, "claim", worker_token, {"claimer_id": worker})
        await _closed_by_owner(ctx, pid, tid)
        assert (await _post(ctx, pid, tid, "reopen", lead_token)).status_code == 200
        await _closed_by_owner(ctx, pid, tid)
        assert (await ctx.client.post(f"/api/projects/{pid}/tasks/{tid}/reopen")).status_code == 200


@pytest.mark.asyncio
async def test_claimable_unquarantine_and_release_already_ask(ctx):  # noqa: F811
    pid = await _new_project(ctx, "alpha")
    tid = await _new_task(ctx, pid)
    holder, holder_token = await _mint_agent(ctx, pid, handle="@holder")
    other, token = await _mint_agent(ctx, pid, handle="@other")
    await _post(ctx, pid, tid, "claim", holder_token, {"claimer_id": holder})
    assert (await _post(ctx, pid, tid, "claimable", token, {"claimable": True})).status_code == 404
    assert (await _post(ctx, pid, tid, "unquarantine", token)).status_code == 404
    assert (await _post(ctx, pid, tid, "release", token, {"releaser_id": other})).status_code == 409
    assert (await _post(ctx, pid, tid, "release", token, {"releaser_id": holder})).status_code == 403
    assert (await _card(ctx, pid, tid))["claimed_by"] == holder
